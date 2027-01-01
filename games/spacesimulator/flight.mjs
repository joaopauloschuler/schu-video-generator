import { flyMountain, mountain } from './mountain.mjs';
import { flySignal, signal, signalLeg } from './signal.mjs';
import { flyStorm, storm, stormLeg } from './storm.mjs';
import { exhausted, flyRescue, flyRescueApproach, onMap, rescuing } from './rescue.mjs';
import { flyReturn, returning } from './return.mjs';
import { departing, flyDeparture } from './departure.mjs';
import { flyLunar, lunar } from './lunar.mjs';
import { flyOdyssey, landerDocking, returnedSample } from './odyssey-flight.mjs';

// Port-centred frame in metres. Positive x is right, positive y is up.
// Range measures the gap between the collars. A positive closing speed reduces it.
export const STEP = 1 / 120;
export const LIMITS = { offset: 0.35, drift: 0.15, closing: 0.5 };
export const CAPTURE_ANGLE = 8;
export const PRACTICE_LIMITS = { offset: 15, range: 60 };
const ORBIT_LIMITS = { ...PRACTICE_LIMITS, range: 180 };
export function practiceLimits(flight) {
  return flight.stage === 'orbit' || rescuing(flight) ? ORBIT_LIMITS : PRACTICE_LIMITS;
}

export const LATERAL_ACCEL = 1.5;
export const AXIAL_ACCEL = 2;
const STOP_EPSILON = 1e-11;
const EXIT_TIME_EPSILON = 1e-11;

/** Allow for accumulated floating-point error at inclusive limits. */
export function overLimit(value, limit) {
  return value > limit + 1e-10;
}

export function newFlight() {
  return { x: -3, y: -1.5, range: 20, vx: 0, vy: 0, closing: 0, elapsed: 0, result: null };
}

export function completed(flight) {
  if (flight.destination === 'proxima') return false;
  if (flight.destination === 'mars' || flight.destination === 'europa' || flight.destination === 'titan') {
    return flight.result === 'Landed' && flight.stage === 'rollout' && flight.speed === 0 && returnedSample(flight);
  }
  return flight.result === (flight.goal ?? 'Docked');
}

export function activeGate(flight) {
  return flight.gates?.[flight.gateIndex];
}

/** The flight plan can change legs without switching physics or controls. */
export function activeLeg(flight) {
  if (signal(flight)) return signalLeg(flight);
  if (storm(flight)) return stormLeg(flight);
  return flight.stage === 'orbit' && !activeGate(flight) ? 'docking' : flight.stage ?? 'docking';
}

/** Express position in metres relative to the next aperture or the docking port. */
export function targetFrame(flight) {
  const gate = activeGate(flight);
  if (!gate) return flight;
  return { ...flight, x: flight.x - gate.x, y: flight.y - gate.y, range: flight.range - gate.range };
}

export function telemetry(flight) {
  const { x, y, vx, vy, closing } = flight;
  return { offset: Math.hypot(x, y), drift: Math.hypot(vx, vy), closing };
}

// At the plane, null means a cleared gate. Capture also checks crew and attitude.
export function dockingResult(gate, { offset, drift, closing }, { eva, misaligned } = {}) {
  if (gate) return overLimit(offset, gate.radius) ? 'Missed gate' : null;
  if (overLimit(offset, LIMITS.offset)) return 'Missed port';
  if (eva) return 'Uncrewed contact';
  if (overLimit(closing, LIMITS.closing)) return 'Hard contact';
  if (overLimit(drift, LIMITS.drift)) return 'Excess drift';
  return misaligned ? 'Misaligned port' : 'Docked';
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

/** Return true only if coasting through the active gate precludes reaching the next. */
export function nextGateOutOfReach(flight, coastSeconds) {
  const { x, y, vx, vy, closing, gates, gateIndex } = flight;
  const next = gates?.[gateIndex + 1];
  if (!next || closing <= 0) return false;

  const gap = gates[gateIndex].range - next.range;
  const stopTime = closing / AXIAL_ACCEL;
  function crossing(forward) {
    const axial = motion(closing, forward, AXIAL_ACCEL, false, stopTime);
    return firstContact(gap, closing, axial, stopTime);
  }
  const latest = crossing(-1);
  if (!latest) return false; // Stopping short leaves time to reposition.

  // Independent thrusters can reach a square around the drifting craft.
  // Each edge extends farthest at an endpoint (linear drift plus quadratic reach).
  function missesThroughout(start, end) {
    const startReach = LATERAL_ACCEL * start ** 2 / 2;
    const endReach = LATERAL_ACCEL * end ** 2 / 2;
    function axisGap(offset, velocity) {
      const a = offset + velocity * (coastSeconds + start);
      const b = offset + velocity * (coastSeconds + end);
      const lower = Math.min(a - startReach, b - endReach);
      const upper = Math.max(a + startReach, b + endReach);
      return Math.max(0, lower) + Math.min(0, upper);
    }
    const dx = axisGap(x - next.x, vx);
    const dy = axisGap(y - next.y, vy);
    const offset = Math.hypot(dx, dy);
    if (overLimit(offset, next.radius)) return true;
    // The axes can line up at different times even within one tick. Project both
    // onto the direction of the nearest corner. The minimum is still at an endpoint.
    if (end - start <= STEP) {
      if (!dx || !dy) return false;
      function projectedGap(time, reach) {
        const cx = x - next.x + vx * (coastSeconds + time);
        const cy = y - next.y + vy * (coastSeconds + time);
        return (cx * dx + cy * dy - reach * (Math.abs(dx) + Math.abs(dy))) / offset;
      }
      return overLimit(Math.min(projectedGap(start, startReach), projectedGap(end, endReach)), next.radius);
    }
    const middle = (start + end) / 2;
    return missesThroughout(start, middle) && missesThroughout(middle, end);
  }
  return missesThroughout(crossing(1).dt, latest.dt);
}

function outsidePractice(offset, range, limits) {
  return overLimit(offset, limits.offset) || overLimit(range, limits.range);
}

// A brake can leave an axis stationary at the limit for most of a tick.
// Equal speeds mean no acceleration anywhere in this fixed-command interval.
function intervalAcceleration(start, end) {
  return start?.speed === end.speed ? 0 : end.acceleration;
}

function practiceExit(sample, start, end, limits) {
  const span = end.dt - start.dt;
  // With acceleration bounded by A, the path stays within A * span² / 8 of its
  // chord, even if a brake stops mid-tick. Only subdivide near a possible exit.
  const bend = span ** 2 / 8;
  const lateral = Math.hypot(intervalAcceleration(start.horizontal, end.horizontal),
    intervalAcceleration(start.vertical, end.vertical));
  const offset = Math.max(start.offset, end.offset) + lateral * bend;
  const range = Math.max(start.range, end.range) + Math.max(0, intervalAcceleration(start.axial, end.axial)) * bend;
  if (!outsidePractice(offset, range, limits)) return null;

  // Keep the outside sample so the debrief identifies the breached limit.
  if (span <= EXIT_TIME_EPSILON) return outsidePractice(end.offset, end.range, limits) ? end : null;
  const middle = sample(start.dt + span / 2);
  return practiceExit(sample, start, middle, limits) ?? practiceExit(sample, middle, end, limits);
}

function advance(flight, controls, duration, onGate) {
  const { right = 0, up = 0, forward = 0, brake = false } = controls;
  const start = { dt: 0, offset: Math.hypot(flight.x, flight.y), range: flight.range };
  const limits = practiceLimits(flight);
  if (outsidePractice(start.offset, start.range, limits)) {
    flight.result = 'Out of range';
    return;
  }
  // During undocking the collar cannot travel into the station.
  const undocking = flight.stage === 'undock';
  const axialBrake = brake || (undocking && forward > 0 && flight.closing + forward * AXIAL_ACCEL * duration > 0);
  const axial = motion(flight.closing, forward, AXIAL_ACCEL, axialBrake, duration);
  const gate = activeGate(flight);
  const plane = gate?.range ?? 0;
  const gap = flight.range - plane;
  const departing = (gate || undocking) && gap <= 0 && flight.closing <= 0 && axial.speed <= 0;
  const contact = departing ? null : firstContact(gap, flight.closing, axial, duration);
  function sample(dt) {
    const horizontal = motion(flight.vx, right, LATERAL_ACCEL, brake, dt);
    const vertical = motion(flight.vy, up, LATERAL_ACCEL, brake, dt);
    const depth = dt === duration ? axial : motion(flight.closing, forward, AXIAL_ACCEL, axialBrake, dt);
    const x = flight.x + horizontal.distance;
    const y = flight.y + vertical.distance;
    return { dt, x, y, offset: Math.hypot(x, y), range: flight.range - depth.distance,
      horizontal, vertical, axial: depth };
  }
  const end = sample(contact?.dt ?? duration);
  const exit = practiceExit(sample, start, end, limits);
  const final = exit ?? end;
  if (flight.odyssey) {
    flight.missionTime += final.dt;
    const tank = landerDocking(flight) ? 'landerFuel' : 'propellant';
    const cost = Math.abs(final.horizontal.speed - flight.vx) +
      Math.abs(final.vertical.speed - flight.vy) + Math.abs(final.axial.speed - flight.closing);
    flight[tank] = Math.max(0, flight[tank] - cost);
    if (flight[tank] === 0) flight.result = 'Propellant depleted';
  }
  flight.x = final.x;
  flight.y = final.y;
  flight.vx = contact || exit ? final.horizontal.speed : freeFlightSpeed(final.horizontal);
  flight.vy = contact || exit ? final.vertical.speed : freeFlightSpeed(final.vertical);
  flight.range = final.range;
  flight.closing = exit ? final.axial.speed : freeFlightSpeed(final.axial);
  flight.elapsed += final.dt;
  const angle = controls.orientAt?.(flight.elapsed) ?? 0;

  if (flight.result) return;
  if (exit) {
    flight.result = 'Out of range';
  } else if (contact) {
    flight.range = plane;
    flight.closing = contact.speed;
    flight.result = dockingResult(gate, telemetry(targetFrame(flight)), { misaligned: overLimit(angle, CAPTURE_ANGLE) });
    if (flight.result) return;
    flight.gateIndex++;
    onGate?.();
    if (final.dt < duration) advance(flight, controls, duration - final.dt, onGate);
  }
}

/** Advance up to one tick (seconds), stopping at a miss, contact or practice exit. */
export function step(flight, controls = {}, duration = STEP, onGate) {
  if (flight.result) return;
  if (flight.odyssey) flyOdyssey(flight, controls, duration, advance, onGate);
  else if (departing(flight)) flyDeparture(flight, controls, duration);
  else if (returning(flight)) flyReturn(flight, controls, duration, advance);
  else if (mountain(flight)) flyMountain(flight, controls, duration);
  else if (signal(flight)) flySignal(flight, controls, duration);
  else if (storm(flight)) flyStorm(flight, controls, duration);
  else if (lunar(flight)) flyLunar(flight, controls, duration);
  else if (onMap(flight)) flyRescue(flight, controls, duration);
  else if (rescuing(flight)) flyRescueApproach(flight, controls, duration, advance);
  else advance(flight, controls, duration, onGate);
}

/** Forecast the first terminal event under continuous braking. */
export function brakeForecast(flight) {
  if (flight.odyssey && flight.stage !== 'orbit' && !landerDocking(flight)) return null;
  if (flight.result || departing(flight) || returning(flight) || onMap(flight) || lunar(flight)
      || storm(flight) || signal(flight) || mountain(flight)) return null;
  const projected = { ...flight, elapsed: 0 };
  // A curved braking path can leave the practice circle and re-enter before contact.
  // Use the same ticks as flight so contact still wins on a simultaneous exit.
  while (projected.vx || projected.vy || projected.closing) {
    // Keep Odyssey's fuel costs, but stop at contact before servicing the ship.
    if (projected.odyssey) advance(projected, { brake: true }, STEP);
    else step(projected, { brake: true });
    if (projected.result) {
      const forecast = { seconds: projected.elapsed, result: projected.result, ...telemetry(projected) };
      if (projected.result === 'Missed gate') {
        forecast.gateIndex = projected.gateIndex;
        forecast.offset = telemetry(targetFrame(projected)).offset;
      }
      return forecast;
    }
  }
  return null;
}

/** Return only a reachable contact, never a practice exit. */
export function brakeProjection(flight) {
  if (flight.closing <= 0) return null;
  const forecast = brakeForecast(flight);
  const result = forecast?.result;
  return result === 'Out of range' || result === 'Missed gate' ||
    result === 'Propellant depleted' || exhausted(result) ? null : forecast;
}

/** Predict where full counterthrust would stop the craft. */
export function stopPoint({ x, y, vx, vy, range, closing }) {
  return {
    x: x + stopDistance(vx, LATERAL_ACCEL),
    y: y + stopDistance(vy, LATERAL_ACCEL),
    range: range - stopDistance(closing, AXIAL_ACCEL),
  };
}
