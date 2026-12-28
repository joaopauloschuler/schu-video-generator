// Distances in km. The rock approaches along −z and spins in the x/y plane.
// x,y track where its current velocity would carry it through Earth's z = 0 plane.
export const EARTH = 6371;
const CONTACT = EARTH + 4;
export const SPEED = 36;
const START = 500000 / SPEED;
const WARP = 120;
const THRUST = 0.065; // km/s gained per pilot second
export const TANK = 3.8;
export const WINDOW = 24;
export const APPROACH = 6;
export const DEPARTURE = 2.6;
export const SOCKETS = 8;
export const BONUS = { x: 8050, y: 1200, radius: 900 };
export const SPINS = [
  { name: 'Slow', degrees: 20, x: 2870, y: -300 },
  { name: 'Reverse', degrees: -34, x: 2650, y: 1500 },
  { name: 'Rapid', degrees: 56, x: 2150, y: -2020 },
];

export const mountain = flight => flight.goal === 'Earth saved';
export const mounting = flight => flight.stage === 'mount Q' || flight.stage === 'mount E';
export const committed = flight => flight.stage === 'coast' || flight.stage === 'encounter';
export const socketAngle = socket => (3 + socket) * 2 * Math.PI / SOCKETS;
const rate = flight => SPINS[flight.spin].degrees * Math.PI / 180;

export function mountainFlight() {
  return { stage: 'mount Q', goal: 'Earth saved', spin: 0, angle: 0, socket: 0, q: null, e: null,
    fuelQ: TANK, fuelE: TANK, firingQ: false, firingE: false,
    x: SPINS[0].x, y: SPINS[0].y, burns: 0, coast: 0, clearance: null };
}

function mount(flight, { right, up, brake }) {
  const first = flight.q === null;
  if (first && up) {
    flight.spin = (flight.spin + up + SPINS.length) % SPINS.length;
    const { x, y } = SPINS[flight.spin];
    flight.x = x;
    flight.y = y;
  }
  if (right) flight.socket = (flight.socket + right + SOCKETS) % SOCKETS;
  if (!brake || flight.socket === flight.q) return;
  if (first) {
    flight.q = flight.socket;
    flight.socket = (flight.socket + 1) % SOCKETS;
    flight.stage = 'mount E';
  } else {
    flight.e = flight.socket;
    flight.stage = 'deflect';
  }
}

// Each engine fires radially out, so the reaction is inward with no torque.
// Use each tank's own burn midpoint, including a partial tick at exhaustion.
function fire(flight, socket, fuel, dt) {
  const duration = Math.min(fuel, dt);
  const angle = flight.angle + socketAngle(socket) + rate(flight) * duration / 2;
  const impulse = -THRUST * duration;
  const dx = impulse * Math.cos(angle), dy = impulse * Math.sin(angle);
  const lead = START - (flight.burns + duration / 2) * WARP;
  flight.vx += dx;
  flight.vy += dy;
  flight.x += dx * lead;
  flight.y += dy * lead;
  return fuel - duration < 1e-10 ? 0 : fuel - duration;
}

/** Sample the committed line at a time in seconds relative to the z = 0 crossing. */
export function position({ x, y, vx, vy }, time) {
  return { x: x + time * vx, y: y + time * vy, z: -time * SPEED };
}

/** Closest approach or first sphere contact, including grazing trajectories. */
export function encounter(flight) {
  const { x, y, vx, vy } = flight;
  const speed2 = vx * vx + vy * vy + SPEED * SPEED;
  const closest = -(x * vx + y * vy) / speed2;
  const point = position(flight, closest);
  const distance = Math.hypot(point.x, point.y, point.z);
  const hit = distance <= CONTACT;
  const time = hit ? closest - Math.sqrt((CONTACT ** 2 - distance ** 2) / speed2) : closest;
  const error = Math.hypot(point.x - BONUS.x, point.y - BONUS.y);
  return { point, time, hit, miss: distance - CONTACT, error };
}

/** Compress the distant coast, slowing near Earth without changing the path. */
export function flyby(flight, forecast = encounter(flight)) {
  const start = flight.burns * WARP - START;
  const span = (forecast.time - start) / Math.sinh(5);
  const phase = 5 * (flight.coast / APPROACH - 1);
  const time = forecast.time + span * (phase < 0 ? Math.sinh(phase) : forecast.hit ? 0 : phase);
  const point = position(flight, time);
  return { ...point, time, altitude: Math.hypot(point.x, point.y, point.z) - CONTACT };
}

function coast(flight, dt) {
  const inbound = flight.stage === 'coast';
  const end = inbound ? APPROACH : APPROACH + DEPARTURE;
  const duration = Math.min(dt, end - flight.coast);
  flight.coast += duration;
  flight.angle += rate(flight) * duration;
  flight.elapsed += duration;
  if (flight.coast < end) return;
  // Stop exactly at the event so the recorder can jump to it even between frames.
  if (inbound) {
    const forecast = encounter(flight);
    flight.clearance = forecast.hit ? 0 : flyby(flight, forecast).altitude;
    flight.stage = 'encounter';
  } else {
    flight.result = flight.clearance > 0 ? flight.goal : 'Earth impact';
  }
}

export function flyMountain(flight, controls, dt) {
  if (committed(flight)) return coast(flight, dt);
  if (mounting(flight)) {
    mount(flight, controls);
  } else {
    dt = Math.min(dt, WINDOW - flight.burns);
    flight.firingQ = !controls.brake && !!controls.fireQ && flight.fuelQ > 0;
    flight.firingE = !controls.brake && !!controls.fireE && flight.fuelE > 0;
    if (flight.firingQ) flight.fuelQ = fire(flight, flight.q, flight.fuelQ, dt);
    if (flight.firingE) flight.fuelE = fire(flight, flight.e, flight.fuelE, dt);
    flight.burns += dt;
    if (controls.brake || flight.burns >= WINDOW) {
      flight.firingQ = flight.firingE = false;
      flight.stage = 'coast';
    }
  }
  flight.elapsed += dt;
  flight.angle += rate(flight) * dt;
}

export function mountainScore(flight) {
  const safety = Math.min(1, flight.clearance / 1500);
  const error = encounter(flight).error;
  const precision = error > BONUS.radius ? 0 : 1 - error / (BONUS.radius * 3);
  const fuel = (flight.fuelQ + flight.fuelE) / (2 * TANK);
  return Math.round(4000 + 2000 * safety + 2500 * precision + 1500 * fuel);
}
