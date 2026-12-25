export const GOLD = '#ffc66a', MINT = '#75ffe0', ICE = '#96d4ff', ALERT = '#ff8976';
const TAU = Math.PI * 2;

export function stroke(ctx, color, weight = 1, dash = []) {
  ctx.strokeStyle = color;
  ctx.lineWidth = weight;
  ctx.setLineDash(dash);
  ctx.stroke();
  ctx.setLineDash([]);
}

export function ring(ctx, point, radius, color, weight, dash) {
  ctx.beginPath();
  ctx.arc(point.x, point.y, radius, 0, TAU);
  stroke(ctx, color, weight, dash);
}

export function label(ctx, x, y, text, color, size) {
  ctx.font = 'bold ' + size + 'px monospace';
  ctx.lineWidth = 4;
  ctx.strokeStyle = '#061124';
  ctx.strokeText(text, x, y);
  ctx.fillStyle = color;
  ctx.fillText(text, x, y);
}

/** Draw a signed error in window widths, or the fraction of a coast completed. */
export function transferScale(ctx, title, width, font, { offset, progress, range = 5 }) {
  const planning = offset !== undefined;
  const aligned = !planning || Math.abs(offset) <= 1;
  label(ctx, 0, -font * 1.65, title, planning ? GOLD : ICE, font);
  const unit = width / (2 * range);
  const color = aligned ? MINT : ALERT;
  ctx.fillStyle = '#83b9e66e';
  ctx.fillRect(-width / 2, 0, width, 1);
  ctx.beginPath();
  for (let i = -10; i <= 10; i++) {
    const x = width * i / 20, height = i % 2 ? 2 : 5;
    ctx.moveTo(x, -height);
    ctx.lineTo(x, height);
  }
  stroke(ctx, '#9ccaff9a');
  const x = planning ? unit * Math.max(-range, Math.min(range, offset)) : width * (progress - 0.5);
  ctx.fillStyle = planning ? GOLD + '44' : MINT;
  if (planning) {
    ctx.fillRect(-unit, -6, 2 * unit, 12);
    ctx.strokeStyle = GOLD;
    ctx.lineWidth = 1.2;
    ctx.strokeRect(-unit, -6, 2 * unit, 12);
  } else ctx.fillRect(-width / 2, -1, width * progress, 2);
  ctx.beginPath();
  ctx.moveTo(x, -8);
  ctx.lineTo(x + 5, 0);
  ctx.lineTo(x, 8);
  ctx.lineTo(x - 5, 0);
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.fill();
  stroke(ctx, '#061124', 1.6);
}

export function shipMarker(ctx, ship, next, size) {
  ctx.save();
  ctx.translate(ship.x, ship.y);
  ctx.rotate(Math.atan2(next.y - ship.y, next.x - ship.x));
  ctx.scale(size, size);
  ctx.beginPath();
  ctx.moveTo(12, 0);
  ctx.lineTo(-8, -7);
  ctx.lineTo(-4, 0);
  ctx.lineTo(-8, 7);
  ctx.closePath();
  stroke(ctx, '#061020', 4);
  ctx.fillStyle = MINT;
  ctx.fill();
  ctx.restore();
}
