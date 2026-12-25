import { ORBIT_ALTITUDE, clamp } from './departure.mjs';
import { BURN } from './return.mjs';
import { ellipsePosition, polar } from './transfer-orbit.mjs';

export const DAY = 86400;
export const AU = 149597870.7;
const SUN_MU = 132712440018; // km³/s²
const TAU = 2 * Math.PI;
const rate = radius => Math.sqrt(SUN_MU / radius ** 3);
const EARTH = { orbit: AU, radius: 6371, park: ORBIT_ALTITUDE / 1000, mu: 398600, aim: 65 };
const MARS = { orbit: 1.52368 * AU, radius: 3390, park: 250, mu: 42828, aim: 45 };
const SYNODIC = TAU / (rate(EARTH.orbit) - rate(MARS.orbit));
const WARPS = [1, 3600, DAY, 5 * DAY, 12 * DAY];
const TRIM_STEP = 5; // m/s per assisted steering pulse
const CORRIDOR = 5; // km either side of the target periapsis
const CENTER_STEPS = 4;
const MIN_TRIM = (CENTER_STEPS - 1) * TRIM_STEP;

export const MARS_TRANSFER_STAGES = [
  'marsNode', 'marsCoast', 'marsTrim', 'marsFinal', 'marsApproach',
  'homeNode', 'homeCoast', 'homeTrim', 'homeFinal', 'homeApproach',
];
export const marsTransferring = ({ stage }) => MARS_TRANSFER_STAGES.includes(stage);
export const marsTransferNode = ({ stage }) => stage === 'marsNode' || stage === 'homeNode';
export const marsTransferTrim = ({ stage }) => stage === 'marsTrim' || stage === 'homeTrim';
export const marsTransferCoast = ({ stage }) => ['marsCoast', 'marsFinal', 'homeCoast', 'homeFinal'].includes(stage);
export const marsTransferMap = flight => marsTransferNode(flight) || marsTransferTrim(flight) ||
  (marsTransferCoast(flight) && flight.showTrajectory);

// Tangential departure from a circular orbit. Signed eccentricity lets the
// return start at aphelion. Faster options stop at the first orbit crossing.
function transfer(from, to, extra) {
  const r = from.orbit;
  const circular = rate(r) * r;
  const speed = circular * Math.sqrt(2 * to.orbit / (r + to.orbit)) + Math.sign(to.orbit - r) * extra;
  const a = 1 / (2 / r - speed ** 2 / SUN_MU);
  const e = 1 - r / a;
  const b = a * Math.sqrt(1 - e ** 2);
  const n = rate(a);
  const end = extra ? Math.acos((1 - to.orbit / a) / e) : Math.PI;
  const duration = (end - e * Math.sin(end)) / n;
  const span = Math.atan2(b * Math.sin(end), a * (Math.cos(end) - e));
  // Differentiate the ellipse at the crossing in the departure frame.
  const endRate = n / (1 - e * Math.cos(end));
  const vx = -a * Math.sin(end) * endRate, vy = b * Math.cos(end) * endRate;
  const parking = Math.sqrt(from.mu / (from.radius + from.park));
  const injection = Math.round(1000 * (Math.hypot(Math.SQRT2 * parking, speed - circular) - parking));
  return { a, e, b, n, span, duration, vx, vy, injection, from, to };
}

const EXTRA = [0, 0.2, 0.5, 0.9]; // km/s above the Hohmann departure impulse
const OUTBOUND = EXTRA.map(extra => transfer(EARTH, MARS, extra));
const INBOUND = EXTRA.map(extra => transfer(MARS, EARTH, extra));
export const MIN_MARS_OUTBOUND = OUTBOUND[0].injection + MIN_TRIM;
export const MIN_MARS_INBOUND = INBOUND[0].injection + MIN_TRIM;
export const MARS_TRANSFER_CAPACITY = 6300;

// One epoch for the entire mission. At day 40 Earth crosses longitude
// zero with Mars in position for the first Hohmann transfer.
function longitude(body, seconds) {
  const time = seconds - 40 * DAY;
  return body === EARTH ? rate(AU) * time : Math.PI + rate(MARS.orbit) * (time - OUTBOUND[0].duration);
}

function launchWindow(arc, now) {
  const { from, to, span, duration } = arc;
  const phase = longitude(to, now + duration) - longitude(from, now) - span;
  const wait = phase / (rate(from.orbit) - rate(to.orbit));
  const delay = (wait % SYNODIC + SYNODIC) % SYNODIC;
  // Round away sub-microsecond errors at the window and at whole-day taps.
  if (SYNODIC - delay < 1e-6) return now;
  const rounded = Math.round(delay / DAY) * DAY;
  return now + (Math.abs(delay - rounded) < 1e-6 ? rounded : delay);
}

function closestApproach(arc, start, target, crossing, radius) {
  const { vx, vy, to, duration } = arc;
  const midpoint = duration / 2;
  const c = Math.cos(start), s = Math.sin(start), n = rate(to.orbit);
  // Relative velocity if the correction aimed at the planet's center.
  const x = vx * c - vy * s + target.y * n + (target.x - crossing.x) / midpoint;
  const y = vx * s + vy * c - target.x * n + (target.y - crossing.y) / midpoint;
  // Aiming off-center by r also adds r / midpoint to that velocity.
  // Choose r perpendicular to the final relative velocity at the hold.
  const angle = Math.atan2(y, x) - Math.acos(-radius / (midpoint * Math.hypot(x, y)));
  const offset = polar(radius, angle);
  return { x: target.x + offset.x, y: target.y + offset.y };
}

/** Add these flat fields at Kestrel or after the Mars rendezvous. Reserves are in m/s. */
export function marsTransferFields(homebound, reserve = homebound ? 0 : MIN_MARS_INBOUND) {
  return {
    stage: homebound ? 'homeNode' : 'marsNode', homebound, transferReserve: reserve,
    windowOffset: 4, burnIndex: 0, warpIndex: WARPS.length - 1, trimStep: 0,
    nodeTime: 0, injectionTime: 0, burnPilotTime: 0, transferTime: 0, showTrajectory: false, entryBurn: 0,
  };
}

const arcFor = flight => (flight.homebound ? INBOUND : OUTBOUND)[flight.burnIndex];
const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);

/** Preview and playback in heliocentric km. Times passed to the paths are seconds since injection. */
export function marsTransferPlan(flight) {
  const { homebound, windowOffset, transferTime, trimStep, propellant, transferReserve } = flight;
  const node = marsTransferNode(flight), trimming = marsTransferTrim(flight);
  const arc = arcFor(flight);
  const { from, to, duration, injection } = arc;
  const midpoint = duration / 2;
  const now = node ? flight.missionTime : flight.nodeTime;
  const windowTime = launchWindow(arc, now);
  const departureTime = windowTime + windowOffset * DAY;
  const start = longitude(from, departureTime);
  const earth = time => polar(AU, longitude(EARTH, departureTime + time));
  const mars = time => polar(MARS.orbit, longitude(MARS, departureTime + time));
  const target = (homebound ? earth : mars)(duration);
  const crossing = ellipsePosition(arc, duration, start);
  const miss = distance(crossing, target);
  const aligned = Math.abs(windowOffset) <= 1;
  // Guidance prices the intercept impulse at half flight time. In the
  // magnified approach the pilot trims the assisted pass by 5 km per pulse.
  const course = Math.round(1000 * miss / midpoint);
  const planned = node || flight.stage === 'marsCoast' || flight.stage === 'homeCoast';
  const available = propellant - (node ? injection : 0) - transferReserve;
  const center = homebound ? CENTER_STEPS : -CENTER_STEPS;
  const suggested = available >= course + CENTER_STEPS * TRIM_STEP ? center : center - Math.sign(center);
  const steps = planned ? suggested : trimStep;
  const periapsis = to.aim + (steps - center) * CORRIDOR;
  const inside = Math.abs(periapsis - to.aim) <= CORRIDOR;
  const trim = course + Math.abs(steps) * TRIM_STEP;
  const remaining = propellant - (node ? injection : 0) - (planned || trimming ? trim : 0);
  const affordable = remaining >= transferReserve;
  const ready = aligned && affordable && inside;
  const sign = homebound ? -1 : 1;
  const launch = polar(sign * (from.radius + from.park), start);
  const approach = closestApproach(arc, start, target, crossing, to.radius + periapsis);
  function path(time) {
    const p = ellipsePosition(arc, time, start);
    // Blend out the parking orbit. At midpoint apply a velocity change so
    // the corrected arc ends at the selected altitude above the moving planet.
    const left = Math.max(0, 1 - time / midpoint);
    const corrected = aligned ? Math.max(0, time / midpoint - 1) : 0;
    return {
      x: p.x + left * launch.x + corrected * (approach.x - crossing.x),
      y: p.y + left * launch.y + corrected * (approach.y - crossing.y),
    };
  }
  const ship = path(transferTime);
  return {
    delay: departureTime - now, departureTime, duration, midpoint, warp: WARPS[flight.warpIndex],
    taps: -windowOffset, trimTaps: suggested - trimStep, aligned, inside, affordable, ready, miss,
    injection, course, trim, cost: injection + trim, remaining, periapsis, aim: to.aim, corridor: CORRIDOR,
    earth, mars, target, path, ship, sunDistance: Math.hypot(ship.x, ship.y),
    earthDistance: distance(ship, earth(transferTime)), marsDistance: distance(ship, mars(transferTime)),
  };
}

const entryBurn = ({ aim, periapsis, corridor }) => BURN + 4 * (aim - periapsis) / corridor;

/** Reprice both burns before accepting a transfer or a later handoff on the same arc. */
export function safeMarsTransfer(flight) {
  const { stage, homebound, propellant, burnIndex, warpIndex, transferTime, burnPilotTime, trimStep } = flight;
  const fuel = homebound ? flight.homeFuel : MARS_TRANSFER_CAPACITY;
  const start = marsTransferFields(homebound);
  if (homebound && (fuel < MIN_MARS_INBOUND || fuel > MARS_TRANSFER_CAPACITY - MIN_MARS_OUTBOUND)) return false;
  if (stage === start.stage) {
    return propellant === fuel && Object.entries(start).every(([key, value]) => flight[key] === value);
  }
  if (!Number.isInteger(burnIndex) || !arcFor(flight) || !Number.isInteger(warpIndex) || !WARPS[warpIndex] ||
      !Number.isInteger(flight.windowOffset) || !Number.isInteger(trimStep) || flight.showTrajectory ||
      flight.transferReserve !== start.transferReserve || flight.nodeTime <= 0 ||
      burnPilotTime < flight.orbitTime || burnPilotTime > flight.elapsed) return false;
  const coast = homebound ? 'homeCoast' : 'marsCoast';
  const first = stage === coast || marsTransferTrim(flight);
  const halfway = marsTransferTrim(flight) || stage === 'marsFinal' || stage === 'homeFinal';
  // At the trim hold the pilot has not entered any pulses yet. Reconstruct
  // the suggested correction to check the remaining budget.
  const plan = marsTransferPlan(first ? { ...flight, stage: coast } : flight);
  if (!plan.ready || plan.delay < 0 || flight.injectionTime !== plan.departureTime ||
      transferTime !== (stage === coast ? 0 : halfway ? plan.midpoint : plan.duration) ||
      propellant !== fuel - plan.injection - (first ? 0 : plan.trim)) return false;
  if ((first && trimStep !== 0) || (stage === coast && warpIndex !== start.warpIndex) ||
      (marsTransferCoast(flight) && burnPilotTime !== flight.elapsed)) return false;
  const arrival = flight.injectionTime + transferTime;
  if (marsTransferring(flight) || stage === 'marsEntry' || stage === 'entry') {
    if (flight.missionTime !== arrival) return false;
  } else if (flight.missionTime <= arrival) return false;
  if (!homebound && !marsTransferring(flight) && flight.entryPass !== plan.periapsis) return false;
  return flight.entryBurn === (stage === 'entry' ? entryBurn(plan) : 0);
}

/** Consume one discrete command. Only coast and launch advance the simulated clock. */
export function flyMarsTransfer(flight, { right = 0, up = 0, forward = 0, brake = false }, dt) {
  flight.elapsed += dt;
  const { homebound } = flight;
  if (marsTransferNode(flight)) {
    if (!right && !up && !brake) return;
    flight.burnIndex = clamp(flight.burnIndex + up, 0, EXTRA.length - 1);
    const wait = launchWindow(arcFor(flight), flight.missionTime) - flight.missionTime;
    flight.windowOffset = clamp(flight.windowOffset + right, -Math.min(10, Math.floor(wait / DAY)), 10);
    if (!brake) return;
    const plan = marsTransferPlan(flight);
    if (!plan.ready) return;
    flight.propellant -= plan.injection;
    flight.nodeTime = flight.missionTime;
    flight.injectionTime = flight.missionTime = plan.departureTime;
    flight.burnPilotTime = flight.elapsed;
    flight.stage = homebound ? 'homeCoast' : 'marsCoast';
    return;
  }
  if (marsTransferCoast(flight)) {
    flight.warpIndex = clamp(flight.warpIndex + forward, 0, WARPS.length - 1);
    if (brake) flight.showTrajectory = !flight.showTrajectory;
    const first = flight.stage === 'marsCoast' || flight.stage === 'homeCoast';
    const stop = arcFor(flight).duration / (first ? 2 : 1);
    flight.transferTime = Math.min(stop, flight.transferTime + dt * WARPS[flight.warpIndex]);
    flight.missionTime = flight.injectionTime + flight.transferTime;
    if (flight.transferTime === stop) {
      flight.stage = first ? (homebound ? 'homeTrim' : 'marsTrim') : (homebound ? 'homeApproach' : 'marsApproach');
      flight.showTrajectory = false;
    }
    return;
  }
  if (marsTransferTrim(flight)) {
    flight.trimStep = clamp(flight.trimStep + right, -6, 6);
    if (!brake) return;
    const plan = marsTransferPlan(flight);
    if (!plan.ready) return;
    flight.propellant -= plan.trim;
    flight.burnPilotTime = flight.elapsed;
    flight.stage = homebound ? 'homeFinal' : 'marsFinal';
    return;
  }
  if (!brake) return;
  if (flight.stage === 'marsApproach') return 'mars';
  if (flight.stage === 'homeApproach') {
    flight.entryBurn = entryBurn(marsTransferPlan(flight));
    return 'entry';
  }
}
