// Depth is measured down from the cloud tops in atmospheric scale heights.
// The vertical transit is accelerated. Cross-track distances are local metres.
export const SAMPLE = 0.46;
export const CRUSH = 1;
export const SHEAR = 0.39;
export const LIFT_WIDTH = 70;
export const HOOK_WIDTH = 38;
export const DEADLINE = 48;
export const storm = flight => flight.stage === 'storm';
export const scaleHeight = flight => flight.saturn ? 54 : 27;
export const pressure = depth => Math.exp(depth);

export function stormFlight(saturn) {
  return {
    stage: 'storm', goal: 'Glider recovered', saturn, x: 0, depth: 0, sink: 0, bank: 0,
    sample: 0, quality: 0, secondJet: false, breakout: false, hook: 0,
    scooping: false, trimming: false, peak: 0, windTravel: 0,
  };
}

export function stormLeg(flight) {
  if (flight.breakout) return 'catch';
  if (flight.secondJet) return 'jet';
  if (flight.sample === 1) return 'lift';
  return flight.sample || flight.depth >= SAMPLE ? 'collect' : 'dive';
}

// The same drifting coordinates drive the air, pilot cues and visible beacons.
export function currents({ saturn, elapsed: t, depth, secondJet, breakout, x }) {
  const carrier = (saturn ? 216 : -95) + 32 * Math.sin(t * 0.29);
  const plume = (saturn ? secondJet ? 62 : -135 : 145) + 22 * Math.sin(t * 0.4);
  const gap = (breakout ? carrier : plume) - x;
  const wind = saturn ? 16 * Math.tanh((depth - SHEAR) * 18) + 6 * Math.sin(t * 1.1) :
    8 * Math.sin(t * 0.6 + depth * 2);
  return { carrier, plume, gap, wind, aligned: Math.abs(gap) <= (breakout ? HOOK_WIDTH : LIFT_WIDTH) };
}

export function stormScore(flight) {
  return Math.round(3000 + 5000 * flight.quality + 2000 * (1 - flight.elapsed / DEADLINE));
}

export function flyStorm(flight, {
  right = 0, up = 0, forward = 0, brake, fireQ: trim = forward < 0, fireE: scoop = forward > 0,
}, dt) {
  const { wind, aligned } = currents(flight);
  const { saturn, sample, breakout, secondJet } = flight;
  // A fractional last tick must not grant extra time after the carrier leaves.
  const reeling = breakout && brake && aligned;
  dt = Math.min(dt, DEADLINE - flight.elapsed, reeling ? (1 - flight.hook) * 2 : Infinity);
  flight.elapsed += dt;
  flight.trimming = trim;
  flight.windTravel += wind * dt;
  // Banking sets an air-relative velocity. The trim servo crabs into the gusts.
  const roll = right * 54 - (trim ? wind : 0);
  flight.bank += (roll - flight.bank) * (1 - Math.exp(-dt / 0.38));
  flight.vx = flight.bank + wind;
  flight.x += flight.vx * dt;

  if (breakout) {
    // The tow line reels out twice as fast as it winds in when the pilot slips away.
    const secured = reeling && currents(flight).aligned;
    flight.hook = Math.max(0, flight.hook + dt * (secured ? 0.5 : -1));
    if (flight.hook >= 1 - 1e-10) {
      flight.hook = 1;
      flight.result = flight.goal;
    }
  } else {
    const lift = sample === 1 && aligned;
    const descent = up < 0 ? 0.125 : up > 0 ? (lift ? -0.13 : -0.018) : 0;
    flight.sink += (descent - flight.sink) * (1 - Math.exp(-dt / 0.36));
    // The upper inversion blocks an unaided climb. Each Saturn jet ends at a different layer.
    const floor = sample < 1 ? 0 : saturn && !secondJet ? SHEAR : 0;
    const barrier = lift ? floor : Math.min(flight.depth, floor + 0.22);
    flight.depth = Math.max(barrier, flight.depth + flight.sink * dt);
    if (flight.depth === barrier && flight.sink < 0) flight.sink = 0;
    flight.peak = Math.max(flight.peak, flight.depth);
    flight.scooping = scoop && flight.depth >= SAMPLE && sample < 1;
    if (flight.scooping) {
      const amount = Math.min(1 - sample, dt / 2);
      flight.sample += amount;
      flight.quality += amount * (flight.depth - SAMPLE) / (CRUSH - SAMPLE);
      if (flight.sample >= 1 - 1e-10) {
        flight.sample = 1;
        flight.scooping = false;
      }
    }
    if (sample === 1 && flight.depth <= floor && lift) {
      if (saturn && !secondJet) flight.secondJet = true;
      else flight.breakout = true;
    }
    if (flight.depth >= CRUSH) flight.result = 'Pressure failure';
  }
  if (!flight.result && flight.elapsed >= DEADLINE - 1e-10) {
    flight.elapsed = DEADLINE;
    flight.result = 'Carrier departed';
  }
}
