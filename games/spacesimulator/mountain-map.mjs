import { BONUS, EARTH, SPINS, encounter, mounting, socketAngle } from './mountain.mjs';
import { chartContext } from './orbit-map.mjs';

const MINT = '#74ffe0', ICE = '#91cdff', GOLD = '#ffcb54', RED = '#ff7967';
const TAU = Math.PI * 2;

function sight(ctx, x, y, radius, color, weight, dash = []) {
  ctx.beginPath();
  ctx.arc(x, y, radius, 0, TAU);
  ctx.strokeStyle = color;
  ctx.lineWidth = weight;
  ctx.setLineDash(dash);
  ctx.stroke();
  ctx.setLineDash([]);
}

function arrow(ctx, from, to, size, color) {
  ctx.beginPath();
  ctx.moveTo(from, 0);
  ctx.lineTo(to, 0);
  ctx.moveTo(to + size, -size);
  ctx.lineTo(to, 0);
  ctx.lineTo(to + size, size);
  ctx.lineWidth = Math.max(2, size * 0.4);
  ctx.strokeStyle = color;
  ctx.stroke();
}

// The arrows show the reaction force, opposite each bell's exhaust.
function sockets(ctx, flight, rock, anchors, size) {
  const { q, e, socket, firingQ, firingE } = flight;
  const placing = mounting(flight);
  const number = Math.max(8, 12 * size);
  const radius = Math.max(6, number * 0.85);
  ctx.font = 'bold ' + number + 'px monospace';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  anchors.forEach((distance, i) => {
    const key = i === q ? 'Q' : i === e ? 'E' : null;
    const selected = placing && i === socket;
    if (!placing && !key) return;
    const firing = key === 'Q' ? firingQ : firingE;
    const color = key === 'Q' ? MINT : key === 'E' ? ICE : selected ? GOLD : '#c9e3fa';
    const angle = -flight.angle - socketAngle(i);
    const reach = rock.radius * distance;
    const label = key ? reach - radius * 1.2 : reach + radius * 0.8;
    ctx.save();
    ctx.translate(rock.x, rock.y);
    ctx.rotate(angle);
    if (key || selected) {
      ctx.globalAlpha = firing || selected ? 1 : 0.75;
      const tip = Math.max(rock.radius * 0.16, label - rock.radius * (firing ? 0.62 : 0.48));
      if (label - radius > tip) arrow(ctx, label - radius, tip, Math.max(3, 7 * size), color);
      ctx.globalAlpha = 1;
    }
    ctx.translate(label, 0);
    ctx.rotate(-angle);
    sight(ctx, 0, 0, radius, color, key || selected ? 2 : 1);
    ctx.fillStyle = key || selected ? color : '#071623e0';
    ctx.fill();
    ctx.fillStyle = key || selected ? '#061532' : color;
    ctx.fillText(key ?? i + 1, 0, 0.5);
    if (selected) sight(ctx, 0, 0, radius + 4, GOLD, 2, [4, 3]);
    ctx.restore();
  });
}

function forecastPlot(ctx, flight, earth, size) {
  const { point, hit } = encounter(flight);
  const origin = SPINS[flight.spin];
  const scale = earth.radius / EARTH;
  ctx.save();
  ctx.translate(earth.x, earth.y);
  sight(ctx, 0, 0, earth.radius, '#9de3ffb0', 1);
  ctx.strokeStyle = '#b7e5ff94';
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let i = 0; i < 72; i++) {
    const angle = i * TAU / 72;
    const ray = r => [r * Math.cos(angle), r * Math.sin(angle)];
    ctx.moveTo(...ray(earth.radius + 3));
    ctx.lineTo(...ray(earth.radius + (i % 6 ? 6 : 12) * size));
  }
  ctx.stroke();
  const bx = BONUS.x * scale, by = -BONUS.y * scale;
  const ring = BONUS.radius * scale;
  ctx.shadowColor = GOLD;
  ctx.shadowBlur = 10;
  sight(ctx, bx, by, ring, GOLD, 2.5);
  sight(ctx, bx, by, ring + 4, GOLD, 1, [3, 4]);
  ctx.shadowBlur = 4;
  ctx.shadowColor = '#020b1a';
  const x = point.x * scale, y = -point.y * scale;
  const ox = origin.x * scale, oy = -origin.y * scale;
  const span = Math.hypot(x - ox, y - oy);
  const cross = 11 * size;
  if (span > cross) {
    ctx.strokeStyle = MINT;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.setLineDash([6, 4]);
    ctx.moveTo(ox, oy);
    ctx.lineTo(x, y);
    ctx.stroke();
    ctx.setLineDash([]);
  }
  ctx.strokeStyle = RED;
  ctx.lineWidth = 3;
  ctx.beginPath();
  for (const sign of [-1, 1]) {
    ctx.moveTo(ox - cross, oy - sign * cross);
    ctx.lineTo(ox + cross, oy + sign * cross);
  }
  ctx.stroke();
  sight(ctx, x, y, cross * 1.6, hit ? '#ffe4d5' : MINT, 2);
  if (span > cross) {
    ctx.beginPath();
    ctx.moveTo(x - cross, y);
    ctx.lineTo(x + cross, y);
    ctx.moveTo(x, y + cross);
    ctx.lineTo(x, y - cross);
    ctx.stroke();
  }
  ctx.restore();
}

/** Register the rock and the forecast globe with their Three.js counterparts in CSS pixels. */
export function drawMountainMap(canvas, flight, view, anchors) {
  const { ctx, width, centerY } = chartContext(canvas, view);
  const height = Math.max(1, view.up + view.down);
  const stack = width < height;
  const cell = stack ? Math.min(width, height / 2) : Math.min(width / 2, height);
  const gap = Math.min(cell * 0.58, (stack ? height : width) / 4);
  const rock = { x: stack ? 0 : -gap, y: stack ? -gap : 0, radius: cell * 0.305 };
  const earth = { x: -rock.x, y: -rock.y, radius: cell * 0.30 };
  const size = Math.max(0.52, Math.min(1.3, cell / 340));
  ctx.save();
  ctx.lineCap = 'round';
  ctx.shadowColor = '#020c1f';
  ctx.shadowBlur = 5;
  sockets(ctx, flight, rock, anchors, size);
  forecastPlot(ctx, flight, earth, size);
  ctx.restore();
  return { rock, earth, centerY };
}
