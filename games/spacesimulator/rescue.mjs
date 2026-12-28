// Planar, two-body Hohmann transfers. Positions are km, times are seconds,
// and the pilot's propellant budget is expressed as available delta-v in m/s.
const MU = 398600;
export const HIGH = 13000;
const rate = radius => Math.sqrt(MU / radius ** 3);
const TARGET_RATE = rate(HIGH);
const STANDOFF = 124;
const WINDOW = 360;
const TRANSFER_WARP = 600;
const PHASE_WARP = 300;
const WINDOW_WARP = 90;
const OXYGEN = 12346;
const FUEL = 3668;

export const RESCUE_ROUTE = ['drop', 'phase', 'raise', 'match', 'docking'];
export const exhausted = result => result === 'Oxygen depleted' || result === 'Fuel depleted';
export const rescuing = flight => flight.goal === 'Rescued';
export const onMap = flight => rescuing(flight) && flight.stage !== 'docking';

function profile(low) {
  const a = (HIGH + low) / 2;
  const e = (HIGH - low) / (2 * a);
  const transfer = Math.PI / rate(a);
  const impulse = radius =>
    Math.abs(Math.sqrt(MU / radius) - Math.sqrt(MU * (2 / radius - 1 / a))) * 1000;
  // Each half ellipse sweeps pi while the casualty continues on its circle.
  // Leave the rescue ship one approach length behind in the co-rotating frame.
  const gain = Math.PI - TARGET_RATE * transfer;
  const phase = (Math.PI - 2 * gain - STANDOFF / (1000 * HIGH)) / (rate(low) - TARGET_RATE);
  const launch = transfer + phase;
  const arrival = launch + transfer;
  const outer = impulse(HIGH), inner = impulse(low);
  return { low, a, e, transfer, launch, arrival, outer, inner, periapsis: Math.PI + phase * rate(low),
    fuelAtDock: FUEL - 2 * (outer + inner), oxygenAtDock: OXYGEN - arrival };
}

const FAST = profile(7300);
const ECONOMY = profile(7340);
const planFor = flight => flight.economy ? ECONOMY : FAST;

export function rescueFlight() {
  return { goal: 'Rescued', stage: 'drop', economy: false, armed: false,
    oxygen: OXYGEN, fuel: FUEL, range: STANDOFF };
}

function circle(radius, angle) {
  const x = radius * Math.cos(angle), y = radius * Math.sin(angle);
  const n = rate(radius);
  return { x, y, vx: -y * n, vy: x * n };
}

// Solve Kepler's equation for the actual position and velocity at time t.
// The inbound arc starts at apoapsis, the outbound arc starts at periapsis.
function transferState({ a, e, periapsis }, t, outbound) {
  const mean = t * rate(a) + (outbound ? 0 : Math.PI);
  let u = mean;
  for (let i = 0; i < 5; i++) u -= (u - e * Math.sin(u) - mean) / (1 - e * Math.cos(u));
  const du = rate(a) / (1 - e * Math.cos(u));
  const b = a * Math.sqrt(1 - e ** 2);
  const x = a * (Math.cos(u) - e), y = b * Math.sin(u);
  const vx = -a * Math.sin(u) * du, vy = b * Math.cos(u) * du;
  const angle = outbound ? periapsis : Math.PI;
  const c = Math.cos(angle), s = Math.sin(angle);
  return { x: c * x - s * y, y: s * x + c * y, vx: c * vx - s * vy, vy: s * vx + c * vy };
}

function shipAt(plan, time) {
  if (time < plan.transfer) return transferState(plan, time, false);
  if (time < plan.launch) return circle(plan.low, Math.PI + (time - plan.transfer) * rate(plan.low));
  return transferState(plan, time - plan.launch, true);
}

function timeline(plan) {
  const phase = plan.transfer / TRANSFER_WARP;
  const window = phase + (plan.launch - plan.transfer - WINDOW) / PHASE_WARP;
  const raise = window + WINDOW / WINDOW_WARP;
  const match = raise + (plan.transfer - WINDOW) / TRANSFER_WARP;
  return { phase, window, raise, match, dock: match + WINDOW / WINDOW_WARP };
}

// Keep the ordinary flight clock in pilot seconds. Only the orbital coast and
// oxygen use accelerated time. Anchored boundaries keep burns independent of fps.
function coast(plan, times, elapsed) {
  if (elapsed < times.phase) return { time: elapsed * TRANSFER_WARP, warp: TRANSFER_WARP };
  if (elapsed < times.window) return { time: plan.transfer + (elapsed - times.phase) * PHASE_WARP, warp: PHASE_WARP };
  if (elapsed < times.raise) return { time: plan.launch - (times.raise - elapsed) * WINDOW_WARP, warp: WINDOW_WARP };
  if (elapsed < times.match) return { time: plan.launch + (elapsed - times.raise) * TRANSFER_WARP, warp: TRANSFER_WARP };
  return { time: plan.arrival - (times.dock - elapsed) * WINDOW_WARP, warp: WINDOW_WARP };
}

export function orbitState(flight) {
  const plan = planFor(flight);
  const times = timeline(plan);
  const { time, warp } = coast(plan, times, Math.min(times.dock, flight.elapsed));
  const target = circle(HIGH, Math.PI + TARGET_RATE * time);
  const ship = flight.elapsed ? shipAt(plan, time) : circle(HIGH, 0);
  const distance = Math.hypot(ship.x - target.x, ship.y - target.y);
  const relative = Math.hypot(ship.vx - target.vx, ship.vy - target.vy);
  const intercept = shipAt(plan, plan.arrival);
  const windowOpen = flight.elapsed >= times.window && flight.elapsed < times.raise;
  // At the wrong launch time, the craft would reach the high circle with
  // this much separation from Lark. Surface the miss before the pilot burns.
  const error = (plan.launch - time) * (rate(plan.low) - TARGET_RATE) + STANDOFF / (1000 * HIGH);
  const miss = 2 * HIGH * Math.abs(Math.sin(error / 2));
  return { ship, target, distance, relative, plan, times, time, warp, intercept, windowOpen, miss,
    targetTravel: TARGET_RATE * (plan.arrival - time), windowStart: plan.launch - WINDOW,
    path: t => shipAt(plan, t) };
}

export function flyRescue(flight, { forward, brake }, dt) {
  if (!flight.elapsed) {
    if (!forward) return;
    flight.economy = forward > 0;
    flight.fuel -= planFor(flight).outer;
  }
  const plan = planFor(flight);
  const times = timeline(plan);
  if (flight.stage === 'phase' && forward > 0) {
    if (flight.elapsed < times.window) {
      flight.result = 'Early transfer';
      return;
    }
    flight.armed = true;
  }
  if (flight.stage === 'match' && brake) flight.armed = true;
  flight.elapsed = Math.min(times.dock, flight.elapsed + dt);
  flight.oxygen = OXYGEN - coast(plan, times, flight.elapsed).time;
  if (flight.stage === 'drop' && flight.elapsed >= times.phase) {
    flight.fuel -= plan.inner;
    flight.stage = 'phase';
  } else if (flight.stage === 'phase' && flight.elapsed >= times.raise) {
    if (!flight.armed) {
      flight.result = 'Missed transfer';
      return;
    }
    flight.fuel -= plan.inner;
    flight.armed = false;
    flight.stage = 'raise';
  } else if (flight.stage === 'raise' && flight.elapsed >= times.match) {
    flight.stage = 'match';
  } else if (flight.stage === 'match' && flight.elapsed >= times.dock) {
    if (!flight.armed) {
      flight.result = 'Flyby';
      return;
    }
    flight.fuel -= plan.outer;
    flight.stage = 'docking';
    flight.armed = false;
  }
}

export function flyRescueApproach(flight, controls, dt, advance) {
  const start = { ...flight };
  const spent = () => Math.abs(flight.vx - start.vx) + Math.abs(flight.vy - start.vy)
    + Math.abs(flight.closing - start.closing);
  advance(flight, controls, Math.min(dt, flight.oxygen));
  const used = spent();
  if (used >= start.fuel) {
    // Braking can stop each axis at a different instant. Replay just the
    // final tick to find the first time the thrusters run out of fuel.
    let lo = 0, hi = flight.elapsed - start.elapsed;
    while (hi - lo > 1e-10) {
      const mid = (lo + hi) / 2;
      advance(Object.assign(flight, start), controls, mid);
      if (spent() < start.fuel) lo = mid;
      else hi = mid;
    }
    advance(Object.assign(flight, start), controls, hi);
  }
  flight.oxygen = Math.max(0, start.oxygen - (flight.elapsed - start.elapsed));
  flight.fuel = Math.max(0, start.fuel - used);
  if (!flight.fuel) flight.result = 'Fuel depleted';
  else if (flight.oxygen < 1e-9) {
    flight.oxygen = 0;
    flight.result = 'Oxygen depleted';
  } else if (flight.result === 'Docked') flight.result = flight.goal;
}
