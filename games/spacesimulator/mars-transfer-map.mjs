import { chartContext } from './orbit-map.mjs';
import { ALERT, GOLD, ICE, MINT, label, ring, shipMarker, stroke, transferScale } from './transfer-chart.mjs';
import { DAY, marsTransferNode, marsTransferTrim } from './mars-transfer.mjs';

const RUST = '#ffae86', TAU = Math.PI * 2;

function gauge(ctx, flight, plan, width, font, tall) {
  const { duration, aim, corridor, periapsis, departureTime } = plan;
  const node = marsTransferNode(flight);
  const trimming = marsTransferTrim(flight);
  const target = flight.homebound ? 'EARTH' : 'MARS';
  const date = Math.round((departureTime + duration) / DAY);
  if (tall) label(ctx, 0, -font * 4.4, target + '  /  DAY ' + date, MINT, font * 1.15);
  if (node) {
    transferScale(ctx, 'LAUNCH WINDOW  ±1 DAY', width, font, { offset: flight.windowOffset, range: 10 });
  } else if (trimming) {
    transferScale(ctx, 'PASS  ' + (aim - corridor) + '–' + (aim + corridor) + ' KM', width, font,
      { offset: (periapsis - aim) / corridor, range: 10 });
  } else {
    const progress = flight.transferTime / duration;
    transferScale(ctx, 'COAST  ' + (duration * progress / DAY).toFixed(1) + ' / ' +
      Math.round(duration / DAY) + ' D', width, font, { progress });
  }
  const detail = node ? 'DAY ' + Math.round(departureTime / DAY) + '  ·  ' +
    (flight.windowOffset ? Math.abs(flight.windowOffset) + ' D ' + (flight.windowOffset < 0 ? 'EARLY' : 'LATE') : 'CENTERED') :
    trimming ? 'LOWER  ← A    D →  HIGHER' : 'SUN  ' + (plan.sunDistance / 1e6).toFixed(1) + ' MILLION KM';
  label(ctx, 0, font * 1.65, detail, ICE, font);
  if (tall) label(ctx, 0, font * 4, '◎  ' + target + ' AT ARRIVAL', GOLD, font);
}

/** Draw the flight path and return CSS coordinates for the magnified Three.js globes. */
export function drawMarsTransferMap(canvas, flight, view, plan) {
  const { ctx, centerY } = chartContext(canvas, view);
  const width = Math.max(1, 2 * Math.min(view.left, view.right));
  const height = Math.max(1, view.up + view.down);
  const side = width > height * 1.5;
  const panel = side ? Math.min(width * 0.39, 390) : 0;
  const room = Math.max(1, Math.min(width - panel, height - (side ? 0 : 70)));
  const radius = room * 0.395;
  const size = Math.max(0.5, Math.min(1.35, radius / 155));
  const font = Math.max(10, Math.round(12 * size));
  const center = { x: -panel / 2, y: side ? 0 : -Math.min(35, height * 0.25), radius: radius * 0.124 };
  const { homebound, transferTime, elapsed } = flight;
  const { earth, mars, target, path, duration, ship, ready } = plan;
  const scale = radius / Math.hypot(mars(0).x, mars(0).y);
  function project(p) {
    return { x: center.x + p.x * scale, y: center.y - p.y * scale };
  }
  const blue = { ...project(earth(transferTime)), radius: radius * 0.097 };
  const red = { ...project(mars(transferTime)), radius: radius * 0.083 };
  const ghost = project(target);
  const marker = project(ship);
  const node = marsTransferNode(flight);
  ctx.save();
  ctx.lineJoin = ctx.lineCap = 'round';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  for (const [body, color] of [[blue, ICE], [red, RUST]]) {
    const r = Math.hypot(body.x - center.x, body.y - center.y);
    ring(ctx, center, r, color + '64', 1);
    ctx.beginPath();
    for (let i = 0; i < 36; i++) {
      const x = Math.cos(i * TAU / 36), y = Math.sin(i * TAU / 36);
      const tick = (i % 3 ? 3 : 7) * size;
      ctx.moveTo(center.x + r * x, center.y + r * y);
      ctx.lineTo(center.x + (r + tick) * x, center.y + (r + tick) * y);
    }
    stroke(ctx, color + '70');
  }
  function trace(at, start, end, color, weight, dash) {
    ctx.beginPath();
    for (let i = 0; i <= 108; i++) {
      const p = project(at(start + (end - start) * i / 108));
      ctx.lineTo(p.x, p.y);
    }
    stroke(ctx, color, weight, dash);
  }
  const ink = ready ? MINT : ALERT;
  trace(homebound ? earth : mars, transferTime, duration, GOLD + 'aa', 1.5, [2, 6]);
  ctx.shadowBlur = 9;
  ctx.shadowColor = ink + 'b0';
  if (transferTime) trace(path, 0, transferTime, MINT + '88', 2.2 * size);
  trace(path, transferTime, duration, ink, 2.4 * size, [7, 5]);
  ctx.shadowBlur = 0;
  for (let t = 30 * DAY; t < duration; t += 30 * DAY) {
    ring(ctx, project(path(t)), 2.1 * size, ink, 1.3);
    ctx.fillStyle = '#061124';
    ctx.fill();
  }
  const goal = (homebound ? blue : red).radius;
  ring(ctx, ghost, goal, GOLD, 1.4);
  ring(ctx, ghost, goal + 5 * size, GOLD, 1.2, [3, 5]);
  ring(ctx, project(path(duration)), 3.2 * size, ink, 1.4);
  ctx.fillStyle = ink;
  ctx.fill();
  if (node) {
    const origin = homebound ? red : blue;
    ring(ctx, origin, origin.radius + size * (5 + 2 * Math.sin(elapsed * 3)), MINT, 1.7, [5, 4]);
  } else {
    shipMarker(ctx, marker, project(path(transferTime + 300)), size);
  }

  // At conjunction leave the globe visible and move its label to the other side.
  if (radius >= 74) {
    const occupied = [center, blue, red, ghost, marker];
    function caption(p, name, color, gap) {
      const w = name.length * font * 0.32;
      for (const direction of [1, -1]) {
        const y = p.y + direction * (gap + font);
        if (Math.abs(y - center.y) + font / 2 > room / 2) continue;
        if (occupied.some(q => q !== p && Math.abs(p.x - q.x) < w + (q.radius || 10 * size) &&
          Math.abs(y - q.y) < font * 0.6 + (q.radius || 10 * size))) continue;
        label(ctx, p.x, y, name, color, font);
        occupied.push({ x: p.x, y, radius: w });
        break;
      }
    }
    caption(ghost, 'ARRIVAL', GOLD, goal + 6 * size);
    caption(blue, 'EARTH', ICE, blue.radius + 3 * size);
    caption(red, 'MARS', RUST, red.radius + 3 * size);
  }
  ctx.translate(side ? (width - panel) / 2 : 0, side ? 0 : height / 2 - 35);
  gauge(ctx, flight, plan, Math.min(350, (panel || width) * 0.85), font, side && height > font * 11);
  ctx.restore();
  return { earth: blue, mars: red, sun: center, centerY };
}
