import { LIMITS, coastOffset, overLimit, stopPoint } from './flight.mjs';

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
  if (position * velocity >= 0 || !overLimit(Math.abs(velocity), LIMITS.drift)) return Infinity;
  return -stop / velocity;
}

export function guidance(flight, { offset, drift, closing }, braking) {
  const stop = stopPoint(flight);
  if (overLimit(closing, LIMITS.closing) && stop.range < Math.max(1, closing * 0.75)) {
    return 'Brake now · Hold Space to slow down';
  }
  if (braking) return drift || closing ? 'Braking on all axes' : 'Holding position';
  if (overLimit(drift, LIMITS.drift)) {
    if (!overLimit(Math.hypot(stop.x, stop.y), LIMITS.offset)) {
      return 'Brake now to stop over the port';
    }
    const remaining = Math.min(
      secondsToBrake(flight.x, flight.vx, stop.x),
      secondsToBrake(flight.y, flight.vy, stop.y),
    );
    if (remaining <= 0) return 'Brake now to limit overshoot';
    if (remaining <= 0.5) return 'Prepare to brake · Approaching center';
  }
  if (overLimit(offset, LIMITS.offset)) {
    const horizontal = flight.x < 0 ? 'right' : 'left';
    const vertical = flight.y < 0 ? 'up' : 'down';
    const direction = [
      Math.abs(flight.x) > 0.24 && horizontal,
      Math.abs(flight.y) > 0.24 && vertical,
    ].filter(Boolean).join(' and ');
    return `Move ${direction} to center the diamond`;
  }
  if (overLimit(drift, LIMITS.drift)) return 'Hold Brake to cancel sideways drift';
  if (closing <= 0) return 'Aligned · Use short forward pulses to approach';
  if (overLimit(closing, LIMITS.closing)) return 'Slow to the closing limit before contact';
  if (overLimit(coastOffset(flight), LIMITS.offset)) return 'Drifting off target · Brake to cancel drift';
  return 'Ready for capture · Coast to the port';
}
