import { FUEL, GRAVITY, LIFT, PAD, STEER, cargoMetrics, terrainHeight } from './lunar.mjs';

export const lunarHelp = 'Hold Q to keep your current vertical speed. E increases lift, even over Q. Release both for free fall. Use WASD to steer and Space to stop horizontal drift. The cross shows touchdown in free fall. Aim inside the mint ring. Save fuel and land gently near the center for more points.';

const fuelPercent = fuel => Math.ceil(100 * fuel / FUEL);

export function lunarReport(flight) {
  const messages = {
    'Cargo delivered': 'Payload secured. Accuracy, sink rate, drift and fuel determine your score.',
    'Off pad': 'Cargo missed the pad. Steer with WASD, then hold Space to stop inside the mint ring.',
    'Hard landing': 'The landing gear buckled. Hold E earlier to slow the descent.',
    'Cargo toppled': 'Too much sideways speed. Hold Space to stop drifting before touchdown.',
    'Left landing site': 'Stay within 85 m of the pad and below 115 m.',
  };
  return messages[flight.result] + ' Fuel left ' + fuelPercent(flight.fuel) + '%.';
}

function steeringCue(flight, drift, projection) {
  const { x, y, vx, vy, altitude, sink, fuel } = flight;
  // A line through the pad is only useful if we can reach it before touchdown.
  const trimmed = sink > 0 ? Math.min(fuel / GRAVITY, altitude / sink) : 0;
  const closest = Math.max(0, -(x * vx + y * vy) / (drift * drift || 1));
  const coast = Math.min(closest, Math.max(trimmed, projection.seconds));
  const dx = x + vx * coast, dy = y + vy * coast;
  if (drift > PAD.drift && coast <= drift / (2 * STEER) + 0.6) return 'Hold Space to stop drift';
  if (Math.hypot(dx, dy) < 1.5) return drift > PAD.drift ? 'On course · Coast toward the pad' : 'On target';
  const key = Math.abs(dx) > Math.abs(dy) ? (dx < 0 ? 'D' : 'A') : (dy < 0 ? 'W' : 'S');
  return 'Tap ' + key + ' to aim at the pad';
}

export function lunarInstruments(flight, projection) {
  const { x, y, altitude, sink, fuel, elapsed } = flight;
  const height = altitude - terrainHeight(x, y);
  const { drift } = cargoMetrics(flight);
  const offset = Math.hypot(projection.x, projection.y);
  const burnHeight = sink ** 2 / (2 * (LIFT - GRAVITY)) + 0.6 * sink;
  const lifting = flight.throttle * LIFT > GRAVITY + 0.01;
  const flare = sink > 1 && height <= burnHeight + (lifting ? 3 : 0);
  const steer = steeringCue(flight, drift, projection);
  let message;
  if (!elapsed) message = 'Hold Q to keep sink rate · Tap W to aim';
  else if (!fuel) message = 'Fuel empty · Free fall';
  else if (sink < 0) message = 'Climbing · Release E and Q to descend';
  else if (flare) message = 'Lift with E to 1 m/s · ' + steer;
  else if (sink < 0.35) message = 'Release E and Q to descend';
  else if (lifting) message = 'Release E · Q to hold sink rate';
  else message = steer + (flight.throttle ? '' : ' · Q to hold sink rate');
  return { message, warning: flare || !fuel, metrics: [
    ['Height', height.toFixed(1), 'm', 'AGL'],
    [sink < 0 ? 'Climb' : 'Sink', Math.abs(sink).toFixed(2), 'm/s', '≤ ' + PAD.sink + ' m/s', sink > PAD.sink],
    ['Drift', drift.toFixed(2), 'm/s', '≤ ' + PAD.drift + ' m/s', drift > PAD.drift],
    ['Fuel', fuelPercent(fuel), '%', fuel.toFixed(1) + ' m/s', fuel < 5],
  ], prediction: 'If cut · ' + projection.seconds.toFixed(1) + ' s · ' + offset.toFixed(1) + ' m off' };
}
