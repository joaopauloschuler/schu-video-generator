// Local coordinates are east (x), north (y), and height above the pad in metres.
export const PAD = { offset: 6, sink: 2.5, drift: 0.9 };
export const FUEL = 35; // Available delta-v in m/s.
export const GRAVITY = 1.62;
export const LIFT = GRAVITY + 3;
export const STEER = 2;
export const lunar = flight => flight.stage === 'lunar';

export function lunarFlight() {
  return { stage: 'lunar', goal: 'Cargo delivered', x: -19.2, y: -14.04, vx: 1.6, vy: 0,
    altitude: 39.25, sink: 3.25, fuel: FUEL, throttle: 0, ax: 0, ay: 0 };
}

// Distribute bowls along a golden spiral, with larger basins towards the horizon.
const craters = Array.from({ length: 68 }, (_, i) => {
  const angle = 3.17 + i * 2.39996;
  const distance = 17 + 3.1 * i;
  const radius = (4 + (i * 13 % 9)) * (1 + i / 32);
  return { x: distance * Math.cos(angle), y: distance * Math.sin(angle), radius };
});

/** The deck, crater rims and basin floors sampled by the mesh, radar and physics. */
export function terrainHeight(x, y) {
  const r = Math.hypot(x, y);
  if (r <= 11) return 0;
  let height = 0.8 * Math.cos(x * 0.18) * Math.sin(y * 0.21)
    + 0.25 * Math.sin(x * 0.64 + y * 0.39) + 0.1 * Math.cos(x * 1.4 - y);
  for (const crater of craters) {
    const d2 = (x - crater.x) ** 2 + (y - crater.y) ** 2;
    if (d2 >= 2.25 * crater.radius ** 2) continue;
    const d = Math.sqrt(d2) / crater.radius;
    const rim = Math.max(0, 1 - Math.abs(1 - d) * 2);
    height += crater.radius * (0.13 * rim ** 2 - 0.29 * Math.max(0, 1 - d ** 2));
  }
  return (height - 0.35) * Math.min(1, (r - 11) / 4);
}

export function cargoMetrics({ x, y, vx, vy, sink }) {
  return { offset: Math.hypot(x, y), drift: Math.hypot(vx, vy), sink: Math.abs(sink) };
}

export function cargoScore(flight) {
  const data = cargoMetrics(flight);
  const quality = key => Math.max(0, 1 - data[key] / PAD[key]);
  return Math.round(1000 + 3300 * quality('offset') + 1800 * quality('sink') +
    1400 * quality('drift') + 2500 * flight.fuel / FUEL);
}

// Sample a constant-acceleration segment. Braking and fuel cutoff split the tick.
function motion(flight, ax, ay, lift) {
  const down = GRAVITY - lift;
  return t => {
    const x = flight.x + (flight.vx + ax * t / 2) * t;
    const y = flight.y + (flight.vy + ay * t / 2) * t;
    const altitude = flight.altitude - (flight.sink + down * t / 2) * t;
    return { x, y, altitude, vx: flight.vx + ax * t, vy: flight.vy + ay * t,
      sink: flight.sink + down * t, clearance: altitude - terrainHeight(x, y) };
  };
}

function firstContact(at, lo, hi) {
  // Keep the resulting speed error below the tolerance for inclusive limits.
  while (hi - lo > 1e-12) {
    const mid = (lo + hi) / 2;
    if (at(mid).clearance > 0) lo = mid;
    else hi = mid;
  }
  return hi;
}

/** Forecast first contact if all thrust stops, including interception by a ridge. */
export function lunarProjection(flight) {
  const at = motion(flight, 0, 0, 0);
  const stride = 0.5 / Math.max(2, Math.hypot(flight.vx, flight.vy));
  let t = 0;
  while (at(t).clearance > 0) t += stride;
  const seconds = firstContact(at, Math.max(0, t - stride), t);
  return { ...at(seconds), seconds };
}

function touchdown(flight) {
  const { offset, sink, drift } = cargoMetrics(flight);
  if (offset > PAD.offset + 1e-10) return 'Off pad';
  if (sink > PAD.sink + 1e-10) return 'Hard landing';
  if (drift > PAD.drift + 1e-10) return 'Cargo toppled';
  return flight.goal;
}

export function flyLunar(flight, { right = 0, up = 0, forward = 0, brake }, duration) {
  while (duration > 0 && !flight.result) {
    const { vx, vy, fuel } = flight;
    const lift = !fuel ? 0 : forward > 0 ? LIFT : forward < 0 ? GRAVITY : 0;
    const dx = brake ? -vx : right, dy = brake ? -vy : up;
    const magnitude = Math.hypot(dx, dy);
    const steering = fuel && magnitude > 1e-10 ? STEER : 0;
    const ax = steering ? dx * steering / magnitude : 0;
    const ay = steering ? dy * steering / magnitude : 0;
    const cost = lift + steering;
    const stop = brake && steering ? magnitude / steering : Infinity;
    const cutoff = cost ? fuel / cost : Infinity;
    // A flare can carry the feet through the deck and back up in one tick.
    const level = lift > GRAVITY && flight.sink > 0 ? flight.sink / (lift - GRAVITY) : Infinity;
    const dt = Math.min(duration, stop, cutoff, level);
    const at = motion(flight, ax, ay, lift);
    const contact = at(dt).clearance <= 0;
    const t = contact ? firstContact(at, 0, dt) : dt;
    const { clearance, ...position } = at(t);
    Object.assign(flight, position, { ax, ay, throttle: lift / LIFT });
    if (t === stop) flight.vx = flight.vy = 0;
    if (t === level) flight.sink = 0;
    flight.fuel = t === cutoff ? 0 : Math.max(0, fuel - cost * t);
    flight.elapsed += t;
    duration -= t;
    if (contact) {
      flight.altitude -= clearance;
      flight.result = touchdown(flight);
    } else if (Math.hypot(flight.x, flight.y) > 85 || flight.altitude > 115) {
      flight.result = 'Left landing site';
    }
    if (!flight.fuel || flight.result) flight.throttle = flight.ax = flight.ay = 0;
  }
}
