import { clamp, level } from './departure.mjs';
import { cargoMetrics } from './lunar.mjs';
import { ellipsePosition } from './transfer-orbit.mjs';

export const MARS_FLIGHT_STAGES = ['marsEntry', 'marsChute', 'marsDescent', 'marsLift', 'marsClimb', 'marsOrbit'];
export const marsFlying = ({ stage }) => MARS_FLIGHT_STAGES.includes(stage);
export const marsFlightTap = ({ stage }, code) =>
  code === 'Space' && ['marsEntry', 'marsLift', 'marsOrbit'].includes(stage);

const GRAVITY = 3.71;
const ENTRY_SPEED = 4400;
const MAX_BANK = 50, BANK_DRIFT = 0.00000032;
const entrySlope = pass => 0.16 + (45 - pass) * 0.002;
const CANOPY_SINK = 82;
export const CHUTE = { speed: 540, floor: 3000, cut: 480 };
export const chuteReady = ({ speed, altitude }) => speed <= CHUTE.speed && altitude >= CHUTE.floor;
export const SITE = { offset: 8, sink: 2.2, drift: 1.5 };
const HANDOVER = 42, DESCENT = 3.4, STEER = 3;
export const TURN_HEIGHT = 120;
const BOOST = 17, BOOST_LIMIT = 145, INJECTION = 3890;
const RADIUS = 3390, MU = 42828;
const HIGH = RADIUS + 250, LOW = RADIUS + 90;
const a = (LOW + HIGH) / 2;
const transfer = { a, e: 1 - LOW / a, b: Math.sqrt(LOW * HIGH), n: Math.sqrt(MU / a ** 3) };
const speed = r => 1000 * Math.sqrt(MU * (2 / r - 1 / a));
const CIRCULAR = 1000 * Math.sqrt(MU / HIGH);
export const INSERTION = Math.ceil(CIRCULAR - speed(HIGH));
export const MARS_RCS = 50;
const RESERVE = BOOST_LIMIT + INJECTION + INSERTION + MARS_RCS;
const FUEL_EPSILON = 1e-8;
export const descentFuel = flight => flight.landerFuel - RESERVE;

/** The automatic retro burn hands off at rest laterally with fuel for the full descent. */
export function safeMarsDescent(flight) {
  const entry = marsEntryFields(flight.entryPass);
  // The retro burn has constant acceleration. Its final throttle fixes the
  // speed at canopy release and hence the amount of fuel still in the tank.
  const deceleration = BOOST * flight.throttle - GRAVITY;
  const cutSpeed = Math.sqrt(DESCENT ** 2 + 2 * deceleration * (CHUTE.cut - HANDOVER));
  const cost = BOOST * flight.throttle * (cutSpeed - DESCENT) / deceleration;
  return !flight.descending && !flight.marsLanded && flight.altitude === HANDOVER &&
    flight.speed === DESCENT && flight.sink === DESCENT && flight.vx === 0 && flight.vy === 0 &&
    flight.ax === 0 && flight.ay === 0 && cutSpeed >= CANOPY_SINK - 0.001 && flight.throttle < 1 &&
    flight.distance > 0 && flight.distance <= (entry.altitude - CHUTE.floor) / entrySlope(flight.entryPass) &&
    Math.abs(flight.x - entry.x) <= flight.distance * MAX_BANK * BANK_DRIFT + 1e-8 && flight.y === entry.y &&
    Math.abs(entry.landerFuel - flight.landerFuel - cost) < 0.001;
}

/** Check the launch reserve and the orbit before or after circularization. */
export function safeMarsOrbit(flight) {
  const spent = flight.boostBurn + INJECTION + (flight.marsOrbitReached ? INSERTION : 0);
  if (flight.marsLanded || flight.boostBurn <= 0 || flight.boostBurn > BOOST_LIMIT ||
      flight.turnHeight < TURN_HEIGHT || flight.climbTime !== POWER_TIME + COAST_TIME ||
      flight.landerFuel + spent > marsEntryFields().landerFuel) return false;
  if (flight.stage === 'entry') return flight.landerFuel > 0;
  if (Math.abs(flight.altitude - 250000) > 1e-6 || flight.throttle !== 0) return false;
  if (flight.stage === 'marsOrbit') {
    return flight.landerFuel >= MARS_RCS + INSERTION - FUEL_EPSILON && Math.abs(flight.speed - speed(HIGH)) < 1e-6;
  }
  return flight.speed === CIRCULAR && (flight.homebound ? flight.landerFuel > 0 : flight.landerFuel >= MARS_RCS);
}

/** Pad-relative metres east and north. The lakebed is level under all four feet. */
export function terrainHeight(x, y) {
  const r = Math.hypot(x, y);
  const shore = clamp((r - 13) / 20, 0, 1);
  const waves = 0.6 * Math.sin(x / 8 + y / 16) + 0.28 * Math.cos(y / 4) + 0.09 * Math.sin(x - y * 0.5);
  const ridge = Math.sin((x + 0.3 * y) / 24 + Math.sin(y / 16)) + 0.5 * Math.cos(y / 13);
  return shore * shore * (3 - 2 * shore) * (waves + clamp((r - 23) / 76, 0, 1) * (1.3 + 1.7 * ridge));
}

/** The orbiter captures above Mars. The entry capsule separates onto a guided descent. */
export function marsEntryFields(periapsis = 45) {
  return {
    stage: 'marsEntry', entryPass: periapsis, entryStarted: false, bank: 0, heat: 0,
    altitude: 72000, speed: ENTRY_SPEED, distance: 0, sink: 0, throttle: 0, chuteTime: 0,
    landerFuel: RESERVE + 390, descending: false, marsLanded: false,
    x: 15, y: -13 + (periapsis - 45) * 0.4, vx: 0, vy: 0, ax: 0, ay: 0,
  };
}

function enter(flight, { right = 0, brake }, dt) {
  if (brake && chuteReady(flight)) {
    flight.stage = 'marsChute';
    flight.bank = flight.heat = 0;
    return;
  }
  if (!flight.entryStarted && !right) return;
  flight.entryStarted = true;
  const { altitude, speed, bank, entryPass } = flight;
  const seconds = dt * (8 + 3 * clamp((altitude - 9000) / 12000, 0, 1));
  flight.missionTime += seconds;
  // Banking flies a longer path through the air. Heading hold limits the
  // cross-range error, then rolls level for parachute deployment.
  flight.bank = right && speed > 900 ? clamp(bank + right * 58 * dt, -MAX_BANK, MAX_BANK) : level(bank, 70 * dt);
  const density = Math.exp(-altitude / 10800);
  const slope = entrySlope(entryPass);
  const drag = 0.000063 * (1 + 0.82 * Math.abs(flight.bank) / MAX_BANK) * density * speed ** 2;
  flight.speed += (GRAVITY * slope - drag) * seconds;
  flight.sink = Math.min(flight.speed, Math.max(100, flight.speed * slope));
  const travel = Math.sqrt(flight.speed ** 2 - flight.sink ** 2) * seconds;
  flight.distance += travel;
  flight.x += travel * flight.bank * BANK_DRIFT;
  flight.altitude -= flight.sink * seconds;
  const heat = 8.9 * Math.sqrt(density) * (flight.speed / ENTRY_SPEED) ** 3;
  flight.heat += (heat - flight.heat) * (1 - Math.exp(-3 * dt));
  if (flight.heat >= 1) flight.result = 'Mars shield lost';
  else if (flight.altitude < CHUTE.floor) flight.result = 'Missed parachute';
}

function parachute(flight, dt) {
  flight.chuteTime += dt;
  const { altitude, sink } = flight;
  if (altitude > CHUTE.cut) {
    // Reefed canopy opens gradually. Accelerate the ride once inflated.
    const warp = 2 + 13 * clamp(flight.chuteTime / 2, 0, 1);
    const seconds = Math.min(warp * dt, (altitude - CHUTE.cut) / sink);
    flight.altitude = Math.max(CHUTE.cut, altitude - sink * seconds);
    flight.missionTime += seconds;
    flight.sink = CANOPY_SINK + (sink - CANOPY_SINK) * Math.exp(-seconds / 6);
    flight.speed = Math.max(flight.sink, CANOPY_SINK + (flight.speed - CANOPY_SINK) * Math.exp(-seconds / 4));
    return;
  }
  // Release the canopy and brake to the manual sink rate above the lakebed.
  const height = altitude - HANDOVER;
  const remaining = 2 * height / (sink + DESCENT);
  const seconds = Math.min(3 * dt, remaining);
  const deceleration = (sink - DESCENT) / remaining;
  const thrust = deceleration + GRAVITY;
  flight.landerFuel -= thrust * seconds;
  flight.throttle = thrust / BOOST;
  flight.missionTime += seconds;
  flight.altitude -= (sink - deceleration * seconds / 2) * seconds;
  flight.speed = flight.sink = sink - deceleration * seconds;
  if (remaining - seconds < 1e-8) {
    flight.stage = 'marsDescent';
    flight.altitude = HANDOVER;
    flight.sink = flight.speed = DESCENT;
  }
}

/** With the stick released, lateral jets brake automatically to this point. */
export function marsLanding(flight) {
  const { x, y, vx, vy, altitude } = flight;
  const stop = v => v * Math.abs(v) / (2 * STEER);
  return { ...cargoMetrics(flight), clearance: altitude - terrainHeight(x, y), stopX: x + stop(vx), stopY: y + stop(vy) };
}

function descend(flight, { right = 0, up = 0, forward = 0, brake }, dt) {
  if (!(dt > 0) || (!flight.descending && !(right || up || forward || brake))) return;
  flight.descending = true;
  const { x, y, vx, vy, sink, altitude } = flight;
  const stick = brake ? 0 : 4.5 / Math.max(1, Math.hypot(right, up));
  const ax = clamp((stick * right - vx) / dt, -STEER, STEER);
  const ay = clamp((stick * up - vy) / dt, -STEER, STEER);
  const target = brake ? 0 : forward > 0 ? 1.1 : forward < 0 ? 6.5 : DESCENT;
  const lift = GRAVITY + clamp((sink - target) / dt, -GRAVITY, 4);
  const cost = Math.hypot(lift, ax, ay);
  function move(t) {
    flight.vx = vx + ax * t;
    flight.vy = vy + ay * t;
    flight.x = x + (vx + flight.vx) * t / 2;
    flight.y = y + (vy + flight.vy) * t / 2;
    flight.sink = sink + (GRAVITY - lift) * t;
    flight.altitude = altitude - (sink + flight.sink) * t / 2;
    return flight.altitude <= terrainHeight(flight.x, flight.y);
  }
  let t = Math.min(dt, cost ? Math.max(0, descentFuel(flight)) / cost : dt);
  const contact = move(t);
  if (contact) {
    let lo = 0;
    while (t - lo > 1e-10) {
      const mid = (lo + t) / 2;
      if (move(mid)) t = mid;
      else lo = mid;
    }
    move(t);
  }
  flight.missionTime += t;
  flight.landerFuel -= cost * t;
  flight.speed = Math.hypot(flight.sink, flight.vx, flight.vy);
  Object.assign(flight, { ax, ay, throttle: cost / BOOST });
  if (contact) {
    const { offset, sink, drift } = marsLanding(flight);
    flight.altitude = terrainHeight(flight.x, flight.y);
    if (offset > SITE.offset) flight.result = 'Missed lakebed';
    else if (sink > SITE.sink) flight.result = 'Hard Mars landing';
    else if (drift > SITE.drift) flight.result = 'Lander tipped';
    else {
      flight.condition = Math.max(0, flight.condition - Math.round(5 * Math.max(0, sink - 1.2) + 4 * drift));
      flight.marsLanded = true;
    }
  } else if (descentFuel(flight) <= FUEL_EPSILON) flight.result = 'Descent fuel depleted';
  else if (Math.hypot(flight.x, flight.y) > 85) flight.result = 'Left lakebed';
  if (contact || flight.result) flight.throttle = flight.ax = flight.ay = 0;
  if (flight.marsLanded) return 'landed';
}

/** Merge after sample delivery. Preserve the actual landing coordinates and remaining fuel. */
export function marsLaunchFields() {
  return {
    stage: 'marsLift', altitude: 0, speed: 0, sink: 0, vx: 0, vy: 0, boostBurn: 0, climb: 0,
    turnHeight: 0, climbTime: 0, marsOrbitReached: false,
  };
}

function launch(flight, { forward = 0, brake }, dt) {
  if (!flight.sampleDelivered || (!flight.boostBurn && forward <= 0)) return;
  if (brake && flight.altitude >= TURN_HEIGHT) {
    flight.turnHeight = flight.altitude;
    flight.throttle = 1;
    flight.stage = 'marsClimb';
    return;
  }
  if (!dt) return;
  const burn = forward > 0 ? Math.min(BOOST * dt, BOOST_LIMIT - flight.boostBurn) : 0;
  flight.marsLanded = false;
  flight.boostBurn += burn;
  flight.landerFuel -= burn;
  flight.throttle = burn / (BOOST * dt);
  flight.missionTime += dt;
  const dv = burn - GRAVITY * dt;
  flight.altitude += (flight.climb + dv / 2) * dt;
  flight.climb += dv;
  flight.speed = Math.abs(flight.climb);
  if (flight.altitude <= 0) {
    flight.altitude = flight.throttle = 0;
    flight.result = 'Launch failed';
  }
}

const POWER_TIME = 10, COAST_TIME = 5;
export const climbPower = flight => Math.min(1, flight.climbTime / POWER_TIME);

function climb(flight, dt) {
  const before = climbPower(flight), oldTime = flight.climbTime;
  flight.climbTime = Math.min(POWER_TIME + COAST_TIME, oldTime + dt);
  const power = climbPower(flight);
  const coast = Math.max(0, flight.climbTime - POWER_TIME);
  const fraction = Math.PI / (COAST_TIME * transfer.n);
  flight.missionTime += (power - before) * INJECTION / BOOST + (coast - Math.max(0, oldTime - POWER_TIME)) * fraction;
  flight.landerFuel -= (power - before) * INJECTION;
  const point = ellipsePosition(transfer, coast * fraction, 0);
  const radius = Math.hypot(point.x, point.y);
  const rise = power ** 2 * (3 - 2 * power);
  flight.altitude = flight.turnHeight * (1 - rise) + 1000 * (radius - RADIUS) * rise;
  // A late pitch-over can start with a downward vertical velocity.
  flight.speed = Math.hypot(flight.climb * (1 - power), speed(radius) * power);
  flight.throttle = power < 1 ? 1 : 0;
  if (coast === COAST_TIME) flight.stage = 'marsOrbit';
}

/** Held controls in pilot seconds. Discrete chute, pitch-over and insertion taps can have dt = 0. */
export function flyMarsFlight(flight, controls, dt) {
  if (flight.result || flight.marsOrbitReached || (flight.stage === 'marsDescent' && flight.marsLanded)) return;
  flight.elapsed += dt;
  switch (flight.stage) {
    case 'marsEntry': return enter(flight, controls, dt);
    case 'marsChute': return parachute(flight, dt);
    case 'marsDescent': return descend(flight, controls, dt);
    case 'marsLift': return launch(flight, controls, dt);
    case 'marsClimb': return climb(flight, dt);
    case 'marsOrbit':
      if (!controls.brake) return;
      flight.landerFuel -= INSERTION;
      // Remove accumulated roundoff before docking checks the reserve.
      if (Math.abs(flight.landerFuel - MARS_RCS) < FUEL_EPSILON) flight.landerFuel = MARS_RCS;
      flight.speed = CIRCULAR;
      flight.marsOrbitReached = true;
      return 'rendezvous';
  }
}
