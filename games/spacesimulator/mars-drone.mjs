import { clamp, level } from './departure.mjs';
import { SITE, terrainHeight } from './mars-flight.mjs';

export const DRONE_STAGES = ['droneOut', 'droneLand', 'droneDrill', 'droneBack'];
export const marsDroning = ({ stage }) => DRONE_STAGES.includes(stage);
export const marsDroneTap = ({ stage }, code) => stage === 'droneLand' && code === 'Space';

const SEAM = { x: 45, y: 82 };
const DECK = 8.5, HOVER = 4, MIN_HEIGHT = 2.5;
const ACCELERATION = 14, LIMIT = 116;
export const SCAN_TIME = 2, HANDOFF_TIME = 1.8;
export const STRATA = [
  { name: 'Dust', bottom: 12, rate: 16, heat: 28, color: '#cf6b47' },
  { name: 'Salt', bottom: 30, rate: 8, heat: 46, color: '#f5c69c' },
  { name: 'Clay', bottom: 60, rate: 11, heat: 36, color: '#7ab3bc' },
];
export const CORE_DEPTH = STRATA.at(-1).bottom;
export const sampleAboard = flight => flight.sampleDelivered === true && flight.sampleSealed === true &&
  flight.handoff === HANDOFF_TIME && flight.coreDepth === CORE_DEPTH;
export const drillLayer = depth => STRATA.find(layer => depth < layer.bottom) ?? STRATA.at(-1);

/** Start in a hover above the actual lander. All heights are relative to the pad datum. */
export function marsDroneFields({ x, y }) {
  return {
    stage: 'droneOut', droneX: x, droneY: y, droneAltitude: DECK,
    droneVx: 0, droneVy: 0, droneThrottle: 0.6, droneScan: 0, droneLanding: false,
    drilling: false, drillLocked: false, drillHeat: 0, coreDepth: 0,
    sampleSealed: false, handoff: 0, sampleDelivered: false,
  };
}

export const droneClearance = ({ droneX, droneY, droneAltitude }) =>
  droneAltitude - terrainHeight(droneX, droneY);

export function droneWind({ elapsed, droneX, droneY }) {
  return {
    east: 1.15 * Math.sin(elapsed * 1.3 + droneY * 0.05),
    north: 0.75 * Math.cos(elapsed * 1.9 - droneX * 0.06),
  };
}

/** The stopping error predicts where the released stick will leave the drone. */
export function droneTarget(flight) {
  const { droneX, droneY, droneVx, droneVy, sampleSealed } = flight;
  const { x, y } = sampleSealed ? flight : SEAM;
  const radius = sampleSealed ? 6 : 5;
  const dx = x - droneX, dy = y - droneY;
  const distance = Math.hypot(dx, dy), speed = Math.hypot(droneVx, droneVy);
  const stop = speed / (2 * ACCELERATION);
  return { x, y, radius, distance, speed, inside: distance <= radius,
    east: dx - droneVx * stop, north: dy - droneVy * stop };
}

function cruise(flight, { right = 0, up = 0, forward = 0, brake }, dt) {
  const { droneVx, droneVy, x, y, sampleSealed } = flight;
  const stick = brake ? 0 : Math.hypot(right, up);
  const wind = droneWind(flight);
  const power = forward > 0 ? 13 : forward < 0 ? 3 : 8;
  const limit = sampleSealed ? power * 0.9 : power;
  // Gusts deflect the flight path. Position hold cancels them as the stick centres.
  const dvx = (stick ? limit * right / stick + wind.east : 0) - droneVx;
  const dvy = (stick ? limit * up / stick + wind.north : 0) - droneVy;
  const change = Math.min(1, ACCELERATION * dt / (Math.hypot(dvx, dvy) || 1));
  flight.droneVx += dvx * change;
  flight.droneVy += dvy * change;
  flight.droneX += (droneVx + flight.droneVx) * dt / 2;
  flight.droneY += (droneVy + flight.droneVy) * dt / 2;
  const distance = Math.hypot(flight.droneX, flight.droneY);
  if (distance > LIMIT) {
    // Cancel outward motion only. The pilot can still fly along the fence.
    const east = flight.droneX / distance, north = flight.droneY / distance;
    const outward = Math.max(0, flight.droneVx * east + flight.droneVy * north);
    flight.droneX = east * LIMIT;
    flight.droneY = north * LIMIT;
    flight.droneVx -= east * outward;
    flight.droneVy -= north * outward;
  }
  const base = Math.hypot(flight.droneX - x, flight.droneY - y);
  const ground = terrainHeight(flight.droneX, flight.droneY);
  const height = ground + HOVER + (DECK - HOVER) * clamp((20 - base) / 12, 0, 1);
  const climb = clamp(height - flight.droneAltitude, -6 * dt, 7 * dt);
  flight.droneAltitude = Math.max(ground + MIN_HEIGHT, flight.droneAltitude + climb);
  flight.droneThrottle = 0.6 + (stick ? 0.16 + forward * 0.13 : 0) + 0.1 * climb / (7 * dt);
}

function align(flight, target, fraction) {
  flight.droneX = target.x + (flight.droneX - target.x) * (1 - fraction);
  flight.droneY = target.y + (flight.droneY - target.y) * (1 - fraction);
}

function flyToTarget(flight, controls, dt) {
  // Leave the sealed sample on display until the pilot commands takeoff.
  if (flight.sampleSealed && droneClearance(flight) < MIN_HEIGHT - 1e-8) {
    if (!flight.droneThrottle && !(controls.up || controls.right)) return;
    flight.droneThrottle = 0.95;
    flight.droneAltitude += 3 * dt;
    return;
  }
  cruise(flight, controls, dt);
  const { inside, speed } = droneTarget(flight);
  if (!inside) {
    if (!flight.sampleSealed) flight.droneScan = 0;
    return;
  }
  if (!controls.brake || speed) return;
  if (!flight.sampleSealed) {
    flight.droneScan = Math.min(SCAN_TIME, flight.droneScan + dt);
    if (flight.droneScan === SCAN_TIME) flight.stage = 'droneLand';
    return;
  }
  if (flight.stage !== 'droneBack' || flight.coreDepth !== CORE_DEPTH) return;
  align(flight, flight, Math.min(1, dt / (HANDOFF_TIME - flight.handoff)));
  flight.handoff = Math.min(HANDOFF_TIME, flight.handoff + dt);
  if (flight.handoff === HANDOFF_TIME) {
    flight.sampleDelivered = true;
    return 'delivered';
  }
}

function land(flight, { brake }, dt) {
  if (brake) flight.droneLanding = true;
  if (!flight.droneLanding || !dt) return;
  const height = droneClearance(flight);
  const fraction = Math.min(1, 2 * dt / height);
  align(flight, SEAM, fraction);
  flight.droneAltitude = terrainHeight(flight.droneX, flight.droneY) + height * (1 - fraction);
  flight.droneThrottle = 0.44;
  if (fraction < 1) return;
  flight.droneThrottle = 0;
  flight.droneLanding = false;
  flight.stage = 'droneDrill';
}

function drill(flight, { brake }, dt) {
  flight.drilling = Boolean(brake) && !flight.drillLocked;
  if (!brake) {
    flight.drillHeat = level(flight.drillHeat, 56 * dt);
    if (flight.drillHeat <= 25) flight.drillLocked = false;
    return;
  }
  if (!flight.drilling) return;
  const layer = drillLayer(flight.coreDepth);
  const seconds = Math.min(dt, (100 - flight.drillHeat) / layer.heat);
  flight.drillHeat = Math.min(100, flight.drillHeat + layer.heat * seconds);
  flight.coreDepth = Math.min(CORE_DEPTH, flight.coreDepth + layer.rate * seconds);
  if (flight.coreDepth === CORE_DEPTH) {
    flight.drillHeat = 0;
    flight.drilling = false;
    flight.sampleSealed = true;
    flight.stage = 'droneBack';
  } else if (flight.drillHeat >= 100) {
    flight.drillLocked = true;
    flight.drilling = false;
  }
}

/** Real-time flight and accelerated drilling. Only the landing command accepts a zero-time tap. */
export function flyMarsDrone(flight, controls, dt) {
  if (flight.result || flight.sampleDelivered || !marsDroning(flight)) return;
  if (!dt && flight.stage !== 'droneLand') return;
  flight.elapsed += dt;
  flight.missionTime += dt * (flight.stage === 'droneDrill' ? 30 : 1);
  if (flight.stage === 'droneLand') return land(flight, controls, dt);
  if (flight.stage === 'droneDrill') return drill(flight, controls, dt);
  if (!controls.brake) flight.handoff = 0;
  return flyToTarget(flight, controls, dt);
}

/** Validate the drone part of a surface checkpoint at a change of controls. */
export function safeDroneCheckpoint(flight) {
  const { stage, x, y, droneX, droneY } = flight;
  if (!marsDroning(flight) || !flight.marsLanded || Math.hypot(x, y) > SITE.offset) return false;
  const expected = { ...marsDroneFields(flight), stage };
  if (stage !== 'droneOut') {
    expected.droneScan = SCAN_TIME;
    if (stage === 'droneLand') {
      if (!droneTarget(flight).inside || flight.sampleSealed) return false;
      Object.assign(expected, { droneX, droneY, droneAltitude: terrainHeight(droneX, droneY) + HOVER });
    } else {
      Object.assign(expected, { droneX: SEAM.x, droneY: SEAM.y, droneThrottle: 0,
        droneAltitude: terrainHeight(SEAM.x, SEAM.y) });
    }
  }
  if (stage === 'droneBack') Object.assign(expected, { sampleSealed: true, coreDepth: CORE_DEPTH });
  return Object.entries(expected).every(([key, value]) => value === flight[key]);
}
