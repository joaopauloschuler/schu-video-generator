// Port-centred frame in metres. Positive x is right, positive y is up.
// Range measures the gap between the collars. A positive closing speed reduces it.
export const STEP = 1 / 120;
export const LIMITS = { offset: 0.35, drift: 0.15, closing: 0.5 };
const LATERAL_ACCEL = 1.5;
const AXIAL_ACCEL = 2;

export function newFlight() {
  return { x: -3, y: -1.5, range: 20, vx: 0, vy: 0, closing: 0, elapsed: 0, result: null };
}

export function telemetry(flight) {
  const { x, y, vx, vy, closing } = flight;
  return { offset: Math.hypot(x, y), drift: Math.hypot(vx, vy), closing };
}

/** Radial offset at the contact plane if no further thrust is applied. */
export function coastOffset({ x, y, vx, vy, range, closing }) {
  if (closing <= 0) return Infinity;
  const seconds = range / closing;
  return Math.hypot(x + vx * seconds, y + vy * seconds);
}

function thrust(speed, command, acceleration, brake) {
  const change = acceleration * STEP;
  if (!brake) return speed + command * change;
  return Math.sign(speed) * Math.max(0, Math.abs(speed) - change);
}

/** Advance one fixed interval, truncating motion at first contact. */
export function step(flight, { right = 0, up = 0, forward = 0, brake = false } = {}) {
  if (flight.result) return;
  const vx = thrust(flight.vx, right, LATERAL_ACCEL, brake);
  const vy = thrust(flight.vy, up, LATERAL_ACCEL, brake);
  const closing = thrust(flight.closing, forward, AXIAL_ACCEL, brake);
  const distance = (flight.closing + closing) * STEP / 2;
  const contact = distance >= flight.range;
  // Solve range = v*t + a*t²/2 without subtracting nearly equal roots.
  const speed = contact
    ? Math.sqrt(Math.max(0, flight.closing ** 2 + 2 * (closing - flight.closing) * flight.range / STEP))
    : closing;
  const dt = contact ? 2 * flight.range / (flight.closing + speed) : STEP;
  const dx = (vx - flight.vx) * dt / STEP;
  const dy = (vy - flight.vy) * dt / STEP;
  flight.x += (flight.vx + dx / 2) * dt;
  flight.y += (flight.vy + dy / 2) * dt;
  flight.vx += dx;
  flight.vy += dy;
  flight.range = contact ? 0 : flight.range - distance;
  flight.closing = speed;
  flight.elapsed += dt;

  const { offset, drift } = telemetry(flight);
  if (contact) {
    if (offset > LIMITS.offset) flight.result = 'Missed port';
    else if (speed > LIMITS.closing) flight.result = 'Hard contact';
    else if (drift > LIMITS.drift) flight.result = 'Excess drift';
    else flight.result = 'Docked';
  } else if (offset > 15 || flight.range > 60) {
    flight.result = 'Out of range';
  }
}

/** Predict where full counterthrust would stop the craft. */
export function stopPoint({ x, y, vx, vy, range, closing }) {
  return {
    x: x + vx * Math.abs(vx) / (2 * LATERAL_ACCEL),
    y: y + vy * Math.abs(vy) / (2 * LATERAL_ACCEL),
    range: range - closing * Math.abs(closing) / (2 * AXIAL_ACCEL),
  };
}
