import { LIMITS, PRACTICE_LIMITS, brakeForecast, coastProjection, overLimit, stopPoint, telemetry } from './flight.mjs';
import { missionTime } from './missions.mjs';

const WARNING_SECONDS = 0.5;
const ALIGNMENT_ADVICE_SECONDS = 3;

/** Show small violations even when rounding would hide them. */
export function reading(value, limit) {
  const exceeded = overLimit(value, limit);
  const rounded = value.toFixed(2);
  const text = exceeded && rounded === limit.toFixed(2) ? '>' + rounded : rounded;
  return { text, exceeded };
}

/** Only evaluate docking checks when the craft reached the contact plane. */
export function debrief(flight) {
  const practice = flight.result === 'Out of range';
  const data = { ...telemetry(flight), range: flight.range };
  const checks = {};
  for (const [name, limit] of Object.entries(practice ? PRACTICE_LIMITS : LIMITS)) {
    checks[name] = { ...reading(data[name], limit), limit: limit.toFixed(2) };
  }
  const time = `Flight time ${missionTime(flight).toFixed(2)} s`;
  return {
    caption: practice ? `${time} · Practice limits` : `${time} · Range ${flight.range.toFixed(2)} m`,
    checks,
  };
}

// While coasting, the predicted stop moves at the current velocity.
// Only count down on axes still approaching the centerline.
function secondsToBrake(position, velocity, stop) {
  if (position * velocity >= 0) return Infinity;
  return -stop / velocity;
}

// Coasting before braking shifts the stop point by velocity times the delay.
function leavingPracticeArea({ vx, vy, closing }, stop) {
  if (closing < 0 && overLimit(stop.range - closing * WARNING_SECONDS, PRACTICE_LIMITS.range)) return true;
  // Even tangential motion can carry the craft outside the circular boundary.
  const offset = Math.hypot(stop.x + vx * WARNING_SECONDS, stop.y + vy * WARNING_SECONDS);
  return overLimit(offset, PRACTICE_LIMITS.offset);
}

// From inside the alignment circle, the later root of |position + velocity*t| = radius is the exit.
function secondsToExit({ x, y, vx, vy }, offset, drift) {
  if (drift === 0) return Infinity;
  const dot = x * vx + y * vy;
  const gap = Math.max(0, LIMITS.offset ** 2 - offset ** 2);
  const root = Math.sqrt(dot ** 2 + drift ** 2 * gap);
  // Avoid subtracting nearly equal numbers when moving outward near the edge.
  return dot > 0 ? gap / (root + dot) : (root - dot) / drift ** 2;
}

export function formatTime(seconds) {
  if (overLimit(0.1, seconds)) return '<0.1 s';
  if (seconds >= 3600) return '≥1 h';
  return seconds.toFixed(seconds < 100 ? 1 : 0) + ' s';
}

export function flightCue(flight, { offset, drift, closing }, braking) {
  if (flight.result) return { message: '' };
  if (braking) {
    const forecast = brakeForecast(flight);
    if (!forecast) return { message: drift || closing ? 'Braking on all axes' : 'Holding position' };
    if (forecast.result === 'Out of range') {
      return {
        message: 'Braking · Leaving practice area',
        warning: true,
        contactTime: 'Exit ' + formatTime(forecast.seconds),
      };
    }
    const safe = forecast.result === 'Docked';
    return {
      message: `Braking · ${safe ? 'Docking' : forecast.result} predicted`,
      warning: !safe,
      contactTime: 'ETA ' + formatTime(forecast.seconds),
    };
  }

  const stop = stopPoint(flight);
  const tooFast = overLimit(closing, LIMITS.closing);
  if (tooFast && stop.range < Math.max(1, closing * 0.75)) {
    return { message: 'Brake now · Hold Space to slow down', warning: true };
  }

  const excessDrift = overLimit(drift, LIMITS.drift);
  const coast = coastProjection(flight);
  const willMiss = overLimit(coast.offset, LIMITS.offset);
  if (closing > 0 && !tooFast && !excessDrift && !willMiss) {
    return { message: 'Ready for capture · Coast to the port', contactTime: 'ETA ' + formatTime(coast.seconds) };
  }
  if (coast.seconds <= WARNING_SECONDS) {
    if (willMiss) return { message: 'Brake now · On course to miss the port', warning: true };
    if (excessDrift) return { message: 'Brake now · Excess drift at contact', warning: true };
  }
  if (leavingPracticeArea(flight, stop)) {
    return { message: 'Brake now · Stay in the practice area', warning: true };
  }
  if (excessDrift) {
    if (!overLimit(Math.hypot(stop.x, stop.y), LIMITS.offset)) {
      return { message: 'Brake now to stop over the port', warning: true };
    }
    const remaining = Math.min(
      secondsToBrake(flight.x, flight.vx, stop.x),
      secondsToBrake(flight.y, flight.vy, stop.y),
    );
    if (remaining <= 0) return { message: 'Brake now to limit overshoot', warning: true };
    if (remaining <= WARNING_SECONDS) return { message: 'Prepare to brake · Approaching center' };
  }
  if (overLimit(offset, LIMITS.offset)) {
    const horizontal = flight.x < 0 ? 'right' : 'left';
    const vertical = flight.y < 0 ? 'up' : 'down';
    const direction = [
      Math.abs(flight.x) > 0.24 && horizontal,
      Math.abs(flight.y) > 0.24 && vertical,
    ].filter(Boolean).join(' and ');
    return { message: `Move ${direction} to center the diamond` };
  }
  if (excessDrift) return { message: 'Hold Brake to cancel sideways drift' };
  if (tooFast) return { message: 'Slow to the closing limit before contact' };
  const exit = secondsToExit(flight, offset, drift);
  if (!overLimit(exit, WARNING_SECONDS)) {
    return { message: 'Brake now · Losing alignment', warning: true, contactTime: 'Exit ' + formatTime(exit) };
  }
  const exitSoon = !overLimit(exit, ALIGNMENT_ADVICE_SECONDS);
  if (closing <= 0) {
    const approachTime = flight.range / LIMITS.closing;
    if (exitSoon && overLimit(approachTime, exit)) {
      return { message: 'Brake to cancel drift before approach', contactTime: 'Exit ' + formatTime(exit) };
    }
    return { message: 'Aligned · Use short forward pulses to approach' };
  }
  const message = 'Drifting off target · Brake to cancel drift';
  return exitSoon ? { message, contactTime: 'Exit ' + formatTime(exit) } : { message };
}

export function guidance(flight, data, braking) {
  return flightCue(flight, data, braking).message;
}
