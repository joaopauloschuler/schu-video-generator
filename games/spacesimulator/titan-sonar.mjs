import { chartContext } from './orbit-map.mjs';
import { GOLD, ICE, MINT, label, ring, stroke } from './transfer-chart.mjs';
import { TITAN_SONAR_RANGE, titanSubTarget } from './titan-sub.mjs';
import { titanDepth } from './titan-world.mjs';

// Cache a depth raster per pulse. Each echo arrives when the spherical
// wave reaches that cell, even in a trough between two illuminated ridges.
function soundings() {
  const size = 100, step = 2 * TITAN_SONAR_RANGE / size;
  const scan = document.createElement('canvas');
  scan.width = scan.height = size;
  const ctx = scan.getContext('2d');
  const pixels = ctx.createImageData(size, size);
  const reach = new Float32Array(size * size);
  let key, radius;
  return (f, r) => {
    const next = [f.titanSeed, f.subPingX, f.subPingY, f.subPingDepth].join(',');
    if (key !== next) {
      key = next;
      radius = -1;
      for (let i = 0; i < reach.length; i++) {
        const x = (i % size + .5) * step - TITAN_SONAR_RANGE;
        const y = TITAN_SONAR_RANGE - (Math.floor(i / size) + .5) * step;
        const depth = titanDepth(f.subPingX + x, f.subPingY + y, f.titanSeed);
        reach[i] = Math.hypot(x, y, depth - f.subPingDepth);
        const band = Math.max(0, Math.min(1, (190 - depth) / 70));
        pixels.data[4 * i] = 15 + band ** 2 * 160;
        pixels.data[4 * i + 1] = 42 + band * 210;
        pixels.data[4 * i + 2] = 85 + band * 110;
      }
    }
    if (radius !== r) {
      for (let i = 0; i < reach.length; i++) pixels.data[4 * i + 3] = reach[i] < r ? 128 : 0;
      ctx.putImageData(pixels, 0, 0);
      radius = r;
    }
    return scan;
  };
}

// North-up plan view. Sweep and markers use the same metre scale, including
// the dock and the capture radius at each end of the survey line.
function draw(canvas, f, view, wave, scan) {
  const { ctx } = chartContext(canvas, view);
  const { target, home, first, second, line, range } = titanSubTarget(f);
  const h = view.up + view.down, w = 2 * Math.min(view.left, view.right);
  const r = Math.min(108, w * 0.18, h * 0.32);
  if (r < 31) return;
  const scale = r * 0.81 / Math.max(165, range);
  const center = { x: 0, y: 0 };
  const plot = p => ({ x: (p.x - f.subX) * scale, y: (f.subY - p.y) * scale });
  ctx.save();
  ctx.translate(-view.left + r + 2, -h / 2 + r + 2);
  ring(ctx, center, r, '#74ffe08a', 1);
  ctx.fillStyle = '#041728da';
  ctx.fill();
  ctx.clip();
  if (f.subPing) {
    const ping = plot({ x: f.subPingX, y: f.subPingY });
    const half = TITAN_SONAR_RANGE * scale;
    ctx.drawImage(scan(f, wave?.radius ?? TITAN_SONAR_RANGE), ping.x - half, ping.y - half, half * 2, half * 2);
  }
  for (const radius of [0.33, 0.66]) ring(ctx, center, radius * r, '#76c0b763', 1, [1, 4]);
  ctx.beginPath();
  ctx.moveTo(-r, 0); ctx.lineTo(r, 0);
  ctx.moveTo(0, -r); ctx.lineTo(0, r);
  stroke(ctx, '#9fd1d244');
  if (line) {
    const a = plot(first), b = plot(second);
    ctx.beginPath();
    ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y);
    stroke(ctx, '#ffcf8985', 1, [2, 4]);
    for (const [station, done] of [[first, f.subFirst], [second, f.subSecond]]) {
      const color = done ? MINT : station === target ? GOLD : '#daa862';
      ring(ctx, plot(station), Math.max(4, station.radius * scale), color, station === target ? 2 : 1);
      ctx.fillStyle = color + (done ? '9a' : '41');
      ctx.fill();
    }
  }
  const boat = plot(home);
  ctx.strokeStyle = ICE;
  ctx.lineWidth = 2;
  ctx.strokeRect(boat.x - 4, boat.y - 4, 8, 8);
  if (wave) ring(ctx, plot(wave), wave.radius * scale, MINT, 1.5);
  ring(ctx, center, 3, '#092335', 1.5);
  ctx.fillStyle = 'white';
  ctx.fill();
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  label(ctx, 0, 10 - r, 'N', MINT, 11);
  if (r > 55) label(ctx, 0, r - 12, Math.round(r / scale) + ' m', ICE, 10);
  ctx.restore();
}

export function createTitanSonar(canvas) {
  const scan = soundings();
  return (f, view, wave) => draw(canvas, f, view, wave, scan);
}
