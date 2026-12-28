import { clamp } from './departure.mjs';
import { subPosition } from './europa-ocean.mjs';
import { TITAN_DIVE, advanceTitanClock, titanFlying } from './titan-flight.mjs';
import { discoverTitan, titanDiscovered } from './titan-survey.mjs';
import { titanDepth, titanSite } from './titan-world.mjs';

export const TITAN_SUB_STAGES = ['titanDive'];
export const TITAN_SONAR_RANGE = 200;
export const titanDiving = ({ stage }) => TITAN_SUB_STAGES.includes(stage);
export const titanSubTap = (f, code) => titanDiving(f) && code === 'Space';

const WARP = 6, DRIVE = 16, LIFT = 11, THRUST = 26;
const SURFACE = 3, RELEASE = 12, CLEARANCE = 4;
const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
const boat = f => ({ x: f.anchorX, y: f.anchorY, depth: SURFACE, radius: 13, tolerance: 5, name: 'Boat' });
const transects = [
  { site: titanSite('rings'), dx: 0, dy: 66, log: 'subRings' },
  { site: titanSite('spires'), dx: 54, dy: 0, log: 'subSpires' },
];

function station({ site, dx, dy }, second) {
  const sign = second ? 1 : -1;
  return { x: site.x + dx * sign, y: site.y + dy * sign, depth: second ? 102 : 80,
    radius: 19, tolerance: 12, name: dx ? second ? 'East' : 'West' : second ? 'North' : 'South' };
}

const inside = (p, target) => distance(p, target) <= target.radius && Math.abs(p.depth - target.depth) <= target.tolerance;
const speed = f => Math.hypot(f.subVx, f.subVy, f.subSink);
const stopped = f => speed(f) <= 0.4;
const reading = (name, time = 0, { x = 0, y = 0, depth = 0 } = {}) =>
  ({ [name]: time, [name + 'X']: x, [name + 'Y']: y, [name + 'Depth']: depth });
const origin = (f, name) => ({ x: f[name + 'X'], y: f[name + 'Y'], depth: f[name + 'Depth'] });

/** Deploy beneath the real floatplane. The survey log retains the first dive to resolve each site. */
export function titanSubFields(f) {
  return {
    stage: 'titanDive', subStart: f.titanTime, subX: f.anchorX, subY: f.anchorY, subDepth: RELEASE,
    subVx: 0, subVy: 0, subSink: 0, subDocked: false, subSite: '',
    subRings: f.subRings ?? 0, subSpires: f.subSpires ?? 0,
    ...reading('subPing'), ...reading('subFirst'), ...reading('subSecond'),
  };
}

/** Return a pulse in world coordinates, fixed at the position of the sounder when fired. */
export function titanPulse(f) {
  const radius = (f.titanTime - f.subPing) * 17;
  return f.subPing && radius < TITAN_SONAR_RANGE ? { ...origin(f, 'subPing'), radius } : null;
}

export function titanSubTarget(f) {
  const p = subPosition(f), home = boat(f);
  const line = transects.find(({ site }) => f.subSite ? site.id === f.subSite : distance(p, site) <= 600);
  const first = line && station(line, false), second = line && station(line, true);
  const target = !line || f.subSecond ? home : f.subFirst ? second : first;
  const dock = inside(p, home) && stopped(f);
  const near = inside(p, target);
  const sound = target !== home && near && stopped(f);
  const drift = v => v * Math.abs(v) / (2 * THRUST);
  return { line, home, first, second, target, dock, near, sound, speed: speed(f),
    east: target.x - p.x - drift(f.subVx), north: target.y - p.y - drift(f.subVy),
    down: target.depth - p.depth - drift(f.subSink), range: distance(p, target),
    clearance: titanDepth(p.x, p.y, f.titanSeed) - p.depth };
}

function sonar(f) {
  const { line, sound, dock } = titanSubTarget(f);
  if (dock) {
    f.subDocked = true;
    return f.subSecond ? 'delivered' : 'surfaced';
  }
  const position = subPosition(f);
  Object.assign(f, reading('subPing', f.titanTime, position));
  if (!sound) return;
  if (!f.subFirst) {
    f.subSite = line.site.id;
    Object.assign(f, reading('subFirst', f.titanTime, position));
  } else {
    Object.assign(f, reading('subSecond', f.titanTime, position));
    if (discoverTitan(f, line.site.id)) f[line.log] = f.titanDives;
  }
}

// Releasing the controls engages position hold. The altimeter interlock
// stops a jet before it can drive the vehicle into a spire or through land.
function propel(f, { right = 0, up = 0, forward = 0 }, dt) {
  const drive = DRIVE / Math.max(1, Math.hypot(right, up));
  const step = (key, target) => {
    const start = f[key];
    f[key] += clamp(target - start, -THRUST * dt, THRUST * dt);
    return dt * (start + f[key]) / 2;
  };
  const x = f.subX + step('subVx', right * drive);
  const y = f.subY + step('subVy', up * drive);
  if (titanDepth(x, y, f.titanSeed) >= f.subDepth + CLEARANCE) {
    f.subX = x;
    f.subY = y;
  } else f.subVx = f.subVy = 0;
  const depth = f.subDepth + step('subSink', -forward * LIFT);
  f.subDepth = clamp(depth, SURFACE, titanDepth(f.subX, f.subY, f.titanSeed) - CLEARANCE);
  if (depth !== f.subDepth) f.subSink = 0;
}

/** Tap Space to sound or dock. Only the boat handoff can credit the profile as evidence. */
export function flyTitanSub(f, controls, dt) {
  if (!titanDiving(f) || f.result || f.subDocked) return;
  if (controls.brake) {
    const event = sonar(f);
    if (event) return event;
  }
  while (dt > 1e-10) {
    const step = Math.min(dt, 1 / 30);
    advanceTitanClock(f, step, WARP);
    propel(f, controls, step);
    dt -= step;
  }
}

function validLog(f) {
  let delivered = false;
  for (const { log, site } of transects) {
    const dive = f[log];
    if (!Number.isSafeInteger(dive) || dive < 0 || dive > f.titanDives ||
        !!dive !== titanDiscovered(f, site.id)) return false;
    if (dive === f.titanDives && !(f.subSecond && site.id === f.subSite)) return false;
    if (dive && (dive < f.titanDives || f.subDocked)) delivered = true;
  }
  return (!f.subRings || f.subRings !== f.subSpires) && delivered === f.titanEvidence;
}

/** Check the dive alongside safeTitanFlight, including after relaunch or Earth return. */
export function safeTitanSub(f) {
  if (f.result || !Number.isSafeInteger(f.titanDives) || f.titanDives < 0 ||
      (!titanFlying(f) && !titanDiving(f) && !f.homebound)) return false;
  if (!f.titanDives) return titanFlying(f) && !f.titanEvidence && !f.subStart &&
    !transects.some(({ site }) => titanDiscovered(f, site.id));
  const { subStart, titanTime, subFirst, subSecond, subPing } = f;
  if (!(Number.isFinite(subStart) && subStart > 0 && subStart <= titanTime && Number.isFinite(titanTime)) ||
      f.subDocked !== !titanDiving(f) || f.titanAnchored !== titanDiving(f) ||
      !(titanDepth(f.anchorX, f.anchorY, f.titanSeed) >= TITAN_DIVE.depth) || !validLog(f)) return false;
  const line = transects.find(({ site }) => site.id === f.subSite);
  if ((!line && f.subSite !== '') || !!line !== !!subFirst || (subSecond && !(subFirst && f[line.log]))) return false;
  const submerged = p => [p.x, p.y, p.depth].every(Number.isFinite) &&
    p.depth >= SURFACE && p.depth <= titanDepth(p.x, p.y, f.titanSeed) - CLEARANCE;
  let previous = { ...boat(f), depth: RELEASE }, time = subStart;
  function reachable(p, when) {
    const dt = (when - time) / WARP + 1e-7;
    // The drive and vertical jets are independent, with bounded speed on each axis.
    const possible = when >= time && when <= titanTime && submerged(p) &&
      Math.max(Math.abs(p.x - previous.x), Math.abs(p.y - previous.y)) <= DRIVE * dt &&
      Math.abs(p.depth - previous.depth) <= LIFT * dt;
    previous = p;
    time = when;
    return possible;
  }
  for (const key of ['subFirst', 'subSecond', 'subPing']) {
    const p = origin(f, key);
    if (f[key] === 0) {
      if (p.x !== 0 || p.y !== 0 || p.depth !== 0) return false;
    } else if (!Number.isFinite(f[key]) || !reachable(p, f[key]) ||
        (key !== 'subPing' && !inside(p, station(line, key === 'subSecond')))) return false;
  }
  if ((subFirst && !subPing) || ![f.subVx, f.subVy, f.subSink].every(Number.isFinite) ||
      Math.max(Math.abs(f.subVx), Math.abs(f.subVy)) > DRIVE ||
      Math.abs(f.subSink) > LIFT || !reachable(subPosition(f), titanTime)) return false;
  return !f.subDocked || (inside(subPosition(f), boat(f)) && stopped(f));
}
