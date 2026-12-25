import { clamp } from './departure.mjs';
import { cargoMetrics } from './lunar.mjs';
import { ellipsePosition } from './transfer-orbit.mjs';
import { SHELL_DEPTH, boreFields, meltIce, tunnelX, validIcePath, winchVial } from './europa-bore.mjs';
export { europaWinchFields } from './europa-bore.mjs';

export const EUROPA_ICE_STAGES = ['europaDescent', 'europaLanded', 'iceMelt', 'iceWinch',
  'europaLift', 'europaClimb', 'europaOrbit'];
export const europaOnIce = ({ stage }) => EUROPA_ICE_STAGES.includes(stage);
export const europaIceTap = ({ stage }, code) => code === 'Space' &&
  ['europaLanded', 'europaLift', 'europaOrbit'].includes(stage);

export const ICE_SITE = { offset: 7, sink: 1.8, drift: 1.2 };
const GRAVITY = 1.315, STEER = 2.4, DESCENT = 3.2;
const BOOST = 10, BOOST_LIMIT = 70, INJECTION = 1490;
const RADIUS = 1561, MU = 3203, LOW = RADIUS + 15, HIGH = RADIUS + 100;
const a = (LOW + HIGH) / 2, n = Math.sqrt(MU / a ** 3);
const arc = { a, e: 1 - LOW / a, b: Math.sqrt(LOW * HIGH), n };
const orbitalSpeed = radius => 1000 * Math.sqrt(MU * (2 / radius - 1 / a));
const circular = 1000 * Math.sqrt(MU / HIGH);
const INSERTION = Math.ceil(circular - orbitalSpeed(HIGH));
export const EUROPA_TURN = 90, EUROPA_RCS = 50;
const RESERVE = BOOST_LIMIT + INJECTION + INSERTION + EUROPA_RCS;
const DESCENT_FUEL = 58;
const HEIGHT = 48, FAST_SINK = 6;
const MIN_DESCENT_BURN = GRAVITY * HEIGHT / FAST_SINK + DESCENT - ICE_SITE.sink;
const epsilon = 1e-8;
export const iceDescentFuel = flight => flight.landerFuel - RESERVE;

// A guided deorbit leaves the orbiter at 100 km. All later burns use the lander tank.
export function europaDescentFields() {
  return {
    stage: 'europaDescent', descending: false, altitude: HEIGHT, sink: DESCENT,
    x: -18, y: -11, vx: 1.8, vy: -0.8, ax: 0, ay: 0, speed: Math.hypot(DESCENT, 1.8, 0.8), throttle: 0,
    landerFuel: RESERVE + DESCENT_FUEL, descentBurn: 0, iceLanded: false,
    siteX: 0, siteY: 0, iceSink: 0, iceDrift: 0, ...boreFields(),
    boostBurn: 0, climb: 0, turnHeight: 0, climbTime: 0, europaOrbitReached: false,
  };
}

/** Distance to the nearest fracture across two oblique families of lineae. */
export function iceFault(x, y) {
  const a = x + 0.58 * y + 2.3 * Math.sin(y / 6) + 0.6 * Math.sin(x / 2);
  const b = y - 0.36 * x + 2.6 * Math.cos(x / 8) + 0.4 * Math.cos(y);
  return Math.min(20 * Math.abs(Math.cos(a / 20)), 12 * Math.abs(Math.cos(b / 12)));
}

/** Paired ridges flank the cracks. The ice under all four feet is level inside the ring. */
export function iceHeight(x, y, fault = iceFault(x, y)) {
  const r = Math.hypot(x, y), relief = clamp((r - 12) / 10, 0, 1);
  const ridge = 2.3 * Math.exp(-((fault - 3.4) ** 2) / 2) - 1.5 * Math.exp(-(fault ** 2) / 1.5);
  const waves = Math.sin(x / 5 + y / 3) * 0.21 + Math.cos(x / 7 - y / 9) * 0.55;
  return relief * (ridge * (1 + 0.26 * Math.sin(y / 2)) + waves);
}

/** The jets brake lateral drift when the stick springs back to center. */
export function iceLanding(flight) {
  const { x, y, vx, vy, altitude } = flight;
  const stop = v => v * Math.abs(v) / (2 * STEER);
  return { ...cargoMetrics(flight), clearance: altitude - iceHeight(x, y), stopX: x + stop(vx), stopY: y + stop(vy) };
}

function descend(flight, { right = 0, up = 0, forward = 0, brake }, dt) {
  if (!dt || (!flight.descending && !(right || up || forward || brake))) return;
  flight.descending = true;
  const { x, y, vx, vy, altitude, sink } = flight;
  const stick = brake ? 0 : 4 / Math.max(1, Math.hypot(right, up));
  const ax = clamp((right * stick - vx) / dt, -STEER, STEER);
  const ay = clamp((up * stick - vy) / dt, -STEER, STEER);
  const target = brake ? 0 : forward > 0 ? 0.95 : forward < 0 ? FAST_SINK : DESCENT;
  const lift = GRAVITY + clamp((sink - target) / dt, -GRAVITY, 3);
  const cost = Math.hypot(ax, ay, lift);
  let t = cost ? Math.min(dt, iceDescentFuel(flight) / cost) : dt;
  function advance(seconds) {
    flight.x = x + (vx + 0.5 * ax * seconds) * seconds;
    flight.y = y + (vy + 0.5 * ay * seconds) * seconds;
    flight.altitude = altitude - (sink + 0.5 * (GRAVITY - lift) * seconds) * seconds;
    return flight.altitude <= iceHeight(flight.x, flight.y);
  }
  const contact = advance(t);
  if (contact) {
    let lo = 0;
    while (t - lo > 1e-10) {
      const middle = (lo + t) / 2;
      if (advance(middle)) t = middle;
      else lo = middle;
    }
    advance(t);
  }
  flight.missionTime += t;
  flight.descentBurn += cost * t;
  flight.landerFuel = RESERVE + DESCENT_FUEL - flight.descentBurn;
  flight.vx = vx + ax * t;
  flight.vy = vy + ay * t;
  flight.sink = sink + (GRAVITY - lift) * t;
  flight.speed = Math.hypot(flight.vx, flight.vy, flight.sink);
  Object.assign(flight, { ax, ay, throttle: cost / BOOST });
  if (contact) {
    const landing = iceLanding(flight);
    flight.altitude = iceHeight(flight.x, flight.y);
    if (landing.offset > ICE_SITE.offset) flight.result = 'Fractured ice';
    else if (landing.sink > ICE_SITE.sink) flight.result = 'Hard ice landing';
    else if (landing.drift > ICE_SITE.drift) flight.result = 'Skidded on ice';
    else Object.assign(flight, { stage: 'europaLanded', iceLanded: true, siteX: flight.x, siteY: flight.y,
      iceSink: landing.sink, iceDrift: landing.drift, vx: 0, vy: 0, sink: 0, speed: 0 });
  } else if (iceDescentFuel(flight) <= epsilon) flight.result = 'Ice descent fuel depleted';
  else if (Math.hypot(flight.x, flight.y) > 75) flight.result = 'Left ice field';
  if (flight.result || contact) flight.throttle = flight.ax = flight.ay = 0;
}

function lift(flight, { forward = 0, brake }, dt) {
  if (!flight.vialRecovered || (!flight.boostBurn && forward <= 0)) return;
  if (brake && flight.altitude >= EUROPA_TURN) {
    flight.turnHeight = flight.altitude;
    flight.throttle = 1;
    flight.stage = 'europaClimb';
    return;
  }
  if (!dt) return;
  const burn = forward > 0 ? Math.min(BOOST * dt, BOOST_LIMIT - flight.boostBurn) : 0;
  const dv = burn - GRAVITY * dt;
  flight.iceLanded = false;
  flight.boostBurn += burn;
  flight.landerFuel -= burn;
  flight.missionTime += dt;
  flight.throttle = burn / (BOOST * dt);
  flight.altitude += (flight.climb + dv / 2) * dt;
  flight.climb += dv;
  flight.speed = Math.abs(flight.climb);
  if (flight.altitude <= 0) {
    flight.altitude = flight.throttle = 0;
    flight.result = 'Europa launch failed';
  }
}

const POWER_TIME = 7, COAST_TIME = 5, ARRIVAL = POWER_TIME + COAST_TIME;
export const europaPower = flight => Math.min(1, flight.climbTime / POWER_TIME);

function climb(flight, dt) {
  const before = europaPower(flight), old = flight.climbTime;
  flight.climbTime = Math.min(ARRIVAL, old + dt);
  const power = europaPower(flight), burn = (power - before) * INJECTION;
  const coast = t => Math.max(0, t - POWER_TIME) * Math.PI / (COAST_TIME * n);
  flight.missionTime += burn / BOOST + coast(flight.climbTime) - coast(old);
  flight.landerFuel -= burn;
  const point = ellipsePosition(arc, coast(flight.climbTime), 0);
  const r = Math.hypot(point.x, point.y);
  const rise = power ** 2 * (3 - 2 * power);
  flight.altitude = flight.turnHeight * (1 - rise) + 1000 * (r - RADIUS) * rise;
  flight.speed = Math.hypot(flight.climb * (1 - power), orbitalSpeed(r) * power);
  flight.throttle = power < 1 ? 1 : 0;
  if (flight.climbTime === ARRIVAL) flight.stage = 'europaOrbit';
}

/** Held controls in pilot seconds. Deployment, turn and insertion accept zero-time taps. */
export function flyEuropaIce(flight, controls, dt) {
  if (flight.result || flight.europaOrbitReached || (flight.stage === 'iceMelt' && flight.breakthrough)) return;
  flight.elapsed += dt;
  switch (flight.stage) {
    case 'europaDescent': return descend(flight, controls, dt);
    case 'europaLanded':
      if (controls.brake) flight.stage = 'iceMelt';
      return;
    case 'iceMelt': return meltIce(flight, controls, dt);
    case 'iceWinch': return winchVial(flight, controls, dt);
    case 'europaLift': return lift(flight, controls, dt);
    case 'europaClimb': return climb(flight, dt);
    case 'europaOrbit':
      if (!controls.brake || !flight.vialRecovered) return;
      flight.landerFuel -= INSERTION;
      if (Math.abs(flight.landerFuel - EUROPA_RCS) < epsilon) flight.landerFuel = EUROPA_RCS;
      flight.speed = circular;
      flight.europaOrbitReached = true;
      return 'rendezvous';
  }
}

const matches = (flight, fields) => Object.entries(fields).every(([key, value]) => flight[key] === value);

/** Validate a fresh stage boundary. Sub stages keep the probe at breakthrough,
 * and docking may spend the remaining lander fuel and replace the position. */
export function safeEuropaIce(flight) {
  const { stage, siteX, siteY, iceSink, iceDrift, descentBurn, landerFuel, icePath } = flight;
  if (flight.result) return false;
  if (stage === 'europaDescent') return matches(flight, europaDescentFields());
  const orbit = stage === 'europaOrbit';
  const away = stage === 'europaDock' || flight.homebound === true;
  const launched = orbit || away;
  const recovered = launched || stage === 'europaLift';
  const breakthrough = !['europaLanded', 'iceMelt'].includes(stage);
  if (stage === 'europaClimb' || flight.descending !== true || flight.iceLanded !== !launched ||
      !(Math.hypot(siteX, siteY) <= ICE_SITE.offset && iceSink >= 0 && iceSink <= ICE_SITE.sink &&
        iceDrift >= 0 && iceDrift <= ICE_SITE.drift && descentBurn >= MIN_DESCENT_BURN && descentBurn <= DESCENT_FUEL + epsilon) ||
      flight.throttle !== 0 || flight.ax !== 0 || flight.ay !== 0 || flight.europaOrbitReached !== away) return false;
  if (!away && !matches(flight, { x: siteX, y: siteY, vx: 0, vy: 0, sink: 0 })) return false;
  if (breakthrough && !validIcePath(icePath)) return false;
  const depth = breakthrough && !recovered ? SHELL_DEPTH : 0;
  if (!matches(flight, { ...boreFields(), breakthrough, icePath: breakthrough ? icePath : '',
    iceDepth: depth, iceX: breakthrough ? tunnelX(icePath, depth) : 0,
    vialAttached: recovered || stage === 'iceWinch', vialRecovered: recovered })) return false;
  const fuel = RESERVE + DESCENT_FUEL - descentBurn;
  if (!launched) return matches(flight, { altitude: 0, speed: 0, boostBurn: 0, climb: 0, turnHeight: 0,
    climbTime: 0, landerFuel: fuel });
  const { turnHeight, climb, boostBurn } = flight;
  if (!(boostBurn > 0 && boostBurn <= BOOST_LIMIT && turnHeight >= EUROPA_TURN &&
      2 * GRAVITY * turnHeight + climb ** 2 <= boostBurn ** 2 + epsilon && flight.climbTime === ARRIVAL)) return false;
  const budget = fuel - boostBurn - INJECTION - (away ? INSERTION : 0);
  if (flight.homebound) {
    if (!(landerFuel > 0 && landerFuel <= budget + epsilon)) return false;
  } else if (!(Math.abs(landerFuel - budget) < epsilon)) return false;
  return stage === 'entry' || (Math.abs(flight.altitude - 100000) < epsilon &&
    Math.abs(flight.speed - (orbit ? orbitalSpeed(HIGH) : circular)) < epsilon);
}
