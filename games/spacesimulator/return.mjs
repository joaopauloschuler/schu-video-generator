import { RUNWAY, RUNWAY_WIDTH, ORBIT_ALTITUDE, ORBIT_SPEED, departure, clamp, level } from './departure.mjs';

export const RETURN_ROUTE = ['undock', 'burn', 'entry', 'glide', 'rollout'];
export const CLEARANCE = 16;
export const BURN = 90;
export const BURN_MARGIN = 15;
export const BRAKING = 8;
export const LANDING = { speed: 110, sink: 3, bank: 8, offset: RUNWAY_WIDTH/2 };
const BURN_EPSILON = 1e-8;
const MAX_BURN = BURN + BURN_MARGIN + BURN_EPSILON;
const BURN_WINDOW = 9;
const GLIDE_HEIGHT = 225;
const ENTRY_SLOPE = 0.15;

/** Start at Kestrel. Negative distance means the runway threshold is still ahead. */
export function returnFlight() {
  return {
    ...departure(), stage: 'undock', goal: 'Landed', x: 0, y: 0, range: 0,
    speed: ORBIT_SPEED, altitude: ORBIT_ALTITUDE, burn: 0, window: BURN_WINDOW,
    heat: 0, trim: 0, sink: 0, airbrake: false, touchdownSpeed: 0, touchdownBank: 0, touchdownOffset: 0,
  };
}

export function returning(flight) {
  return RETURN_ROUTE.includes(flight.stage);
}

function leaveStation(flight, controls, dt, advance) {
  if (controls.undock) {
    advance(flight, controls, dt);
    if (flight.result) return;
  } else {
    flight.elapsed += dt;
    const away = Math.max(0, -flight.closing - (controls.brake ? 2 : controls.forward ?? 0) * 2 * dt);
    flight.range += (away - flight.closing) * dt / 2;
    flight.closing = -away;
  }
  if (flight.range >= CLEARANCE) {
    flight.stage = 'burn';
    flight.closing = 0;
  }
}

export function inEntryCorridor(burn) {
  return burn >= BURN - BURN_MARGIN - BURN_EPSILON && burn <= MAX_BURN;
}

/** Set the runway approach from the burn equivalent at the entry interface. */
export function enterAtmosphere(flight) {
  flight.stage = 'entry';
  flight.pitch = 24;
  flight.speed = ORBIT_SPEED - flight.burn;
  flight.distance = -flight.altitude / ENTRY_SLOPE + (BURN - flight.burn) * 10;
}

function deorbit(flight, forward, dt) {
  flight.throttle = forward > 0 ? 1 : 0;
  flight.window -= dt;
  if (forward > 0) flight.burn += 30 * dt;
  flight.speed = ORBIT_SPEED - flight.burn;
  if (flight.burn > MAX_BURN) flight.result = 'Burn too long';
  else if (flight.window < 0) flight.result = 'Missed burn';
  else if (forward <= 0 && inEntryCorridor(flight.burn)) enterAtmosphere(flight);
}

function touchDown(flight) {
  flight.altitude = 0;
  flight.airbrake = false;
  flight.touchdownSpeed = flight.speed;
  flight.touchdownBank = Math.abs(flight.bank);
  flight.touchdownOffset = Math.abs(flight.crossTrack);
  if (flight.distance < 0) flight.result = 'Short of runway';
  else if (flight.touchdownOffset > LANDING.offset) flight.result = 'Missed runway';
  else if (flight.speed > LANDING.speed) flight.result = 'Fast landing';
  else if (flight.sink > LANDING.sink || flight.touchdownBank > LANDING.bank) flight.result = 'Hard landing';
  else flight.stage = 'rollout';
}

function descend(flight, controls, dt) {
  const { right = 0, up = 0, forward = 0, brake = false, level: leveling = brake,
    assist = true, rudder = 0 } = controls;
  const entry = flight.stage === 'entry';
  const height = flight.altitude;
  const seconds = dt * (1 + 17 * clamp((height - GLIDE_HEIGHT) / 1200, 0, 1));
  if (flight.odyssey) flight.missionTime += seconds;
  const bankLimit = entry ? 55 : 25;
  flight.bank = leveling || (assist && !right) ? level(flight.bank, 60 * dt) :
    clamp(flight.bank + right * 50 * dt, -bankLimit, bankLimit);
  const bank = Math.abs(flight.bank) / 55;
  flight.trim = leveling ? level(flight.trim, 18 * dt) :
    clamp(flight.trim + up * 12 * dt, -10, entry ? 10 : 5.5);
  flight.pitch = flight.trim + 24 * clamp((height - GLIDE_HEIGHT) / 8000, 0, 1);

  // The guidance system tracks the entry corridor. As the air thickens the
  // pilot takes over the glide slope. Steeper flight trades altitude for speed.
  const dense = Math.exp(-height / 10500);
  const slope = entry ? ENTRY_SLOPE - 0.001 * flight.trim * dense :
    0.11 - flight.pitch * 0.017 + bank * 0.06;
  const drag = entry ? 0.00006 * (1 + bank * 0.55 + flight.trim * 0.03) : 0.000135;
  flight.airbrake = controls.airbrake ?? (!entry && forward < 0);
  const acceleration = 9.81 * slope - (drag + (flight.airbrake ? 0.00033 : 0)) * dense * flight.speed ** 2;
  flight.speed = Math.max(0, flight.speed + acceleration * seconds);
  flight.sink = flight.speed * slope;
  // Stop at wheel contact, even on a fractional tick.
  const travel = Math.min(flight.speed * seconds, height / slope);
  flight.distance += travel;
  flight.altitude = flight.sink * seconds >= height ? 0 : height - flight.sink * seconds;
  // Heading hold keeps the runway ahead during long bank reversals.
  const turn = Math.sin(flight.bank * Math.PI / 180) * 0.25 + rudder;
  flight.crossTrack += travel * turn * (entry ? 0.008 : 1);
  if (entry) {
    flight.crossTrack *= Math.exp(-travel / 5500);
    // Convective heating rises with the square root of density and the cube of speed.
    const heat = 9.4 * Math.sqrt(dense) * (flight.speed / ORBIT_SPEED) ** 3;
    flight.heat += (heat - flight.heat) * dt * 3;
    if (flight.heat >= 1) flight.result = 'Heat shield lost';
    else if (flight.altitude <= GLIDE_HEIGHT) {
      flight.stage = 'glide';
      flight.heat = 0;
    }
  } else if (flight.speed < 60) flight.result = 'Stall';
  else if (flight.distance > RUNWAY) flight.result = 'Runway overrun';
  else if (flight.altitude <= 0) touchDown(flight);
}

export function flyReturn(flight, controls, dt, advance) {
  if (flight.stage === 'undock') return leaveStation(flight, controls, dt, advance);
  const { right = 0, forward = 0, brake = false, rudder } = controls;
  flight.elapsed += dt;
  switch (flight.stage) {
    case 'burn': return deorbit(flight, forward, dt);
    case 'rollout': {
      flight.pitch = level(flight.pitch, 4 * dt);
      flight.bank = level(flight.bank, 12 * dt);
      const deceleration = brake ? BRAKING : 0.8;
      const duration = Math.min(dt, flight.speed / deceleration);
      if (flight.odyssey) flight.missionTime += duration;
      const travel = duration * (flight.speed - deceleration * duration / 2);
      flight.speed = Math.max(0, flight.speed - deceleration * dt);
      flight.distance += travel;
      flight.crossTrack += (rudder ?? right * 0.18) * travel;
      if (flight.distance > RUNWAY) flight.result = 'Runway overrun';
      else if (Math.abs(flight.crossTrack) > LANDING.offset) flight.result = 'Left runway';
      else if (flight.speed === 0) flight.result = flight.goal;
      return;
    }
    default: descend(flight, controls, dt);
  }
}
