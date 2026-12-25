import { clamp } from './departure.mjs';
import { FUEL, GRAVITY, cargoMetrics, flyLunar, lunarFlight, terrainHeight } from './lunar.mjs';
import { MIN_INBOUND } from './odyssey-transfer.mjs';

// The descent burn delivers the same 35 m/s of manual control at either site.
// A dogleg to the rim costs propellant but cuts the surface traverse.
export const LUNAR_SITES = [
  { name: 'Echo Plain', burn: 1730, x: -44, y: 44, approach: {} },
  { name: 'Dawn Rim', burn: 1826, x: 7, y: 37, approach: { x: 17.46, y: 22.8, vx: 0, vy: -1.9 } },
];
export const LUNAR_STAGES = ['moonSite', 'lunar', 'moonLanded', 'roverOut', 'roverBack', 'moonLift', 'moonClimb', 'moonOrbit'];
export const lunarVisit = flight => flight.lunarSite !== undefined && LUNAR_STAGES.includes(flight.stage);
export const lunarGlobe = ({ stage }) => stage === 'moonSite' || stage === 'moonClimb' || stage === 'moonOrbit';
export const roving = ({ stage }) => stage === 'roverOut' || stage === 'roverBack';

const BOOST = 9; // m/s²
const BOOST_LIMIT = 55; // m/s
export const TURN_HEIGHT = 45;
const INJECTION = 1730;
const RADIUS = 1737;
const LOW = RADIUS + 15, HIGH = RADIUS + 100, AXIS = (LOW + HIGH) / 2;
const MU = 4903;
const speed = r => 1000 * Math.sqrt(MU * (2 / r - 1 / AXIS));
const CIRCULAR = 1000 * Math.sqrt(MU / HIGH);
export const CIRCULARIZE = Math.ceil(CIRCULAR - speed(HIGH));
export const MIN_LUNAR = LUNAR_SITES[0].burn + FUEL + BOOST_LIMIT + INJECTION + CIRCULARIZE + MIN_INBOUND;
export const SURVEY_RADIUS = 5.5;
const BOARD_RADIUS = 8.5;
const BRAKE = 5;
export const DEPLOY_TIME = 1.8;

/** Add these fields at lunar capture. All positions are relative to the pad. */
export function lunarOrbitFields() {
  return {
    stage: 'moonSite', lunarSite: 0, descending: false, stationInstalled: false,
    stationX: 0, stationY: 0, installedAt: 0, deployedAt: 0,
    roverX: 0, roverY: 0, roverYaw: 0, roverSpeed: 0, wheelTravel: 0,
    grade: 0, lastBump: -10, boostBurn: 0, climb: 0, turnHeight: 0,
    climbTime: 0, lunarOrbitReached: false,
  };
}

export function lunarPlan(flight) {
  const site = LUNAR_SITES[flight.lunarSite];
  const required = MIN_LUNAR + site.burn - LUNAR_SITES[0].burn;
  const margin = flight.propellant - required;
  return { site, required, margin, ready: Boolean(flight.kit) && margin >= 0 };
}

function selectSite(flight, { right, brake }) {
  if (right) flight.lunarSite = right > 0 ? 1 : 0;
  if (!brake) return;
  const { site, ready } = lunarPlan(flight);
  if (!ready) return;
  flight.propellant -= site.burn;
  flight.missionTime += 720;
  Object.assign(flight, lunarFlight(), site.approach, { goal: flight.goal ?? 'Landed' });
}

function land(flight, controls, dt) {
  // Pause at manual takeover until the first input, including after a checkpoint.
  const { right, up, forward, brake } = controls;
  if (!flight.descending && !(right || up || forward || brake)) {
    flight.elapsed += dt;
    return;
  }
  flight.descending = true;
  const { fuel, elapsed } = flight;
  flyLunar(flight, controls, dt);
  flight.missionTime += flight.elapsed - elapsed;
  flight.propellant -= fuel - flight.fuel;
  if (flight.result !== flight.goal) return;
  const { sink, drift } = cargoMetrics(flight);
  const wear = 4 * Math.max(0, sink - 1) + 6 * Math.max(0, drift - 0.3);
  flight.condition = Math.max(0, flight.condition - Math.round(wear));
  flight.result = null;
  flight.stage = 'moonLanded';
}

function deploy(flight) {
  flight.stage = 'roverOut';
  flight.deployedAt = flight.elapsed;
  flight.roverX = flight.x;
  flight.roverY = flight.y + 5.6;
}

/** Signed turn in radians, positive to the right of the rover's current nose. */
export function roverTarget(flight) {
  const { roverX, roverY, roverYaw, roverSpeed, stationInstalled } = flight;
  const { x, y } = stationInstalled ? flight : LUNAR_SITES[flight.lunarSite];
  const radius = stationInstalled ? BOARD_RADIUS : SURVEY_RADIUS;
  const dx = x - roverX, dy = y - roverY;
  const distance = Math.hypot(dx, dy);
  const yaw = Math.atan2(dx, dy) - roverYaw;
  const turn = Math.atan2(Math.sin(yaw), Math.cos(yaw));
  return { x, y, radius, turn, distance, inside: distance <= radius,
    stopping: distance <= radius - 2 + roverSpeed ** 2 / (2 * BRAKE) };
}

function drive(flight, { right = 0, up = 0, brake }, dt) {
  if (flight.elapsed - flight.deployedAt < DEPLOY_TIME) return;
  const { roverSpeed, roverX, roverY } = flight;
  flight.roverYaw += right * (1.3 - 0.08 * Math.abs(roverSpeed)) * dt;
  const dx = Math.sin(flight.roverYaw), dy = Math.cos(flight.roverYaw);
  const grade = (terrainHeight(roverX + dx, roverY + dy) - terrainHeight(roverX - dx, roverY - dy)) / 2;
  flight.grade = grade;
  const limit = brake ? 0 : up > 0 ? 7 : up < 0 ? -4 : 0;
  const slope = Math.hypot(1, grade);
  const rate = brake ? BRAKE : up ? 2.7 - Math.sign(up) * grade * GRAVITY / slope : 1.6;
  flight.roverSpeed += clamp(limit - roverSpeed, -rate * dt, rate * dt);
  const travel = (roverSpeed + flight.roverSpeed) * dt / 2;
  const horizontal = travel / slope;
  const x = roverX + dx * horizontal, y = roverY + dy * horizontal;
  // Keep the rover clear of the legs and inside the modeled terrain.
  if (Math.hypot(x - flight.x, y - flight.y) < 5 || Math.hypot(x, y) > 85) {
    flight.roverSpeed = 0;
  } else {
    flight.roverX = x;
    flight.roverY = y;
    flight.wheelTravel += travel;
  }
  if (Math.abs(grade) > 0.55 && flight.roverSpeed > 5 && flight.elapsed - flight.lastBump > 2) {
    flight.condition = Math.max(0, flight.condition - 2);
    flight.lastBump = flight.elapsed;
  }
  if (!brake || flight.roverSpeed !== 0) return;
  const target = roverTarget(flight);
  if (!target.inside) return;
  if (flight.stationInstalled) {
    flight.stage = 'moonLift';
    flight.sink = 0;
    return;
  }
  // Place the instrument two metres from the stopped chassis, towards the beacon.
  const bearing = flight.roverYaw + target.turn;
  flight.stationX = x + 2 * Math.sin(bearing);
  flight.stationY = y + 2 * Math.cos(bearing);
  flight.installedAt = flight.elapsed;
  flight.stationInstalled = true;
  flight.kit = false;
  flight.stage = 'roverBack';
}

function launch(flight, { forward = 0, brake }, dt) {
  if (forward <= 0 && !flight.boostBurn) return;
  const burn = forward > 0 ? Math.min(BOOST * dt, BOOST_LIMIT - flight.boostBurn) : 0;
  flight.boostBurn += burn;
  flight.propellant -= burn;
  flight.throttle = burn / (BOOST * dt);
  const dv = burn - GRAVITY * dt;
  flight.altitude += (flight.climb + dv / 2) * dt;
  flight.climb += dv;
  if (brake && flight.altitude >= TURN_HEIGHT) {
    flight.turnHeight = flight.altitude;
    flight.speed = flight.climb;
    flight.throttle = 1;
    flight.stage = 'moonClimb';
  } else if (flight.altitude <= 0) {
    flight.altitude = flight.throttle = 0;
    flight.result = 'Liftoff failed';
  }
}

// Guided pitch-over and injection to a 15 × 100 km ellipse. Warp increases
// during the unpowered half orbit. The pilot makes the circularization burn.
const POWER_TIME = 6, COAST_TIME = 4;
export function climbProfile(time) {
  const power = Math.min(1, time / POWER_TIME);
  const anomaly = Math.PI * Math.max(0, (time - POWER_TIME) / COAST_TIME);
  const eccentricity = 1 - LOW / AXIS;
  const coast = (anomaly - eccentricity * Math.sin(anomaly)) * Math.sqrt(AXIS ** 3 / MU);
  return { power, seconds: power * INJECTION / BOOST + coast, radius: AXIS * (1 - eccentricity * Math.cos(anomaly)) };
}

function climb(flight, dt) {
  const previous = climbProfile(flight.climbTime);
  flight.climbTime = Math.min(POWER_TIME + COAST_TIME, flight.climbTime + dt);
  const { seconds, power, radius } = climbProfile(flight.climbTime);
  flight.propellant -= (power - previous.power) * INJECTION;
  flight.missionTime += seconds - previous.seconds;
  flight.altitude = flight.turnHeight + (1000 * (radius - RADIUS) - flight.turnHeight) * power;
  flight.speed = flight.climb * (1 - power) + speed(radius) * power;
  flight.throttle = power < 1 ? 1 : 0;
  if (flight.climbTime === POWER_TIME + COAST_TIME) flight.stage = 'moonOrbit';
}

/** Return 'ascent' on insertion. The caller opens the Earth transfer node. */
export function flyLunarVisit(flight, controls, dt) {
  if (flight.result || flight.lunarOrbitReached) return;
  if (flight.stage === 'lunar') return land(flight, controls, dt);
  flight.elapsed += dt;
  if (flight.stage === 'moonSite') return selectSite(flight, controls);
  if (flight.stage === 'moonClimb') return climb(flight, dt);
  if (flight.stage === 'moonOrbit') {
    if (!controls.brake) return;
    flight.propellant -= CIRCULARIZE;
    // Keep an exact-budget return available after fractional engine ticks.
    if (Math.abs(flight.propellant - MIN_INBOUND) < 1e-7) flight.propellant = MIN_INBOUND;
    flight.speed = CIRCULAR;
    flight.lunarOrbitReached = true;
    return 'ascent';
  }
  flight.missionTime += dt;
  if (flight.stage === 'moonLanded' && controls.brake) deploy(flight);
  else if (roving(flight)) drive(flight, controls, dt);
  else if (flight.stage === 'moonLift') launch(flight, controls, dt);
}
