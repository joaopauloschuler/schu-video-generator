import { ORBIT_ALTITUDE, clamp } from './departure.mjs';
import { BURN } from './return.mjs';

// Assisted coplanar transfers. Earth supplies the coast gravity. The Moon
// travels on a circle and its gravity enters the departure and capture burns.
const MU = 398600;
const PARK = 6371 + ORBIT_ALTITUDE / 1000;
const LOW_MOON = 1737 + 100;
export const MOON_DISTANCE = 384400;
const OUTER = MOON_DISTANCE - LOW_MOON;
const rate = radius => Math.sqrt(MU / radius ** 3);
const MOON_RATE = rate(MOON_DISTANCE);
const EARTH_SPIN = 2 * Math.PI / 86164;
const WARPS = [1, 60, 1200, 6000, 16000];
const lastStep = homebound => homebound ? 25 : 32;

export const TRANSFER_STAGES = ['moonNode', 'moonCoast', 'moonCapture', 'earthNode', 'earthCoast', 'earthApproach'];
export const transferring = flight => TRANSFER_STAGES.includes(flight.stage);
export const transferNode = ({ stage }) => stage === 'moonNode' || stage === 'earthNode';
export const transferCoast = ({ stage }) => stage === 'moonCoast' || stage === 'earthCoast';
export const transferMap = flight => transferNode(flight) || (transferCoast(flight) && flight.showTrajectory);

/** Clip each ellipse at its first crossing of low lunar orbit, well before apoapsis. */
function ellipse(extra) {
  const speed = Math.sqrt(2 * MU * (1 / PARK - 1 / (PARK + OUTER))) + extra / 1000;
  const a = 1 / (2 / PARK - speed ** 2 / MU);
  const e = 1 - PARK / a;
  const b = a * Math.sqrt(1 - e ** 2);
  const end = Math.acos((1 - OUTER / a) / e);
  const span = Math.atan2(b * Math.sin(end), a * (Math.cos(end) - e));
  const n = rate(a);
  const duration = (end - e * Math.sin(end)) / n;
  const earthBurn = Math.round((speed - PARK * rate(PARK)) * 1000);
  // From conservation of angular momentum, v_tangent = speed * PARK / OUTER.
  const lunarSpeed = MOON_RATE * MOON_DISTANCE;
  const excess2 = MU * (2 / OUTER - 1 / a) + lunarSpeed ** 2 - 2 * lunarSpeed * speed * PARK / OUTER;
  const lunarOrbit = Math.sqrt(4903 / LOW_MOON);
  const moonBurn = Math.round(1000 * (Math.sqrt(excess2 + 2 * lunarOrbit ** 2) - lunarOrbit));
  return { a, e, b, n, span, duration, earthBurn, moonBurn };
}

const ARCS = [5, 10, 15, 20, 25, 30, 35].map(ellipse);
const ECONOMY = ARCS[0];
export const MIN_OUTBOUND = ECONOMY.earthBurn + ECONOMY.moonBurn;
export const MIN_INBOUND = ECONOMY.moonBurn;

/** Flat recorder fields. Reserve protects any delta-v needed after arrival. */
export function transferFields(homebound, reserve = 0) {
  return {
    stage: homebound ? 'earthNode' : 'moonNode', homebound, transferReserve: reserve,
    nodeStep: homebound ? 18 : 17, burnIndex: 2, warpIndex: WARPS.length - 1,
    transferTime: 0, injectionTime: 0, injectionPilotTime: 0, showTrajectory: false, entryBurn: 0,
  };
}

function polar(radius, angle) {
  return { x: radius * Math.cos(angle), y: radius * Math.sin(angle) };
}

function position({ a, b, e, n }, time, angle, homebound) {
  const mean = n * time;
  // At e near one, starting Newton's method at the mean can diverge.
  let u = mean ? Math.PI : 0;
  for (let i = 0; i < 12; i++) {
    const delta = (u - e * Math.sin(u) - mean) / (1 - e * Math.cos(u));
    u -= delta;
    if (Math.abs(delta) < 1e-12) break;
  }
  const x = a * (Math.cos(u) - e);
  const y = b * Math.sin(u) * (homebound ? -1 : 1);
  const c = Math.cos(angle), s = Math.sin(angle);
  return { x: c * x - s * y, y: s * x + c * y };
}

/** Plan and playback use this same path. Distances are km, times seconds, burns m/s. */
export function transferPlan(flight) {
  const { homebound, nodeStep, burnIndex, transferTime, warpIndex } = flight;
  const arc = ARCS[burnIndex];
  const { duration, span } = arc;
  const delay = nodeStep * (homebound ? 3600 : 12);
  // Navigation presents one departure window at a time. Its phase origin is
  // the economy intercept, after 5 minutes at Kestrel or 6 hours at the Moon.
  const offset = delay - (homebound ? 21600 : 300);
  const moonStart = MOON_RATE * (offset - (homebound ? 0 : ECONOMY.duration));
  const moon = time => polar(MOON_DISTANCE, moonStart + MOON_RATE * time);
  const periapsis = homebound ? moonStart + span : rate(PARK) * offset - ECONOMY.span;
  const gate = homebound ? ECONOMY.span + EARTH_SPIN * (offset + duration - ECONOMY.duration)
    : moonStart + MOON_RATE * duration;
  const phase = periapsis + (homebound ? 0 : span) - gate;
  const angle = Math.atan2(Math.sin(phase), Math.cos(phase));
  const error = 2 * (homebound ? PARK : OUTER) * Math.sin(angle / 2);
  const window = homebound ? 900 : 3000;
  const aligned = Math.abs(error) <= window;
  const phaseStep = homebound ? (MOON_RATE - EARTH_SPIN) * 3600 : (rate(PARK) - MOON_RATE) * 12;
  let taps = Math.round(-angle / phaseStep);
  if (nodeStep + taps < 0 || nodeStep + taps > lastStep(homebound)) {
    taps = Math.round((Math.sign(angle) * 2 * Math.PI - angle) / phaseStep);
  }
  const injection = homebound ? arc.moonBurn : arc.earthBurn;
  const capture = homebound ? 0 : arc.moonBurn;
  // Allow a small, paid midcourse trim to center the lunar intercept. On
  // return the entry guidance absorbs offsets inside the downrange corridor.
  const trim = !homebound && aligned ? Math.round(2000 * Math.abs(error) / duration) : 0;
  const cost = injection + capture + trim;
  const remaining = flight.propellant - (transferNode(flight) ? cost : capture);
  const affordable = remaining >= flight.transferReserve;
  function path(time) {
    if (homebound) return position(arc, duration - time, periapsis, true);
    const fraction = aligned ? time / duration : 0;
    const correction = angle * fraction ** 2 * (3 - 2 * fraction);
    return position(arc, time, periapsis - correction, false);
  }
  const ship = path(transferTime);
  const currentMoon = moon(transferTime);
  return {
    delay, duration, injection, capture, trim, cost, remaining, error, window, aligned, affordable,
    ready: aligned && affordable, taps, warp: WARPS[warpIndex], gate, moon, path, ship,
    earthDistance: Math.hypot(ship.x, ship.y),
    moonDistance: Math.hypot(ship.x - currentMoon.x, ship.y - currentMoon.y),
  };
}

/** One discrete command per press. The mission clock holds at the node and arrival. */
export function flyTransfer(flight, { right = 0, up = 0, brake = false, forward = 0 }, dt) {
  flight.elapsed += dt;
  const { homebound } = flight;
  if (transferNode(flight)) {
    flight.nodeStep = clamp(flight.nodeStep + right, 0, lastStep(homebound));
    flight.burnIndex = clamp(flight.burnIndex + up, 0, ARCS.length - 1);
    if (!brake) return;
    const plan = transferPlan(flight);
    if (!plan.ready) return;
    flight.propellant -= plan.injection + plan.trim;
    flight.missionTime += plan.delay;
    flight.injectionTime = flight.missionTime;
    flight.injectionPilotTime = flight.elapsed;
    flight.stage = homebound ? 'earthCoast' : 'moonCoast';
    return;
  }
  if (transferCoast(flight)) {
    flight.warpIndex = clamp(flight.warpIndex + forward, 0, WARPS.length - 1);
    if (brake) flight.showTrajectory = !flight.showTrajectory;
    const { duration } = ARCS[flight.burnIndex];
    flight.transferTime = Math.min(duration, flight.transferTime + dt * WARPS[flight.warpIndex]);
    flight.missionTime = flight.injectionTime + flight.transferTime;
    if (flight.transferTime === duration) flight.stage = homebound ? 'earthApproach' : 'moonCapture';
    return;
  }
  if (!brake) return;
  if (flight.stage === 'earthApproach') {
    // Aerobraking is assisted through the high-energy pass. Match the runway
    // model's equivalent deorbit burn for the remaining entry and glide.
    const { error, window } = transferPlan(flight);
    flight.entryBurn = BURN + 4 * error / window;
    return 'entry';
  }
  if (flight.stage === 'moonCapture') {
    flight.propellant -= ARCS[flight.burnIndex].moonBurn;
    return 'captured';
  }
}
