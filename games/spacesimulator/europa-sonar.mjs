import { chartContext } from './orbit-map.mjs';
import { GOLD, ICE, MINT, label, ring, stroke } from './transfer-chart.mjs';
import {
  BORE, CAVE_DEPTH, CAVE_END, CAVE_LANES, CAVE_START, CHIMNEYS, VENT,
  seabedDepth, sonarMapped, subPosition, subTether,
} from './europa-ocean.mjs';
import { caveRing } from './europa-bathymetry.mjs';
import { subEcho } from './europa-sub.mjs';

const TAU = Math.PI * 2;
const violet = '#e49dff';

// Survey points retain all three coordinates. A ping high above a ridge can
// reveal the peaks while leaving the bottom of the trough unsounded.
function soundings(seed, cx, cy) {
  const traces = [];
  function trace(color, count, sample) {
    traces.push({ color, points: Array.from({ length: count }, (_, i) => sample(i)) });
  }
  for (const cross of [false, true]) {
    for (let j = -120; j <= 120; j += 6) {
      trace(cross ? '#56bcfb50' : '#72dcff83', 81, i => {
        const x = cx + (cross ? j : i * 3 - 120);
        const y = cy + (cross ? i * 3 - 120 : j);
        return { x, y, depth: seabedDepth(seed, x, y) };
      });
    }
  }
  for (const lane of CAVE_LANES) {
    for (let y = CAVE_START; y <= CAVE_END; y += 5) {
      const rim = y === CAVE_START || y === CAVE_END;
      trace(rim ? MINT : '#74ffe09f', 25, i => caveRing(seed, lane, y, TAU * i / 24));
    }
    for (let k = 0; k < 6; k++) trace('#74ffe072', 11, i => caveRing(seed, lane, CAVE_START + i * 4, TAU * k / 6));
  }
  for (const { x, y, depth } of CHIMNEYS) {
    const bottom = seabedDepth(seed, x, y);
    trace(GOLD, 9, i => ({ x, y, depth: depth + (bottom - depth) * i / 8 }));
  }
  return traces;
}

function bathymetricGrid(traces, pings, project) {
  const paths = new Map();
  for (const { color, points } of traces) {
    if (!paths.has(color)) paths.set(color, new Path2D());
    const path = paths.get(color);
    let drawing = false;
    for (const point of points) {
      if (!sonarMapped(pings, point.x, point.y, point.depth)) {
        drawing = false;
        continue;
      }
      const { x, y } = project(point);
      if (drawing) path.lineTo(x, y);
      else path.moveTo(x, y);
      drawing = true;
    }
  }
  return paths;
}

function plot(ctx, f, project, wave, size) {
  const dot = (p, r, color) => {
    ring(ctx, project(p), r, '#021530', 2.4);
    ctx.fillStyle = color;
    ctx.fill();
  };
  if (wave) {
    const { x, y } = project(wave);
    const r = wave.radius * size;
    ctx.beginPath();
    ctx.ellipse(x, y, r, r * 0.52, 0, 0, TAU);
    stroke(ctx, MINT, 1.3);
    ring(ctx, { x, y }, r, MINT + '69', 1, [2, 4]);
  }
  ctx.beginPath();
  for (const anchor of subTether(f).points) {
    const { x, y } = project(anchor);
    ctx.lineTo(x, y);
  }
  stroke(ctx, GOLD, 1.5);
  ring(ctx, project(BORE), 4, ICE, 1.7);
  if (f.subMapped) {
    ring(ctx, project(VENT), 6, GOLD, 1);
    dot(VENT, 3.5, GOLD);
  }
  const echo = subEcho(f);
  if (echo) {
    ring(ctx, project(echo), 7 + 1.2 * Math.sin(f.subTime * 4), violet, 1);
    dot(echo, 3.8, violet);
  }
  const sub = subPosition(f);
  ring(ctx, project(sub), 5, '#05223e', 2.5);
  dot(sub, 3.9, '#ffffff');
}

/** Oblique east/north/depth plot with the submerged side of the ridge cut away. */
export function createSonarMap(canvas) {
  let key, traces, survey, grid;
  return (f, view, pings, wave) => {
    const { ctx } = chartContext(canvas, view);
    if (f.stage === 'subArm') return;
    const h = view.up + view.down;
    const w = 2 * Math.min(view.left, view.right);
    const width = Math.min(290, w * (w > h * 1.35 ? 0.32 : 0.445), h * (w > h * 1.35 ? 1.24 : 0.58));
    if (width < 64) return;
    const height = width * 0.78;
    const cx = f.subX - Math.max(-40, Math.min(40, f.subX));
    const cy = f.subY - Math.max(-54, Math.min(54, f.subY - 50));
    const size = width / 207;
    const project = p => ({
      x: (0.8 * (p.x - cx) + 0.6 * (p.y - cy)) * size,
      y: (0.52 * (0.6 * (p.x - cx) - 0.8 * (p.y - cy)) + 0.78 * (p.depth - CAVE_DEPTH)) * size,
    });
    ctx.save();
    ctx.translate(-view.left + width / 2, (height - h) / 2);
    ctx.beginPath();
    ctx.roundRect(-width / 2, -height / 2, width, height, 10);
    ctx.fillStyle = '#031325c9';
    ctx.fill();
    stroke(ctx, '#63bbd25e', 1);
    ctx.clip();
    ctx.translate(0, 3);
    for (const r of [25, 50, 75, 100]) {
      ctx.beginPath();
      ctx.ellipse(0, 0, size * r, size * r * 0.52, 0, 0, TAU);
      stroke(ctx, '#4292bf56', 0.8, [2, 3]);
    }
    if (pings.length) {
      const x = 20 * Math.round(cx / 20), y = 20 * Math.round(cy / 20);
      const next = [f.subSeed, x, y].join(',');
      if (key !== next) {
        key = next;
        traces = soundings(f.subSeed, x, y);
        survey = undefined;
      }
      // Between pings the same paths survive many frames. Include the
      // pulse radius, projection and recorded origins so seeks also redraw.
      const state = [f.subPings, f.subPulse, cx, cy, size].join('|');
      if (survey !== state) {
        grid = bathymetricGrid(traces, pings, project);
        survey = state;
      }
      for (const [color, path] of grid) {
        ctx.strokeStyle = color;
        ctx.lineWidth = color === MINT || color === GOLD ? 1.4 : 0.73;
        ctx.stroke(path);
      }
    }
    plot(ctx, f, project, wave, size);
    if (width > 115) {
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      const font = width > 200 ? 12 : 10;
      const top = -height / 2 + 11;
      label(ctx, -width / 2 + 9, top, 'SONAR', MINT, font);
      ctx.textAlign = 'right';
      label(ctx, width / 2 - 9, top, 'N ↗', ICE, font);
      if (width > 190) {
        ctx.textAlign = 'left';
        label(ctx, -width / 2 + 9, height / 2 - 16, '25 m/div', ICE, 10);
        if (f.subEchoSeen) {
          ctx.textAlign = 'right';
          label(ctx, width / 2 - 9, height / 2 - 16, '● ECHO', violet, 10);
        }
      }
    }
    ctx.restore();
  };
}
