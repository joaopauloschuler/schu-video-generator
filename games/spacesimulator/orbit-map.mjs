import { HIGH } from './rescue.mjs';

const TAU = 2 * Math.PI;
const MINT = '#74ffe0';
const AMBER = '#ffb861';
const ICE = '#91cdff';
const BLUE = '#4f93ce';

function paintVehicle(ctx, craft, scale, size, target) {
  const x = craft.x * scale, y = -craft.y * scale;
  const color = target ? AMBER : MINT;
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(size, size);
  const glow = ctx.createRadialGradient(0, 0, 3, 0, 0, 34);
  glow.addColorStop(0, color + '88');
  glow.addColorStop(1, color + '00');
  ctx.fillStyle = glow;
  ctx.fillRect(-34, -34, 68, 68);
  ctx.rotate(Math.atan2(-craft.vy, craft.vx));
  ctx.fillStyle = color;
  ctx.strokeStyle = '#061122';
  ctx.lineWidth = 3;
  if (target) {
    ctx.beginPath();
    ctx.roundRect(-8, -5, 16, 10, 2);
    ctx.rect(-4, -15, 8, 8);
    ctx.rect(-4, 7, 8, 8);
    ctx.stroke();
    ctx.fill();
    ctx.fillStyle = '#673018';
    ctx.fillRect(1, -3, 4, 6);
  } else {
    ctx.beginPath();
    ctx.moveTo(15, 0);
    ctx.lineTo(-10, -9);
    ctx.lineTo(-5, 0);
    ctx.lineTo(-10, 9);
    ctx.closePath();
    ctx.stroke();
    ctx.fill();
  }
  ctx.restore();
}

/** A transparent chart, registered with the Three.js globe behind it. */
export function chartContext(canvas, view) {
  const { clientWidth: width, clientHeight: height } = canvas;
  const pixel = Math.min(devicePixelRatio, 2);
  if (canvas.width !== Math.round(width * pixel) || canvas.height !== Math.round(height * pixel)) {
    canvas.width = Math.round(width * pixel);
    canvas.height = Math.round(height * pixel);
  }
  const ctx = canvas.getContext('2d');
  const centerY = view.centerY + (view.down - view.up) / 2;
  ctx.setTransform(pixel, 0, 0, pixel, width * pixel / 2, centerY * pixel);
  ctx.clearRect(-width / 2, -centerY, width, height);
  return { ctx, width, height, centerY };
}

export function drawOrbitMap(canvas, state, view) {
  const { ctx, width, height, centerY } = chartContext(canvas, view);
  const room = Math.min(view.left, view.right, (view.up + view.down) / 2);
  const radius = Math.max(12, room - Math.min(24, room * 0.19));
  const scale = radius / HIGH;
  const size = Math.min(1.25, Math.max(0.52, radius / 138));
  const { ship, target, time, plan, path, intercept } = state;
  function stroke(color, weight = 1, dash = []) {
    ctx.lineWidth = weight;
    ctx.strokeStyle = color;
    ctx.setLineDash(dash);
    ctx.stroke();
  }
  function ring(r, color, weight = 1, dash = []) {
    ctx.beginPath();
    ctx.arc(0, 0, r, 0, TAU);
    stroke(color, weight, dash);
  }
  const halo = ctx.createRadialGradient(0, 0, 6371 * scale, 0, 0, 1.5 * radius);
  halo.addColorStop(0, '#2785ca36');
  halo.addColorStop(1, '#2785ca00');
  ctx.fillStyle = halo;
  ctx.fillRect(-width / 2, -centerY, width, height);
  ctx.beginPath();
  for (let i = 0; i < 120; i++) {
    const t = TAU * i / 120;
    const r = radius + (i % 10 ? 5 : 10) * size;
    ctx.moveTo((radius + 2) * Math.cos(t), (radius + 2) * Math.sin(t));
    ctx.lineTo(r * Math.cos(t), r * Math.sin(t));
  }
  stroke('#81b9de80');
  ring(radius, BLUE, 1.5);
  ring(plan.low * scale, BLUE, 1, [4, 4]);
  ctx.beginPath();
  const bearing = -Math.atan2(target.y, target.x);
  ctx.arc(0, 0, radius, bearing, bearing - state.targetTravel, true);
  stroke(AMBER + 'c0', 2, [3, 6]);
  function trajectory(from, to, color, dash) {
    ctx.beginPath();
    for (let i = 0; i <= 160; i++) {
      const point = path(from + (to - from) * i / 160);
      ctx.lineTo(point.x * scale, -point.y * scale);
    }
    stroke(color, 2.4 * size, dash);
  }
  trajectory(0, time, '#54ddc873');
  trajectory(time, plan.arrival, MINT, [7, 5]);
  // The colored portion of the inner orbit is the transfer arming window.
  if (time < plan.launch) {
    trajectory(state.windowStart, plan.launch, AMBER);
    const node = path(plan.launch);
    ctx.beginPath();
    ctx.arc(node.x * scale, -node.y * scale, 5 * size, 0, TAU);
    ctx.fillStyle = AMBER;
    ctx.fill();
  }
  ctx.save();
  ctx.translate(intercept.x * scale, -intercept.y * scale);
  ring(14 * size, ICE, 1.6);
  ring(19 * size, ICE, 1.5, [3 * size, 4 * size]);
  ctx.restore();
  paintVehicle(ctx, target, scale, size, true);
  paintVehicle(ctx, ship, scale, size, false);
  // Leader lines point outwards on a wide console and inwards on a phone.
  const roomy = width / 2 - radius > 125;
  function label(point, color, name, side, row) {
    const x = point.x * scale, y = -point.y * scale;
    const direction = roomy || Math.abs(x) < width / 2 - 106 ? side : -side;
    const y2 = Math.min(room - 9, Math.max(-room + 9, y + row * 24 * size));
    const x2 = x + direction * 34 * size;
    ctx.beginPath();
    ctx.moveTo(x + direction * 10 * size, y);
    ctx.lineTo(x2 - direction * 9 * size, y2);
    ctx.lineTo(x2, y2);
    stroke(color + 'aa');
    ctx.textAlign = direction === 1 ? 'left' : 'right';
    ctx.textBaseline = 'middle';
    ctx.font = 'bold ' + Math.max(10, Math.round(12 * size)) + 'px monospace';
    ctx.lineWidth = 4;
    ctx.strokeStyle = '#051324';
    ctx.fillStyle = color;
    ctx.strokeText(name, x2 + direction * 5, y2);
    ctx.fillText(name, x2 + direction * 5, y2);
  }
  label(target, AMBER, 'LARK', target.x < 0 ? -1 : 1, -1);
  label(ship, MINT, 'YOU', ship.x < 0 ? -1 : 1, 1);
  const clear = point => Math.hypot(point.x - intercept.x, point.y - intercept.y) * scale > 100;
  if (roomy && radius > 110 && clear(ship) && clear(target)) {
    label(intercept, ICE, 'INTERCEPT', intercept.x < 0 ? -1 : 1, -1);
  }
  return { centerY, earthRadius: 6371 * scale };
}
