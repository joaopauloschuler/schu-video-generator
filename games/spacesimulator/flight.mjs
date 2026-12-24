// Port-centred frame in metres. Positive x is right, positive y is up.
// Range measures the gap between the collars. A positive closing speed reduces it.
export const STEP = 1 / 120;
export const LIMITS = { offset: 0.35, drift: 0.15, closing: 0.5 };
export const PRACTICE_LIMITS = { offset: 15, range: 60 };
const LATERAL_ACCEL = 1.5;
const AXIAL_ACCEL = 2;
const STOP_EPSILON = 1e-11;

/** Allow for accumulated floating-point error at inclusive limits. */
export function overLimit(value, limit) {
  return value > limit + 1e-10;
}

export function newFlight() {
  return { x: -3, y: -1.5, range: 20, vx: 0, vy: 0, closing: 0, elapsed: 0, result: null };
}

export function telemetry(flight) {
  const { x, y, vx, vy, closing } = flight;
  return { offset: Math.hypot(x, y), drift: Math.hypot(vx, vy), closing };
}

/** Time and radial offset at the contact plane without further thrust. */
export function coastProjection({ x, y, vx, vy, range, closing }) {
  if (closing <= 0) return { seconds: Infinity, offset: Infinity };
  const seconds = range / closing;
  return { seconds, offset: Math.hypot(x + vx * seconds, y + vy * seconds) };
}

export function coastOffset(flight) {
  return coastProjection(flight).offset;
}

function stopDistance(speed, thrust) {
  return speed * Math.abs(speed) / (2 * thrust);
}

function motion(initial, command, thrust, brake, dt) {
  const acceleration = (brake ? -Math.sign(initial) : command) * thrust;
  // Brakes hold each axis still for the rest of the interval once it stops.
  if (brake && Math.abs(initial) <= thrust * dt) {
    return { speed: 0, distance: stopDistance(initial, thrust), acceleration };
  }
  const speed = initial + acceleration * dt;
  return { speed, distance: (initial + speed) * dt / 2, acceleration };
}

// Balanced thrust can leave a rounding residual. Preserve genuine slow coasts.
function freeFlightSpeed({ speed, acceleration }) {
  return acceleration !== 0 && Math.abs(speed) <= STOP_EPSILON ? 0 : speed;
}

function firstContact(range, initial, { speed, distance, acceleration }, duration) {
  if (range <= 0) return { dt: 0, speed: initial };
  // Reverse thrust can carry the craft through the plane and back in one tick.
  let reach = distance;
  if (initial > 0 && acceleration < 0 && speed <= STOP_EPSILON) {
    reach = stopDistance(initial, -acceleration);
    // At a tangent, roundoff can look like either a gap or a nonzero impact.
    if (Math.abs(range - reach) <= STOP_EPSILON) {
      return { dt: Math.min(duration, -initial / acceleration), speed: 0 };
    }
  }
  if (range > reach) return null;

  // Choose the inbound root of range = v*t + a*t²/2 without cancellation.
  const impact = Math.sqrt(Math.max(0, initial ** 2 + 2 * acceleration * range));
  const dt = initial < 0 ? (impact - initial) / acceleration : 2 * range / (initial + impact);
  return { dt: Math.min(duration, dt), speed: impact };
}

function advance(flight, { right = 0, up = 0, forward = 0, brake = false }, duration) {
  const axial = motion(flight.closing, forward, AXIAL_ACCEL, brake, duration);
  const contact = firstContact(flight.range, flight.closing, axial, duration);
  const dt = contact?.dt ?? duration;
  const horizontal = motion(flight.vx, right, LATERAL_ACCEL, brake, dt);
  const vertical = motion(flight.vy, up, LATERAL_ACCEL, brake, dt);
  flight.x += horizontal.distance;
  flight.y += vertical.distance;
  flight.vx = contact ? horizontal.speed : freeFlightSpeed(horizontal);
  flight.vy = contact ? vertical.speed : freeFlightSpeed(vertical);
  flight.range = contact ? 0 : flight.range - axial.distance;
  flight.closing = contact?.speed ?? freeFlightSpeed(axial);
  flight.elapsed += dt;

  const { offset, drift } = telemetry(flight);
  if (contact) {
    if (overLimit(offset, LIMITS.offset)) flight.result = 'Missed port';
    else if (overLimit(flight.closing, LIMITS.closing)) flight.result = 'Hard contact';
    else if (overLimit(drift, LIMITS.drift)) flight.result = 'Excess drift';
    else flight.result = 'Docked';
  } else if (overLimit(offset, PRACTICE_LIMITS.offset) || overLimit(flight.range, PRACTICE_LIMITS.range)) {
    flight.result = 'Out of range';
  }
}

/** Advance one tick or a fraction of it (seconds), stopping at first contact. */
export function step(flight, controls = {}, duration = STEP) {
  if (!flight.result) advance(flight, controls, duration);
}

/** Forecast the first contact or practice exit under continuous braking. */
export function brakeForecast(flight) {
  if (flight.result) return null;
  const projected = { ...flight, elapsed: 0 };
  // A curved braking path can leave the practice circle and re-enter before contact.
  // Use the same ticks as flight so contact still wins on a simultaneous exit.
  while (projected.vx || projected.vy || projected.closing) {
    step(projected, { brake: true });
    if (projected.result) {
      return { seconds: projected.elapsed, result: projected.result, ...telemetry(projected) };
    }
  }
  return null;
}

/** Return only a reachable contact, never a practice exit. */
export function brakeProjection(flight) {
  if (flight.closing <= 0) return null;
  const forecast = brakeForecast(flight);
  return forecast?.result === 'Out of range' ? null : forecast;
}

/** Predict where full counterthrust would stop the craft. */
export function stopPoint({ x, y, vx, vy, range, closing }) {
  return {
    x: x + stopDistance(vx, LATERAL_ACCEL),
    y: y + stopDistance(vy, LATERAL_ACCEL),
    range: range - stopDistance(closing, AXIAL_ACCEL),
  };
}
