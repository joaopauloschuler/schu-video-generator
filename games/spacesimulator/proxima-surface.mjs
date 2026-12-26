import { clamp } from './departure.mjs';
import { cargoMetrics } from './lunar.mjs';
import { matches } from './snapshot.mjs';
import { YEAR } from './proxima-motion.mjs';
import {
  PROXIMA_BUILD, PROXIMA_PAD, PROXIMA_SITES, PROXIMA_STRIP, proximaFlare, proximaHeight,
} from './proxima-world.mjs';
import {
  PROXIMA_CEILING, flyProximaPlane, parkProximaPlane, proximaFlightTarget, proximaScan, proximaTakeoff,
} from './proxima-aircraft.mjs';

export const PROXIMA_SURFACE_STAGES = ['proximaDescent', 'proximaRover', 'proximaRadio', 'proximaStrip', 'proximaFlight'];
export const proximaSurface = ({ stage }) => PROXIMA_SURFACE_STAGES.includes(stage);
export function proximaSurfaceTap({ stage }, code) {
  if (stage === 'proximaRadio') return code === 'Space';
  const ground = stage === 'proximaRover' || stage === 'proximaStrip';
  return (ground && (code === 'KeyE' || code === 'KeyQ')) ||
    (stage === 'proximaFlight' && (code === 'Space' || code === 'KeyQ'));
}

// Compare around an input tick, in addition to ordinary stage changes.
export const proximaMilestone = f => f.base ? f.base + 6 * (f.samples + 8 * f.reports) : 0;
const stopped = { speed: 0, vx: 0, vy: 0, altitude: 0, heading: 0, pitch: 0, bank: 0, throttle: 0, climb: 0 };
const { halfLength, halfWidth } = PROXIMA_STRIP;
const SLIDE = 4, DRIVE = 12, REACH = 9, BUILD_TIME = 1.5;
const hangar = { name: 'Aircraft', x: 0, y: 110, radius: 15 };
const range = (f, point) => Math.hypot(f.x - point.x, f.y - point.y);
const onStrip = f => Math.abs(f.x) <= halfWidth && Math.abs(f.y) <= halfLength + REACH;
const approach = (value, target, step) => value + clamp(target - value, -step, step);

/** Merge on arrival. Keep both interstellar clocks frozen at the end of braking. */
export function proximaSurfaceFields({ missionTime = 0, elapsed = 0 } = {}) {
  return { stage: 'proximaDescent', elapsed, missionTime, surfaceEpoch: missionTime, surfaceTime: 0,
    ...stopped, x: PROXIMA_PAD.x + 12, y: PROXIMA_PAD.y - 8, altitude: 46, climb: -5,
    landerX: PROXIMA_PAD.x, landerY: PROXIMA_PAD.y, base: 0, work: 0, surveyY: -halfLength,
    samples: 0, reports: 0, landings: 0, final: false, shutters: false, exposure: 0, flareTime: 0 };
}

function roverTarget(f) {
  if (f.base === 4 && f.surveyY < halfLength) {
    const lane = Math.abs(f.x) <= 12 && Math.abs(f.y - f.surveyY) <= REACH;
    return { name: 'Survey', x: 0, y: lane ? halfLength : f.surveyY, radius: REACH };
  }
  if (f.base < 5) return PROXIMA_BUILD[f.base];
  const spring = PROXIMA_SITES[2];
  if (f.samples === 7) return { ...PROXIMA_BUILD[2], action: 'compare samples' };
  if (!(f.samples & 4) && (f.landings || range(f, spring) <= spring.radius)) {
    return { ...spring, action: 'sample brine' };
  }
  return hangar;
}

/** Common waypoint, braking prediction and action radius for scene, instruments and controls. */
export function proximaSurfacePlan(f) {
  const descent = f.stage === 'proximaDescent', airborne = f.stage === 'proximaFlight';
  const target = descent ? PROXIMA_PAD : airborne ? proximaFlightTarget(f) : roverTarget(f);
  const distance = range(f, target), radius = target.radius ?? REACH;
  const stop = v => v * Math.abs(v) / (2 * (descent ? SLIDE : DRIVE));
  const bearing = Math.atan2(target.x - f.x, target.y - f.y) * 180 / Math.PI;
  return { ...target, radius, distance, turn: (bearing - f.heading + 540) % 360 - 180,
    dx: target.x - f.x - stop(f.vx), dy: target.y - f.y - stop(f.vy),
    inside: distance <= radius, ready: distance <= radius && f.speed === 0,
    board: f.base === 5 && onStrip(f) && f.speed === 0 };
}

function descend(f, { right = 0, up = 0, forward }, dt) {
  const rate = 4 / Math.max(1, Math.hypot(right, up));
  f.vx = approach(f.vx, right * rate, SLIDE * dt);
  f.vy = approach(f.vy, up * rate, SLIDE * dt);
  f.x += f.vx * dt;
  f.y += f.vy * dt;
  f.speed = Math.hypot(f.vx, f.vy);
  f.throttle = forward > 0 ? 1 : 0.7;
  f.climb = approach(f.climb, forward > 0 ? -1.2 : -5, 4 * dt);
  f.altitude += f.climb * dt;
  if (f.altitude > proximaHeight(f.x, f.y)) return;
  f.altitude = proximaHeight(f.x, f.y);
  const contact = cargoMetrics({ x: f.x - PROXIMA_PAD.x, y: f.y - PROXIMA_PAD.y, vx: f.vx, vy: f.vy, sink: -f.climb });
  if (contact.offset > PROXIMA_PAD.radius) f.result = 'Missed Dusk pad';
  else if (contact.sink > 2.2 || contact.drift > 1) f.result = 'Hard landing';
  else {
    Object.assign(f, stopped, { stage: 'proximaRover', landerX: f.x, landerY: f.y,
      x: f.x + 8, heading: 90 });
    return 'settled';
  }
}

function work(f, dt) {
  const p = proximaSurfacePlan(f);
  if (!p.ready || !p.action || f.shutters) return;
  f.work += dt / BUILD_TIME;
  if (f.work < 1 - 1e-9) return;
  f.work = 0;
  if (f.base < 5) {
    f.base++;
    if (f.base === 2) f.stage = 'proximaRadio';
    return f.base === 5 ? 'airfield' : 'built';
  }
  if (f.samples === 7) {
    f.samples = 0;
    f.reports++;
    return 'report';
  }
  f.samples |= 4;
  return 'sample';
}

// Independently steered wheels crab along either map axis. Releasing the stick brakes.
function drive(f, { right = 0, up = 0, brake }, dt) {
  const rate = brake ? 0 : DRIVE / Math.max(1, Math.hypot(right, up));
  f.vx = approach(f.vx, rate * right, DRIVE * dt);
  f.vy = approach(f.vy, rate * up, DRIVE * dt);
  f.speed = Math.hypot(f.vx, f.vy);
  if (f.speed) f.heading = (Math.atan2(f.vx, f.vy) * 180 / Math.PI + 360) % 360;
  f.x = clamp(f.x + f.vx * dt, -1800, 1800);
  f.y = clamp(f.y + f.vy * dt, -1800, 1800);
  f.altitude = proximaHeight(f.x, f.y);
  if (f.base === 4 && Math.abs(f.x) <= 12 && f.y <= f.surveyY + REACH) {
    f.surveyY = f.y >= halfLength - REACH ? halfLength : Math.max(f.surveyY, f.y);
  }
  if (!brake || f.speed) f.work = 0;
  else return work(f, dt);
}

function tap(f, { forward, brake, fireQ }) {
  if (f.stage === 'proximaRadio') {
    if (brake) f.stage = 'proximaRover';
  } else if (fireQ || forward < 0) {
    const flare = proximaFlare(f);
    if (flare.warning || flare.active) {
      f.shutters = true;
      f.work = 0;
    }
  } else if (f.stage === 'proximaFlight' && brake) {
    const site = proximaScan(f);
    if (site) {
      f.samples |= site.bit;
      return 'sample';
    }
  } else if (forward > 0 && !f.speed) {
    if (f.stage === 'proximaRover' && proximaSurfacePlan(f).board) parkProximaPlane(f);
    else if (f.stage === 'proximaStrip') Object.assign(f, { stage: 'proximaRover', x: -8, heading: 270 });
  }
}

function radiation(f, dt) {
  if (f.base < 2) return;
  f.flareTime += dt;
  const { active, warning, sheltered } = proximaFlare(f);
  if (!active && !warning) f.shutters = false;
  if (active && !sheltered && !f.shutters) f.exposure += dt;
  else if (!active) f.exposure = 0;
  if (f.exposure >= 5) f.result = 'Stellar flare';
}

/** Pilot seconds, with a threefold time scale in flight. Radio playback waits for acknowledgement. */
export function flyProximaSurface(f, controls, dt) {
  if (f.result || !proximaSurface(f)) return;
  if (!dt) return tap(f, controls);
  const stage = f.stage;
  if (stage === 'proximaRadio' || (!f.surfaceTime && !(controls.right || controls.up || controls.forward))) return;
  while (dt > 1e-10) {
    const step = Math.min(dt, 1 / 120);
    const seconds = stage === 'proximaFlight' || stage === 'proximaStrip' ? 3 * step : step;
    f.elapsed += step;
    f.surfaceTime += seconds;
    f.missionTime = f.surfaceEpoch + f.surfaceTime;
    radiation(f, step);
    if (f.result) return;
    let event;
    if (stage === 'proximaDescent') event = descend(f, controls, seconds);
    else if (stage === 'proximaRover') event = drive(f, controls, seconds);
    else if (stage === 'proximaStrip') proximaTakeoff(f, controls.up, seconds);
    else event = flyProximaPlane(f, controls, seconds);
    if (event || f.result || f.stage !== stage) return event;
    dt -= step;
  }
}

const count = n => Number.isSafeInteger(n) && n >= 0;

/** Save the start of descent, stopped rovers and parked aircraft, or level cruise with room to turn. */
export function safeProximaSurface(f) {
  const { stage, base, samples, surveyY, reports, landings, surfaceTime, surfaceEpoch, flareTime } = f;
  if (!proximaSurface(f) || f.result || ![surfaceEpoch, surfaceTime, f.elapsed, flareTime].every(t => Number.isFinite(t) && t >= 0) ||
      f.missionTime !== surfaceEpoch + surfaceTime || flareTime > surfaceTime || f.elapsed < surfaceTime / 3 ||
      (f.crossingEpoch !== undefined && surfaceEpoch !== f.crossingEpoch + f.earthYears * YEAR)) return false;
  if (stage === 'proximaDescent') return matches(f, proximaSurfaceFields(f));
  const surveySeconds = Math.max(0, surveyY + halfLength - REACH * 2) / DRIVE;
  if (!(range(PROXIMA_PAD, { x: f.landerX, y: f.landerY }) <= PROXIMA_PAD.radius) ||
      !count(base) || base > 5 || !count(samples) || samples > 7 || !count(reports) || !count(landings) ||
      !(surveyY >= -halfLength && surveyY <= halfLength) || (base < 4 && surveyY !== -halfLength) ||
      (base === 5 && surveyY !== halfLength) || (base < 2 && flareTime) || reports > landings ||
      (stage !== 'proximaFlight' && (samples & 3) && reports === landings) ||
      flareTime < (base - 2) * BUILD_TIME + surveySeconds + landings ||
      surfaceTime < 46 / 5 + BUILD_TIME * base + surveySeconds + landings * 3 ||
      f.work !== 0 || f.final !== false || f.exposure !== 0 ||
      !(f.heading >= 0 && f.heading < 360) || typeof f.shutters !== 'boolean') return false;
  const { active, warning, sheltered } = proximaFlare(f);
  if (f.shutters ? !(active || warning) : (active && !sheltered)) return false;
  const rover = stage === 'proximaRover' || stage === 'proximaRadio';
  if (base < 5 && (!rover || samples || reports || landings)) return false;
  if (rover) {
    if (stage === 'proximaRadio' && (base !== 2 || flareTime || range(f, PROXIMA_BUILD[1]) > REACH)) return false;
    return Math.max(Math.abs(f.x), Math.abs(f.y)) <= 1800 &&
      matches(f, { ...stopped, heading: f.heading, altitude: proximaHeight(f.x, f.y) });
  }
  if (stage === 'proximaStrip') {
    const parked = {};
    parkProximaPlane(parked);
    return matches(f, parked);
  }
  const heading = f.heading * Math.PI / 180;
  return f.altitude >= 60 && f.altitude <= PROXIMA_CEILING && f.speed === 42 && f.throttle === 0.8 &&
    Math.abs(f.climb) < 1 && Math.abs(f.bank) <= 40 && Math.hypot(f.x, f.y) < 2600 &&
    Math.abs(f.pitch - Math.atan2(f.climb, f.speed) * 180 / Math.PI) < 1e-8 &&
    Math.hypot(f.vx - f.speed * Math.sin(heading), f.vy - f.speed * Math.cos(heading)) < 1e-8;
}
