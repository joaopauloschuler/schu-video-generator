import { LIMITS, PRACTICE_LIMITS, coastProjection, overLimit, stopPoint } from './flight.mjs';

const WARNING_SECONDS = 0.5;

/** Show small violations even when rounding would hide them. */
export function reading(value, limit) {
  const exceeded = overLimit(value, limit);
  const rounded = value.toFixed(2);
  const text = exceeded && rounded === limit.toFixed(2) ? '>' + rounded : rounded;
  return { text, exceeded };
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

function contactTime(seconds) {
  if (seconds < 0.1) return 'ETA <0.1 s';
  if (seconds >= 3600) return 'ETA ≥1 h';
  return 'ETA ' + seconds.toFixed(seconds < 100 ? 1 : 0) + ' s';
}

export function flightCue(flight, { offset, drift, closing }, braking) {
  if (flight.result) return { message: '' };
  const stop = stopPoint(flight);
  const tooFast = overLimit(closing, LIMITS.closing);
  if (tooFast && stop.range < Math.max(1, closing * 0.75)) {
    return { message: 'Brake now · Hold Space to slow down', warning: true };
  }
  if (braking) return { message: drift || closing ? 'Braking on all axes' : 'Holding position' };

  const excessDrift = overLimit(drift, LIMITS.drift);
  const coast = coastProjection(flight);
  const willMiss = overLimit(coast.offset, LIMITS.offset);
  if (closing > 0 && !tooFast && !excessDrift && !willMiss) {
    return { message: 'Ready for capture · Coast to the port', contactTime: contactTime(coast.seconds) };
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
  if (closing <= 0) return { message: 'Aligned · Use short forward pulses to approach' };
  if (tooFast) return { message: 'Slow to the closing limit before contact' };
  return { message: 'Drifting off target · Brake to cancel drift' };
}

export function guidance(flight, data, braking) {
  return flightCue(flight, data, braking).message;
}
