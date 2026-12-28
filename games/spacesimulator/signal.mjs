// Screen-plane flight across the lens, then an assisted spiral. The ship clock
// counts proper seconds. The distant carrier counts Schwarzschild coordinate time.
export const DEPARTURE = 52;
export const MAX_DIVE = 9;
export const LINK_RADIUS = 4;
export const MIN_DATA = 0.5;
export const APERTURE = 0.19;
export const RELAYS = [{ x: -0.74, y: 0.35 }, { x: 0.74, y: -0.35 }];
export const signal = flight => flight.goal === 'Signal saved';
export const signalLeg = flight => flight.data >= MIN_DATA ? 'escape' : flight.stage;

export function signalFlight() {
  return { stage: 'relay', goal: 'Signal saved', x: 0, y: 0, fleet: 0,
    first: null, second: null, lock: 0, direct: 0, dive: 0, data: 0, detail: 0, receiving: false };
}

// The pilot closes more slowly toward the photon sphere (1.5 horizon radii).
// Model each instant as a powered circular orbit. Integrating dt/dτ rather
// than extrapolating its current value also predicts the entire return burn.
const PHOTON = 1.5, CURVATURE = 0.065;
const K = Math.sqrt(PHOTON / CURVATURE);
export const LINK_DIVE = 10 - Math.sqrt((LINK_RADIUS - PHOTON) / CURVATURE);
export const radius = dive => PHOTON + CURVATURE * (10 - dive) ** 2;
export const dilation = dive => Math.sqrt(1 + (K / (10 - dive)) ** 2);
const primitive = s => Math.hypot(s, K) - K * Math.asinh(K / s);
export const returnCost = dive => primitive(10) - primitive(10 - dive);
export const reserve = flight => DEPARTURE - flight.fleet - returnCost(flight.dive);
export const offset = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);

export function relayTargets(flight) {
  return flight.first ? RELAYS.filter(p => p.x * flight.first.x < 0) : RELAYS;
}

// The second relay freezes the differential delays of one pulse. Reversing
// the baseline or arriving later in the observatory's orbit can reverse the lead.
export function images(flight) {
  const phase = flight.second.phase;
  const lag = 34 + Math.round(6 * Math.sin(phase));
  const split = 6 + Math.round(Math.abs(Math.cos(phase)) * 8);
  return [-1, 1].map(side => ({
    x: side * (0.72 + 0.06 * Math.sin(flight.fleet * 0.5)),
    y: side * (0.35 + 0.1 * Math.cos(flight.fleet * 0.65)),
    delay: lag - side * flight.direct * split,
    side,
  }));
}

function align(flight, { right = 0, up = 0, brake }, dt) {
  const move = (v, limit) => Math.min(limit, Math.max(-limit, v));
  flight.x = move(flight.x + right * 0.5 * dt, 1);
  flight.y = move(flight.y + up * 0.5 * dt, 0.65);
  if (flight.stage === 'trace') {
    const target = images(flight).find(p => offset(p, flight) <= APERTURE);
    flight.lock = brake && target ? Math.min(1, flight.lock + dt / 0.75) : 0;
    if (flight.lock >= 1 - 1e-10) {
      if (target.side !== flight.direct) flight.result = 'Delayed echo';
      else flight.stage = 'skim';
    }
    return;
  }
  if (!brake || !relayTargets(flight).some(p => offset(p, flight) <= APERTURE)) return;
  const point = { x: flight.x, y: flight.y };
  if (!flight.first) {
    flight.first = point;
    flight.stage = 'pair';
  } else {
    const phase = flight.fleet * 0.32 + Math.atan2(point.y - flight.first.y, point.x - flight.first.x);
    flight.second = { ...point, phase };
    flight.direct = Math.sign(Math.sin(phase)) || 1;
    flight.stage = 'trace';
  }
}

export function linkRate(flight, depth = LINK_RADIUS - radius(flight.dive)) {
  if (depth < 0) return 0;
  const baseline = offset(flight.first, flight.second);
  return Math.min(1, baseline / 1.6) * (0.08 + 0.065 * depth);
}

function scan(flight, start, dt, held) {
  flight.receiving = false;
  if (!held || flight.data === 1) return;
  // Only collect along the part of this burn inside the link radius. A
  // stationary receiver inside the link gets the entire tick.
  const end = flight.dive;
  if (Math.max(start, end) < LINK_DIVE) return;
  const a = Math.max(start, LINK_DIVE), b = Math.max(end, LINK_DIVE);
  const seconds = start === end ? dt : dt * ((b - a) / (end - start));
  const depth = Math.max(0, LINK_RADIUS - radius((a + b) / 2));
  const amount = Math.min(1 - flight.data, seconds * linkRate(flight, depth));
  flight.data += amount;
  flight.detail += amount * depth / (LINK_RADIUS - radius(MAX_DIVE));
  if (Math.abs(flight.data - MIN_DATA) < 1e-12) flight.data = MIN_DATA;
  if (flight.data > 1 - 1e-12) flight.data = 1;
  flight.receiving = end >= LINK_DIVE && flight.data < 1;
}

export function flySignal(flight, controls, dt) {
  const { dive, fleet } = flight;
  const thrust = flight.stage === 'skim' ? controls.forward || 0 : 0;
  const velocity = dive <= 0 && thrust < 0 ? 0 : thrust;
  if (velocity) dt = Math.min(dt, velocity > 0 ? MAX_DIVE - dive : dive);
  const cost = t => velocity ? Math.abs(returnCost(dive + velocity * t) - returnCost(dive)) : dilation(dive) * t;
  // End at the last viable burn, so retry gives the pilot a chance to escape.
  const missed = t => fleet + cost(t) + returnCost(dive + velocity * t) > DEPARTURE + 1e-10;
  const late = missed(dt);
  if (late) {
    let lo = 0, hi = dt;
    while (hi - lo > 1e-12) {
      const t = (lo + hi) / 2;
      if (missed(t)) hi = t;
      else lo = t;
    }
    dt = hi;
  }
  flight.elapsed += dt;
  flight.fleet = Math.min(DEPARTURE, fleet + cost(dt));
  if (flight.stage !== 'skim') align(flight, controls, dt);
  else {
    flight.dive += velocity * dt;
    scan(flight, dive, dt, controls.brake);
    if (flight.dive >= MAX_DIVE) flight.result = 'Orbit lost';
    if (flight.dive === 0 && flight.data >= MIN_DATA) flight.result = flight.goal;
  }
  if (!flight.result && (late || flight.fleet >= DEPARTURE)) {
    flight.result = flight.dive > 0 ? 'Missed escape' : 'Ship departed';
  }
}

export function signalScore(flight) {
  return Math.round(6000 * flight.data + 3000 * flight.detail + 1000 * (1 - flight.fleet / DEPARTURE));
}
