import { clamp } from './departure.mjs';
import { matches } from './snapshot.mjs';
import { TITAN_CHUTE } from './titan-entry.mjs';
import { TITAN_SEED, TITAN_SITES, carrierAt, titanDepth, titanHeight, titanSite, titanWeather } from './titan-world.mjs';
import { discoverTitan, mapTitan, titanCatalogued, titanMapped, titanSurveyFields, validTitanSurvey } from './titan-survey.mjs';

export const TITAN_FLIGHT_STAGES = ['titanFlight', 'titanSail'];
export const titanFlying = ({ stage }) => TITAN_FLIGHT_STAGES.includes(stage);
export const titanFlightTap = (f, code) => titanFlying(f) && (code === 'Space' ||
  (f.stage === 'titanSail' && (code === 'KeyE' || code === 'KeyQ')));

const DEG = Math.PI / 180;
const RELEASE_Y = -8550, CRUISE = 68, FAST = 115, CEILING = 7100, DRAFT = 1.4;
const approach = (v, target, step) => v + clamp(target - v, -step, step);
const distance = (f, to) => Math.hypot(f.x - to.x, f.y - to.y);
const stopped = { vx: 0, vy: 0, speed: 0, bank: 0, pitch: 0, climb: 0 };
export const TITAN_LANDING = { approach: 1100, speed: 32, sink: 3.2, bank: 15 };
export const TITAN_DIVE = { depth: 35, speed: 1.5 };
export const TITAN_PICKUP = { radius: 500, height: 230, speed: 85 };

/** Merge on the 'deploy' event or start free exploration with its own clock. */
export function titanFlightFields({ titanOffset = 0, missionTime = 0, elapsed = 0, titanFree = false } = {}) {
  const f = {
    stage: 'titanFlight', x: titanOffset, y: RELEASE_Y, heading: 0, altitude: TITAN_CHUTE.release,
    ...stopped, speed: CRUISE, vy: CRUISE, titanFree, titanOffset, elapsed, missionTime,
    titanEpoch: missionTime, titanTime: 0,
    titanSeed: TITAN_SEED, titanCatalog: 0, titanLandings: 0, titanDives: 0, titanAnchored: false,
    anchorX: 0, anchorY: 0, titanEvidence: false, titanRecovered: false, ...titanSurveyFields(),
  };
  mapTitan(f);
  return f;
}

/** Pass pilot seconds. The sub can set its own warp and keep the ship and weather moving. */
export function advanceTitanClock(f, dt, warp = 6) {
  f.elapsed += dt;
  f.titanTime += dt * warp;
  f.missionTime = f.titanEpoch + f.titanTime;
}

export function titanCanDive(f) {
  return f.stage === 'titanSail' && !f.titanAnchored && f.speed <= TITAN_DIVE.speed &&
    titanDepth(f.x, f.y, f.titanSeed) >= TITAN_DIVE.depth;
}

/** Merge when the sub returns to its anchor, with or without new evidence. */
export function titanSailFields(f, delivered) {
  return { stage: 'titanSail', x: f.anchorX, y: f.anchorY, altitude: 0, ...stopped,
    titanTarget: delivered && !f.titanFree ? '' : f.titanTarget,
    titanAnchored: false, titanEvidence: f.titanEvidence || delivered === true };
}

export function titanCanRecover(f) {
  const ship = carrierAt(f.titanTime);
  return f.stage === 'titanFlight' && !f.titanFree && f.titanEvidence && !f.titanRecovered &&
    f.speed <= TITAN_PICKUP.speed && distance(f, ship) <= TITAN_PICKUP.radius &&
    Math.abs(f.altitude - ship.altitude) <= TITAN_PICKUP.height;
}

/** The catalog can set titanTarget to a site ID or '' for automatic guidance. */
export function titanNavigation(f) {
  let target = titanSite(f.titanTarget);
  if (!target && f.titanEvidence && !f.titanFree) {
    target = { ...carrierAt(f.titanTime), id: 'carrier', name: 'Carrier', action: 'pickup', radius: TITAN_PICKUP.radius };
  }
  if (!target && f.titanFree) {
    for (const s of TITAN_SITES) {
      if (!titanCatalogued(f, s.id) && (!target || distance(f, s) < distance(f, target))) target = s;
    }
  }
  target ??= titanSite('rings');
  const angle = Math.atan2(target.x - f.x, target.y - f.y) / DEG;
  const bearing = (angle + 360) % 360;
  return { ...target, distance: distance(f, target), bearing, turn: (bearing - f.heading + 540) % 360 - 180 };
}

/** Return a site within instrument range. Sonar observations belong to the sub. */
export function titanObservation(f) {
  const sailing = f.stage === 'titanSail';
  return TITAN_SITES.find(s => {
    if (s.action === 'sonar' || (s.action === 'sample') !== sailing || distance(f, s) > s.radius) return false;
    if (sailing) return f.speed <= 4;
    if (s.action === 'sky') return f.altitude > titanWeather(f).top + 150;
    const clearance = f.altitude - Math.max(0, titanHeight(f.x, f.y, f.titanSeed));
    return clearance > 0 && clearance <= (s.action === 'photo' ? 1800 : 550);
  });
}

function action(f, { forward, brake }) {
  if (f.stage === 'titanSail') {
    if (brake && titanCanDive(f)) {
      Object.assign(f, stopped, { anchorX: f.x, anchorY: f.y, titanAnchored: true });
      f.titanDives++;
      return 'dive';
    }
    if (forward > 0) {
      // The hydrofoils lift clear of the surface at the current heading.
      Object.assign(f, { stage: 'titanFlight', altitude: 2, climb: 5, pitch: 12 });
      return;
    }
    if (!(forward < 0)) return;
  } else {
    if (!brake) return;
    if (titanCanRecover(f)) {
      Object.assign(f, stopped, carrierAt(f.titanTime), { titanRecovered: true });
      return 'pickup';
    }
  }
  const observation = titanObservation(f);
  if (observation) discoverTitan(f, observation.id);
}

function sail(f, { right = 0, up = 0 }, dt, air) {
  f.heading = (f.heading + right * 10 * dt + 360) % 360;
  const drive = up > 0 ? 17 : up < 0 ? -8 : 0;
  // The station keeper counters the current as soon as the helm is released.
  const wind = drive ? 0.21 : 0;
  f.vx = approach(f.vx, sinHeading(f) * drive + wind * air.east, 3 * dt);
  f.vy = approach(f.vy, cosHeading(f) * drive + wind * air.north, 3 * dt);
  const x = f.x + f.vx * dt, y = f.y + f.vy * dt;
  if (titanDepth(x, y, f.titanSeed) < DRAFT) {
    Object.assign(f, stopped);
    return;
  }
  f.x = x;
  f.y = y;
  f.speed = Math.hypot(f.vx, f.vy);
}

const sinHeading = f => Math.sin(f.heading * DEG);
const cosHeading = f => Math.cos(f.heading * DEG);

function fly(f, { right = 0, up = 0, forward = 0 }, dt, air) {
  const landing = forward < 0 && f.altitude <= TITAN_LANDING.approach && up <= 0;
  f.speed = approach(f.speed, forward < 0 ? 19 : forward > 0 ? FAST : CRUISE, 6 * dt);
  f.bank = approach(f.bank, right * 36 + air.vertical * 1.2, 19 * dt);
  f.heading = (f.heading + dt * f.bank * 0.15 + 360) % 360;
  // Partial crabbing leaves crosswinds for the pilot to correct. The flare
  // controller uses radar altitude over the sea and damps near-surface gusts.
  f.vx = sinHeading(f) * f.speed + air.east * 0.32;
  f.vy = cosHeading(f) * f.speed + air.north * 0.32;
  f.x += f.vx * dt;
  f.y += f.vy * dt;
  const target = landing ? -Math.min(17, 1.9 + 0.15 * f.altitude) : up * 34;
  const turbulence = air.vertical * clamp(f.altitude / 220, 0, 1);
  f.climb = approach(f.climb, target + turbulence, 6 * dt);
  f.altitude = Math.min(CEILING, f.altitude + f.climb * dt);
  if (f.altitude === CEILING) f.climb = 0;
  f.pitch = Math.atan2(f.climb, Math.max(15, f.speed)) / DEG;
  const height = titanHeight(f.x, f.y, f.titanSeed);
  if (f.altitude <= Math.max(0, height)) {
    f.altitude = Math.max(0, height);
    if (-height < DRAFT) f.result = 'Titan terrain strike';
    else if (f.speed > TITAN_LANDING.speed || -f.climb > TITAN_LANDING.sink ||
      Math.abs(f.bank) > TITAN_LANDING.bank) f.result = 'Hard splashdown';
    else {
      f.stage = 'titanSail';
      f.titanLandings++;
      f.pitch = f.bank = f.climb = 0;
      f.speed = Math.hypot(f.vx, f.vy);
    }
  }
}

/** Fixed pilot steps and zero-time taps share the same controls on touch and keyboard. */
export function flyTitanFlight(f, controls, dt) {
  if (f.result || !titanFlying(f) || f.titanRecovered || f.titanAnchored) return;
  const stage = f.stage;
  if (controls.brake || (stage === 'titanSail' && controls.forward)) {
    const event = action(f, controls);
    if (event || f.stage !== stage) return event;
  }
  if (!f.titanTime && !(controls.right || controls.forward || controls.up)) return;
  const move = stage === 'titanFlight' ? fly : sail;
  while (dt > 1e-10) {
    const step = Math.min(dt, 1 / 30), t = f.titanTime;
    advanceTitanClock(f, step);
    move(f, controls, f.titanTime - t, titanWeather(f));
    if (Math.floor(t) !== Math.floor(f.titanTime) || f.stage !== stage) mapTitan(f);
    if (f.stage !== stage || f.result) break;
    dt -= step;
  }
}

// Save a flying aircraft only with room to level out after a restore.
// Wind can add up to 9 m/s to the indicated airspeed.
function safeCruise(f) {
  if (!(f.speed >= (f.titanLandings ? 0 : 19) && f.speed <= FAST && Math.abs(f.climb) <= 41 && Math.abs(f.bank) <= 44 &&
      f.altitude <= CEILING && Math.abs(f.pitch - Math.atan2(f.climb, Math.max(15, f.speed)) / DEG) < 1e-8 &&
      Math.hypot(f.vx - sinHeading(f) * f.speed, f.vy - cosHeading(f) * f.speed) <= 9)) return false;
  for (const seconds of [0, 3, 6, 9]) {
    const ground = titanHeight(f.x + f.vx * seconds, f.y + f.vy * seconds, f.titanSeed);
    if (f.altitude + Math.min(f.climb, 0) * seconds < Math.max(0, ground) + 150) return false;
  }
  return true;
}

/** Check wing release, splashdown, anchored dives, takeoff and recovery.
 * Earth entry replaces the shared aircraft fields but keeps the local history. */
export function safeTitanFlight(f) {
  const { stage, titanTime, titanEpoch, titanDives, titanLandings, titanAnchored, titanEvidence, homebound } = f;
  if (f.result || f.titanSeed !== TITAN_SEED || typeof f.titanFree !== 'boolean' || !validTitanSurvey(f) ||
      ![titanTime, titanEpoch, f.elapsed].every(t => Number.isFinite(t) && t >= 0) ||
      !(Math.abs(f.titanOffset) <= TITAN_CHUTE.drift && f.heading >= 0 && f.heading < 360) ||
      !Number.isSafeInteger(titanLandings) || !Number.isSafeInteger(titanDives) ||
      titanLandings < 0 || titanDives < 0 || typeof titanEvidence !== 'boolean' ||
      f.titanRecovered !== !!homebound || titanAnchored !== (!titanFlying(f) && !homebound)) return false;
  // Even the fastest tailwind cannot carry the boat or its anchor
  // farther from wing release than this in the available local time.
  const reachable = (x, y) => Math.hypot(x - (f.titanOffset ?? 0), y - RELEASE_Y) <= 130 * titanTime;
  const end = homebound && stage !== 'titanLaunch' ? f.returnEpoch : f.missionTime;
  if (!titanMapped(f, f.titanOffset, RELEASE_Y) || end !== titanEpoch + titanTime) return false;
  if (!titanTime) return matches(f, { ...titanFlightFields(f), titanRadar: f.titanRadar,
    titanTarget: f.titanTarget, titanCatalog: f.titanCatalog });
  if (!titanLandings && (stage !== 'titanFlight' || titanDives ||
      Math.abs(f.altitude - TITAN_CHUTE.release) > 41 * titanTime)) return false;
  if (titanLandings && titanTime < TITAN_CHUTE.release / 41) return false;
  if (!homebound && !reachable(f.x, f.y)) return false;
  if (!titanDives) {
    if (titanEvidence || titanAnchored || f.anchorX !== 0 || f.anchorY !== 0) return false;
  } else if (!reachable(f.anchorX, f.anchorY) ||
      !(titanDepth(f.anchorX, f.anchorY, f.titanSeed) >= TITAN_DIVE.depth)) return false;
  if (homebound) return titanEvidence && !f.titanFree &&
    (stage === 'entry' || matches(f, { ...stopped, ...carrierAt(titanTime) }));
  if (stage === 'titanFlight') {
    const takeoff = titanLandings > 0 && f.altitude === 2 && f.climb === 5 && f.pitch === 12 && f.bank === 0 &&
      f.speed === Math.hypot(f.vx, f.vy) && f.speed <= 36 && titanDepth(f.x, f.y, f.titanSeed) >= DRAFT;
    if (!takeoff && !safeCruise(f)) return false;
    // At a steep shore even an immediate climb can hit land. Keep the
    // sailing checkpoint so the pilot can turn around before taking off.
    const preview = { ...f };
    flyTitanFlight(preview, takeoff ? { up: 1 } : {}, 1.5);
    return !preview.result && preview.stage === stage;
  }
  if (!(f.altitude === 0 && titanDepth(f.x, f.y, f.titanSeed) >= DRAFT)) return false;
  if (titanAnchored) return matches(f, { ...stopped, x: f.anchorX, y: f.anchorY });
  return f.bank === 0 && f.pitch === 0 && f.climb === 0 && f.speed === Math.hypot(f.vx, f.vy) && f.speed <= 36;
}
