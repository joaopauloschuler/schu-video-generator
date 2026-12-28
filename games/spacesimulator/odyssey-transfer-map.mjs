import { chartContext } from './orbit-map.mjs';
import { MOON_DISTANCE, transferNode } from './odyssey-transfer.mjs';
import { ALERT, GOLD, ICE, MINT, label, ring, shipMarker, stroke, transferScale } from './transfer-chart.mjs';

// Magnify the arrival error independently of the 384,400 km overview.
function arrivalScale(ctx, flight, plan, width, font) {
  const { window, error, duration } = plan;
  const planning = transferNode(flight);
  const title = planning ? (flight.homebound ? 'ENTRY' : 'CAPTURE') + ' WINDOW  ±' + window + ' KM' :
    'COAST  ' + (flight.transferTime / 3600).toFixed(1) + ' / ' + (duration / 3600).toFixed(1) + ' H';
  transferScale(ctx, title, width, font, planning ? { offset: error / window } : { progress: flight.transferTime / duration });
}

/** Return CSS coordinates for the two enlarged Three.js bodies behind the plot. */
export function drawTransferMap(canvas, flight, view, plan) {
  const { ctx, centerY } = chartContext(canvas, view);
  const width = 2 * Math.min(view.left, view.right);
  const height = Math.max(1, view.up + view.down);
  const side = width > height * 1.65;
  const unit = Math.max(1, Math.min((side ? width * 0.6 : width) / 1.38, (side ? height : height - 52) / 1.42));
  const size = Math.max(0.55, Math.min(unit / 300, 1.4));
  const font = Math.max(10, Math.round(12 * size));
  const { homebound, transferTime } = flight;
  const { path, moon, duration, gate, aligned } = plan;
  const earth = { x: -(side ? 0.95 : 0.5) * unit, y: 0.27 * unit - (side ? 0 : 26), radius: unit * 0.076 };
  const orbit = earth.radius * 1.42;
  const periapsis = path(homebound ? duration : 0);
  const parking = Math.hypot(periapsis.x, periapsis.y) / MOON_DISTANCE;
  // Reflect the outbound view so the Moon's arc always sweeps above the route.
  const sign = homebound ? -1 : 1;
  function project(p) {
    // Enlarge low orbit with the globe, tapering back to scale by the first grid arc.
    // The preview, ship and entry marker must meet at the same spot on that orbit.
    const radius = Math.hypot(p.x, p.y) / MOON_DISTANCE;
    const zoom = Math.max(0, (0.25 - radius) / (0.25 - parking)) ** 2;
    const scale = (unit + (orbit - parking * unit) * zoom / radius) / MOON_DISTANCE;
    return { x: earth.x + scale * p.x, y: earth.y + sign * scale * p.y };
  }
  const lunar = { ...project(moon(transferTime)), radius: unit * 0.046 };
  ctx.save();
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.strokeStyle = '#8ed6ff20';
  for (let i = 1; i <= 4; i++) {
    ctx.beginPath();
    ctx.arc(earth.x, earth.y, unit * i / 4, -1.08, 0.34);
    stroke(ctx, i === 4 ? ICE + '68' : ICE + '32', 1, i === 4 ? [] : [2, 6]);
  }
  function trace(at, from, to, ink, weight, dash) {
    ctx.beginPath();
    for (let i = 0; i <= 120; i++) {
      // Sample more densely at the fast turn around Earth.
      const t = i / 120;
      const fraction = at === moon ? t : homebound ? t * (2 - t) : t * t;
      const p = project(at(from + (to - from) * fraction));
      ctx.lineTo(p.x, p.y);
    }
    stroke(ctx, ink, weight, dash);
  }
  trace(moon, transferTime, duration, ICE, 1.5, [3, 5]);
  const ink = aligned ? MINT : ALERT;
  ctx.shadowBlur = 10;
  ctx.shadowColor = ink + 'bb';
  if (transferTime) trace(path, 0, transferTime, MINT + '88', 2);
  trace(path, transferTime, duration, ink, 2.4 * size, [7, 5]);
  ctx.shadowBlur = 0;
  // Equal time intervals show where the craft moves fastest.
  for (let t = 43200; t < duration; t += 43200) {
    const p = project(path(t));
    ring(ctx, p, 2.3 * size, ink, 1.4);
    ctx.fillStyle = '#061020';
    ctx.fill();
  }
  const arrival = project(path(duration));
  if (homebound) {
    const target = { x: earth.x + orbit * Math.cos(gate), y: earth.y - orbit * Math.sin(gate) };
    ring(ctx, earth, orbit, ICE + '88', 1, [2, 4]);
    ring(ctx, target, 6 * size, GOLD, 2);
  } else {
    const target = project(moon(duration));
    ring(ctx, target, 13 * size, GOLD, 1.4, [3, 4]);
    ring(ctx, target, 8 * size, GOLD, 1.5);
  }
  ring(ctx, arrival, 3 * size, ink, 1);
  ctx.fillStyle = ink;
  ctx.fill();
  const ship = project(plan.ship);
  const next = project(path(Math.min(duration, transferTime + 300)));
  if (transferNode(flight)) {
    ring(ctx, ship, 17 * size, MINT, 1.5, [3, 5]);
    if (unit > 195) {
      const direction = homebound ? -1 : 1;
      const x = ship.x + direction * 52 * size;
      const y = ship.y - 42 * size;
      ctx.beginPath();
      ctx.moveTo(ship.x + direction * 13 * size, ship.y - 13 * size);
      ctx.lineTo(x, y);
      stroke(ctx, MINT + 'aa');
      label(ctx, x, y, 'BURN', MINT, font);
    }
  }
  shipMarker(ctx, ship, next, size);
  if (unit >= 120) {
    label(ctx, earth.x, earth.y + 0.18 * unit, 'EARTH', ICE, font);
    label(ctx, lunar.x, lunar.y - lunar.radius - 1.1 * font, 'MOON', ICE, font);
    if (!homebound && Math.hypot(lunar.x - arrival.x, lunar.y - arrival.y) > 85 * size) {
      const target = project(moon(duration));
      label(ctx, target.x, target.y + font * 2.2, 'GATE', GOLD, font);
    }
    if (unit > 195) label(ctx, earth.x + unit * 0.2, earth.y - unit * 0.68, '•  12 H STEPS', ICE, font);
  }
  const scaleWidth = Math.min(370, side ? 0.37 * width : width * 0.86);
  ctx.translate(side ? unit * 0.16 + scaleWidth / 2 : 0, side ? font : height / 2 - 15);
  arrivalScale(ctx, flight, plan, scaleWidth, font);
  ctx.restore();
  return { earth, moon: lunar, centerY };
}
