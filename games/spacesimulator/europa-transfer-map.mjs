import { chartContext } from './orbit-map.mjs';
import { ALERT, GOLD, ICE, MINT, label, ring, shipMarker, stroke, transferScale } from './transfer-chart.mjs';
import { DAY } from './europa-transfer.mjs';

function trace(ctx, path, color, weight, dash, start = 0, end = 1) {
  ctx.beginPath();
  for (let i = 0; i <= 80; i++) {
    const p = path(start + (end - start) * i / 80);
    ctx.lineTo(p.x, p.y);
  }
  stroke(ctx, color, weight, dash);
}

function passMap(ctx, flight, plan, { x, y, w, h, font, scale }) {
  const { offset, body, ready, timed, angle } = plan;
  const radius = h * 0.21;
  const center = { x, y: y + h * 0.135, radius };
  const reverse = flight.homebound && timed ? -1 : 1;
  const color = ready ? MINT : ALERT;
  // Magnify altitude. Preserve the angle between the two asymptotes.
  const path = error => t => {
    const u = (t - 0.5) * w * 0.88;
    const rise = (Math.hypot(u, radius) - radius) * Math.tan((angle ?? 0.65) / 2);
    return { x: x + reverse * u, y: y - h * (0.25 + 0.032 * error) + rise };
  };
  const target = path(0), arc = path(offset);
  for (const factor of [1.15, 1.26]) ring(ctx, center, radius * factor, ICE + '60', 1, [2, 6]);
  trace(ctx, target, GOLD + '25', 0.064 * h);
  trace(ctx, target, GOLD, 1.25, [4, 6]);
  const progress = timed ? 0.04 + 0.45 * plan.approach : 0.07;
  ctx.shadowBlur = 9;
  ctx.shadowColor = color;
  trace(ctx, arc, color, 2.3 * scale, [], 0, 0.5);
  trace(ctx, arc, color, 2 * scale, [6, 5], 0.5);
  ctx.shadowBlur = 0;
  ring(ctx, target(0.5), 6 * scale, GOLD, 1.6);
  ring(ctx, arc(0.5), 3 * scale, color, 2);
  shipMarker(ctx, arc(progress), arc(progress + 0.01), scale);
  const name = body.toUpperCase();
  if (h >= 110) label(ctx, x, y + 0.427 * h, name, ICE, font);
  return { [body]: center };
}

function routeMap(ctx, flight, plan, { x, y, w, h, scale, font }) {
  const { homebound } = flight;
  const { route, duration, progress = 0 } = plan;
  const from = plan.from ?? (homebound ? 'europa' : 'ganymede');
  const to = plan.to ?? (homebound ? 'ganymede' : 'europa');
  const radius = Math.min(h * 0.088, w * 0.065);
  const origin = { x: x - w * 0.365, y, radius };
  const goal = { x: x + w * 0.365, y, radius };
  const center = { x, y: y + 0.11 * h, radius: 0.14 * h };
  const path = height => t => ({
    x: origin.x + t * (goal.x - origin.x), y: y - 4 * t * (1 - t) * h * height,
  });
  const plot = { [from]: origin, [to]: goal };
  const ink = route?.wear > 12 ? ALERT : MINT;
  const heights = [0.07, 0.21, 0.38];
  if (route) {
    plot.jupiter = center;
    // The bright inner bands surround Jupiter's magnetic equator.
    for (let i = 1; i <= 6; i++) {
      const r = (0.15 + i * 0.036) * h;
      ring(ctx, center, r, i < 4 ? ALERT + '37' : GOLD + '1c', h * 0.04);
      ring(ctx, center, r, i < 4 ? ALERT + '8a' : GOLD + '5c', 1, [3, 5]);
    }
    for (const height of heights) trace(ctx, path(height), ICE + '85', 1, [3, 5]);
    if (h >= 122) label(ctx, x, y + 0.41 * h, 'JUPITER', GOLD, font);
  }
  const arc = path(route ? heights[plan.choice] : 0.25);
  if (duration) trace(ctx, arc, ink + '99', 3 * scale, [], 0, progress);
  trace(ctx, arc, ink, 2.5 * scale, [8, 5], progress);
  ring(ctx, goal, radius + 5 * scale, GOLD, 1.5);
  shipMarker(ctx, arc(progress), arc(progress + 0.01), scale);
  for (const [body, point] of [[from, origin], [to, goal]]) {
    label(ctx, point.x, y + radius + font * 1.45, body.toUpperCase(), ICE, font);
  }
  return plot;
}

function gauge(ctx, flight, plan, width, font, tall) {
  const { route, progress, duration, aim, step, offset, timed } = plan;
  let title, detail, settings;
  if (duration) {
    title = 'GUIDED COAST  ·  ' + Math.floor(100 * progress) + '%';
    detail = 'MISSION DAY ' + Math.floor(flight.missionTime / DAY);
    settings = { progress };
  } else if (route) {
    title = route.name.toUpperCase() + '  ·  ' + route.hours + ' H';
    detail = 'A  FUEL    /    HULL  D';
    settings = { progress: plan.choice / 2 };
  } else {
    title = 'PASS  ' + (aim - step) + '–' + (aim + step) + ' KM';
    detail = timed && flight.lockStarted ? 'LOCK  ' + plan.secondsLeft.toFixed(1) + ' S' : 'A  LOWER    /    RAISE  D';
    settings = { offset };
  }
  if (tall) {
    const mode = route ? 'RADIATION BELTS' : timed ? flight.homebound ? 'GRAVITY BOOST' : 'GRAVITY BRAKE' :
      duration ? 'FLIGHT PLAN' : flight.homebound ? 'EARTH ENTRY' : 'GRAVITY ASSIST';
    label(ctx, 0, -font * 4.1, mode, MINT, font * 1.1);
    label(ctx, 0, font * 4.1, 'SCHEMATIC', ICE, font * 0.9);
  }
  transferScale(ctx, title, width, font, settings);
  label(ctx, 0, font * 1.75, detail, ICE, font);
}

/** Draw the guidance overlay and locate the matching globes in CSS pixels. */
export function drawEuropaTransferMap(canvas, flight, view, plan) {
  const { ctx } = chartContext(canvas, view);
  const width = Math.max(1, 2 * Math.min(view.left, view.right));
  const height = Math.max(1, view.up + view.down);
  const side = width > 1.55 * height;
  const panel = side ? Math.min(width * 0.36, 380) : 0;
  const footer = side ? 0 : Math.min(height * 0.4, 80);
  const w = Math.max(1, Math.min(width - panel, (height - footer) * 2.35));
  const h = Math.max(1, Math.min(height - footer, w * 0.85));
  const scale = Math.max(0.6, Math.min(1.35, w / 420));
  const font = Math.max(10, Math.round(12 * scale));
  const frame = { x: -panel / 2, y: -footer / 2, w, h, font, scale };
  ctx.save();
  ctx.lineJoin = ctx.lineCap = 'round';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  const plot = (plan.body ? passMap : routeMap)(ctx, flight, plan, frame);
  ctx.translate(side ? (width - panel) / 2 : 0, side ? 0 : (height - footer) / 2);
  gauge(ctx, flight, plan, Math.min(336, (panel || width) * 0.85), font, side && height > font * 10);
  ctx.restore();
  return plot;
}
