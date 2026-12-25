import { clamp } from './departure.mjs';
import { SHELL_DEPTH } from './europa-bore.mjs';
import {
  BERTH, BORE, CAVE_DEPTH, CAVE_END, CAVE_LANES, CAVE_START, PING_SECONDS, TETHER_LENGTH, VENT,
  caveLane, oceanContact, oceanSeed, overlapsCave, pingRadius, separation, sonarMapped, sonarPulses, subPosition, subTether,
} from './europa-ocean.mjs';

export const EUROPA_SUB_STAGES = ['subDive', 'subArm', 'subBack'];
export const europaDiving = ({ stage }) => EUROPA_SUB_STAGES.includes(stage);
export const europaSubTap = (f, code) => europaDiving(f) && f.stage !== 'subArm' && code === 'Space';

const ACCELERATION = 14, LIFT = 9, PING_COST = 1.5, COUPLING = 1.2;
export const CRUSH_DEPTH = 80, LINK_SECONDS = 5, SAMPLE_SECONDS = 2.5;
export const subPressure = depth => (920 * SHELL_DEPTH + 1030 * depth) * 1.315 / 1e6;
const parked = ({ x, y, depth }) => ({ subX: x, subY: y, subDepth: depth,
  subVx: 0, subVy: 0, subSink: 0, subBallast: 0, subCoupling: 0 });
const stowed = { subArmX: 0, subArmY: 0, subArmDepth: 0 };
const collected = { subSealed: true, subSample: SAMPLE_SECONDS };
const capped = (time, limit) => time >= limit - 1e-10 ? limit : Math.max(0, time);

export function europaSubFields({ icePath }) {
  return {
    stage: 'subDive', ...parked(BORE), subSeed: oceanSeed(icePath), subTime: 0,
    subCharge: 100, subLane: 0, subStrain: 0, subContact: '', subImpact: 0,
    subPings: '', subPulse: PING_SECONDS, subMapped: false,
    subEchoSeen: false, subEchoX: 17, subEchoY: 22, subEchoDepth: 26,
    ...stowed, subSample: 0, subSealed: false, subDelivered: false,
  };
}

export function subCurrent({ subTime, subX, subY, subDepth }) {
  const phase = subTime * 0.6 + subDepth / 14;
  const plume = Math.exp(-((subX - VENT.x) ** 2 + (subY - VENT.y) ** 2) / 75);
  return { east: 1.3 * Math.sin(phase + subY / 8), north: 0.9 * Math.cos(phase - subX / 10),
    down: 0.48 * Math.cos(phase + subY / 7) - 1.6 * plume };
}

export function subEcho(f) {
  if (!f.subEchoSeen) return null;
  const point = { x: f.subEchoX, y: f.subEchoY, depth: f.subEchoDepth };
  return { ...point, distance: separation(point, subPosition(f)) };
}

function listen(f, dt) {
  if (f.subPulse < PING_SECONDS) {
    f.subPulse = capped(f.subPulse + dt, PING_SECONDS);
    const [x, y, depth] = f.subPings.slice(f.subPings.lastIndexOf(';') + 1).split(',').map(Number);
    const origin = { x, y, depth }, radius = pingRadius(f);
    if (separation(origin, VENT) <= radius) f.subMapped = true;
    if (Math.hypot(x - f.subEchoX, y - f.subEchoY, depth - f.subEchoDepth) <= radius) f.subEchoSeen = true;
  }
  // The unidentified contact homes in on the source, then circles at close range.
  const echo = subEcho(f);
  if (!echo) return;
  const phase = f.subTime * 0.59;
  let target = { x: f.subX + 6 * Math.cos(phase), y: f.subY + 6 * Math.sin(phase), depth: f.subDepth + 2 };
  if (echo.y < CAVE_START && f.subY >= CAVE_START) target = { x: f.subLane, y: CAVE_START, depth: CAVE_DEPTH };
  if (echo.y > CAVE_END && f.subY <= CAVE_END) target = { x: f.subLane, y: CAVE_END, depth: CAVE_DEPTH };
  const fraction = Math.min(1, dt * (echo.distance > 14 ? 8 : 3.8) / (separation(echo, target) || 1));
  const x = echo.x + (target.x - echo.x) * fraction;
  const y = echo.y + (target.y - echo.y) * fraction;
  const depth = echo.depth + (target.depth - echo.depth) * fraction;
  if (!oceanContact(f.subSeed, x, y, depth, 0.4)) {
    f.subEchoX = x;
    f.subEchoY = y;
    f.subEchoDepth = depth;
  }
}

export function armTarget(f) {
  const x = f.subX + f.subArmX, y = f.subY + f.subArmY, depth = f.subDepth + f.subArmDepth;
  const east = VENT.x - x, north = VENT.y - y, down = VENT.depth - depth;
  const distance = Math.hypot(east, north, down);
  return { x, y, depth, east, north, down, distance, inside: distance <= 0.75 };
}

function sample(f, { right = 0, up = 0, forward = 0, brake }, dt) {
  f.subArmX = clamp(f.subArmX + right * 1.4 * dt, -3, 3);
  f.subArmY = clamp(f.subArmY + up * 1.4 * dt, 0, 6);
  f.subArmDepth = clamp(f.subArmDepth - forward * 1.4 * dt, -3, 3);
  if (!armTarget(f).inside) f.subSample = 0;
  else if (brake) f.subSample = capped(f.subSample + dt, SAMPLE_SECONDS);
  if (f.subSample === SAMPLE_SECONDS) Object.assign(f, collected, stowed, { stage: 'subBack' });
}

const stopping = (velocity, acceleration) => velocity * Math.abs(velocity) / (2 * acceleration);

/** Pilot cues aim for the center of the tunnel before crossing either cliff.
 * The stopping error includes the extra drift while the ballast pump trims. */
export function subTarget(f) {
  const back = f.stage === 'subBack';
  const goal = back ? BORE : BERTH, pos = subPosition(f);
  const speed = Math.hypot(f.subVx, f.subVy, f.subSink);
  const distance = separation(pos, goal);
  const inside = distance <= 5, ready = inside && speed < 0.2 && !f.subBallast;
  const east = pos.x + stopping(f.subVx, ACCELERATION);
  const north = pos.y + stopping(f.subVy, ACCELERATION);
  const depth = pos.depth + stopping(f.subSink, LIFT) + f.subBallast * 0.6;
  const crossing = back ? pos.y > CAVE_START - 6 : pos.y < CAVE_END + 6;
  // The tether changes anchors at the cliff, but the hull still needs clearance to turn.
  const lane = overlapsCave(pos.y) ? caveLane(pos.x) ?? 0 : 0;
  const point = crossing ? { x: lane, y: back ? CAVE_START - 12 : CAVE_END + 12, depth: CAVE_DEPTH } : goal;
  const name = crossing ? 'Cave' : back ? 'Bore' : 'Vent';
  return { ...point, name, east: point.x - east, north: point.y - north, down: point.depth - depth,
    speed, distance, inside, ready };
}

function action(f) {
  const back = f.stage === 'subBack';
  if (f.subMapped && (!back || (f.subSealed && f.subSample === SAMPLE_SECONDS)) && subTarget(f).ready) {
    f.subCoupling = COUPLING;
    return;
  }
  if (f.subPulse < PING_SECONDS) return;
  const origin = [f.subX, f.subY, f.subDepth].map(Math.round).join(',');
  f.subPings += (f.subPings ? ';' : '') + origin;
  f.subPulse = 0;
  f.subCharge = Math.max(0, f.subCharge - PING_COST);
  if (!f.subCharge) f.result = 'Sub battery empty';
}

function couple(f, dt) {
  const back = f.stage === 'subBack', goal = back ? BORE : BERTH;
  const fraction = Math.min(1, dt / f.subCoupling);
  f.subX += (goal.x - f.subX) * fraction;
  f.subY += (goal.y - f.subY) * fraction;
  f.subDepth += (goal.depth - f.subDepth) * fraction;
  f.subCoupling = f.subCoupling <= dt + 1e-10 ? 0 : f.subCoupling - dt;
  if (f.subCoupling) return;
  Object.assign(f, parked(goal), { subContact: '', subImpact: 0, subStrain: 0 });
  if (!back) f.stage = 'subArm';
  else {
    f.subDelivered = true;
    return 'delivered';
  }
}

// Resolve one axis at a time so a glancing blow can slide along the rock.
function move(f, axis, velocity, target, acceleration, dt) {
  const old = f[velocity], next = old + clamp(target - old, -acceleration * dt, acceleration * dt);
  const change = (old + next) * dt / 2;
  f[velocity] = next;
  if (!change) return;
  const start = f[axis];
  f[axis] += change;
  const contact = oceanContact(f.subSeed, f.subX, f.subY, f.subDepth);
  if (!contact) return;
  f[axis] = start;
  f[velocity] = 0;
  if (!f.subImpact && Math.abs(next) > 3) f.subCharge -= 3;
  f.subContact = contact;
  f.subImpact = 1;
}

function propel(f, { right = 0, up = 0, forward = 0 }, dt) {
  const current = subCurrent(f);
  const power = 7 / Math.max(1, Math.hypot(up, right));
  const underway = right || up || forward;
  f.subImpact = Math.max(0, f.subImpact - dt);
  if (!f.subImpact) f.subContact = '';
  // Q floods and E blows the ballast tank. The jets partially counter a
  // cross-current under way and hold position when the pilot lets go.
  const drift = axis => axis ? 1 : underway ? 0.55 : 0;
  f.subBallast += clamp(-forward - f.subBallast, -3 * dt, 3 * dt);
  move(f, 'subX', 'subVx', right * power + drift(right) * current.east, ACCELERATION, dt);
  move(f, 'subY', 'subVy', up * power + drift(up) * current.north, ACCELERATION, dt);
  move(f, 'subDepth', 'subSink', 5 * f.subBallast + drift(forward) * current.down, LIFT, dt);
  if (f.subY < CAVE_START) f.subLane = 0;
  else if (f.subY <= CAVE_END) f.subLane = caveLane(f.subX);
  const { taut } = subTether(f);
  f.subStrain = capped(f.subStrain + dt * (taut ? 1 : -2), LINK_SECONDS);
  f.subCharge = Math.max(0, f.subCharge - dt * (0.12 + (underway ? 0.44 : 0) + 0.1 * Math.abs(f.subBallast)));
  if (!f.subCharge) f.result = 'Sub battery empty';
  else if (f.subDepth >= CRUSH_DEPTH) f.result = 'Pressure hull crushed';
  else if (f.subStrain >= LINK_SECONDS) f.result = 'Tether severed';
}

/** Accept zero-time Space taps at sea and held commands for the arm. */
export function flyEuropaSub(f, controls, dt) {
  if (f.result || f.subDelivered || !europaDiving(f)) return;
  if (controls.brake && !f.subCoupling && f.stage !== 'subArm') action(f);
  if (!dt || f.result) return;
  f.elapsed += dt;
  if (!f.subTime && !f.subPings && !(controls.up || controls.right || controls.forward)) return;
  while (dt > 1e-10) {
    const seconds = Math.min(dt, 1 / 30), stage = f.stage;
    f.subTime += seconds;
    f.missionTime += seconds;
    listen(f, seconds);
    if (f.subCoupling) {
      const event = couple(f, seconds);
      if (event) return event;
    } else if (stage === 'subArm') sample(f, controls, seconds);
    else propel(f, controls, seconds);
    if (f.result || stage !== f.stage) return;
    dt -= seconds;
  }
}

const matches = (f, fields) => Object.entries(fields).every(([key, value]) => f[key] === value);

export function subVialDelivered(f) {
  return f.subDelivered === true && f.subMapped === true && matches(f, collected) && matches(f, parked(BORE));
}

/** Only save a stationary handoff with enough reserve to fly home.
 * Keep the delivery evidence intact after the ice winch takes over. */
export function safeEuropaSub(f) {
  if (f.result || f.breakthrough !== true || typeof f.icePath !== 'string') return false;
  const initial = europaSubFields(f);
  if (f.stage === 'subDive') return matches(f, initial);
  const { stage, subSeed, subPings, subCharge, subPulse, subEchoSeen, subEchoX, subEchoY, subEchoDepth, subTime } = f;
  const delivered = !europaDiving(f);
  if (delivered && !(stage === 'iceWinch' || stage === 'europaLift' || stage === 'europaOrbit' ||
      stage === 'europaDock' || f.homebound === true)) return false;
  if (subSeed !== initial.subSeed || !(subTime > 0 && subPulse >= 0 && subPulse <= PING_SECONDS) ||
      !(subCharge > 0) || (!delivered && subCharge < 35) ||
      typeof subPings !== 'string' || subPings.length > 1024 || !/^-?\d+,-?\d+,\d+(;-?\d+,-?\d+,\d+)*$/.test(subPings)) return false;
  const pulses = sonarPulses(f);
  if (subCharge > 100 - pulses.length * PING_COST ||
      subTime + 1e-6 < (pulses.length - 1) * PING_SECONDS + subPulse ||
      !sonarMapped(pulses, VENT.x, VENT.y, VENT.depth) ||
      pulses.some(p => Math.hypot(p.x, p.y) > TETHER_LENGTH + 50 || p.depth > CRUSH_DEPTH) ||
      ![subEchoX, subEchoY, subEchoDepth].every(Number.isFinite) ||
      oceanContact(subSeed, subEchoX, subEchoY, subEchoDepth, 0.4) || typeof subEchoSeen !== 'boolean') return false;
  if (!subEchoSeen && (subEchoX !== initial.subEchoX || subEchoY !== initial.subEchoY ||
      subEchoDepth !== initial.subEchoDepth || sonarMapped(pulses, subEchoX, subEchoY, subEchoDepth))) return false;
  const expected = { ...initial, stage, subTime, subPings, subPulse, subCharge, subMapped: true,
    subEchoSeen, subEchoX, subEchoY, subEchoDepth, ...parked(delivered ? BORE : BERTH),
    subDelivered: delivered, subLane: delivered ? 0 : f.subLane };
  if (stage !== 'subArm') Object.assign(expected, collected);
  return CAVE_LANES.includes(f.subLane) && !subTether(f).taut && matches(f, expected);
}
