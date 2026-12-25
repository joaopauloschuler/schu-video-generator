import { clamp } from './departure.mjs';
import { BERTH, BORE, CAVE_DEPTH, CAVE_END, CAVE_START, VENT, oceanContact, separation, subPosition } from './europa-ocean.mjs';
import { armTarget } from './europa-sub.mjs';

function ease(x, start, end) {
  const t = clamp((x - start) / (end - start), 0, 1);
  return t * t * (3 - 2 * t);
}

// Positive angles look east of north and down from horizontal. The lights
// swivel independently of the pressure hull, especially on the steep ascent.
function bearing(f) {
  const back = f.stage === 'subBack';
  const goal = back ? BORE : BERTH;
  const clear = back ? ease(CAVE_START - f.subY, 1, 21) : ease(f.subY - CAVE_END, 1, 21);
  const ahead = (goal.y - f.subY) * (back ? -1 : 1);
  const yaw = (back ? Math.PI : 0) + clear *
    Math.atan2((goal.x - f.subX) * (back ? -1 : 1), Math.max(4, ahead));
  const down = CAVE_DEPTH - f.subDepth + clear * (goal.depth - CAVE_DEPTH);
  const level = Math.max(8, Math.hypot(goal.x - f.subX, ahead));
  const pitch = Math.atan2(down, 32 + clear * (level - 32));
  return { yaw, pitch };
}

// Sweep the boom from the hull outwards. Slide it along the ice ceiling,
// and orbit to the closest free side if the stern is against a cave wall.
function chaseEye(seed, hull, yaw, pitch, range) {
  let best = 0, eye;
  const limit = Math.asin(clamp((hull.depth - 0.65) / range, 0, 1));
  for (const [turn, tilt] of [[0, 0], [0, -0.55], [0, 0.75], [0.8, 0], [-0.8, 0],
    [1.55, 0], [-1.55, 0], [0, 1.35], [0, -1.35], [Math.PI, 0]]) {
    const angle = clamp(pitch + tilt, -1.32, limit);
    const x = Math.sin(yaw + turn) * Math.cos(angle), y = Math.cos(yaw + turn) * Math.cos(angle);
    const depth = Math.sin(angle);
    const steps = Math.ceil(range / 0.32);
    for (let i = 1; i <= steps; i++) {
      const t = range * i / steps;
      const p = { x: hull.x - x * t, y: hull.y - y * t, depth: hull.depth - depth * t };
      if (oceanContact(seed, p.x, p.y, p.depth, 0.57)) break;
      if (t > best) {
        best = t;
        eye = p;
      }
    }
    if (best >= range * 0.85) return eye;
  }
  return eye;
}

/** All positions in ocean coordinates. The same snapshot always gets the same framing. */
export function subCamera(f, view, width, height) {
  const w = Math.max(1, 2 * Math.min(view.left, view.right));
  const h = Math.max(1, view.up + view.down);
  const size = Math.max(1, Math.min(w, h));
  const centerY = view.centerY + (view.down - view.up) / 2;
  const focal = Math.max(0.52 * height, 0.68 * Math.min(height, width));
  const hull = subPosition(f);
  if (f.stage === 'subArm') {
    const tip = armTarget(f);
    const wide = ease(tip.distance, 0.48, 4.7);
    const focus = { x: (tip.x + VENT.x) / 2, y: (tip.y + VENT.y) / 2,
      depth: (tip.depth + VENT.depth) / 2 - 0.5 };
    const range = (2.9 + tip.distance + 1.6 * wide) * focal / size + 0.6;
    const eye = { x: focus.x + 0.62 * range, y: focus.y - 0.62 * range, depth: focus.depth - 0.48 * range };
    return { eye, focus, focal, centerY, centerX: width / 2, yaw: 0, pitch: 0.32 };
  }
  const { yaw, pitch } = bearing(f);
  const near = 1 - ease(separation(hull, f.stage === 'subBack' ? BORE : VENT), 6, 25);
  const range = Math.max(4.2, Math.min(12, 4.65 * focal / size + 1));
  const boom = 0.35 + pitch * 0.53 + Math.min(0, pitch) * 0.5;
  const eye = chaseEye(f.subSeed, hull, yaw - 0.29 - near * 0.36, boom, range);
  // A low ceiling and a raised boom can leave little room above the vehicle.
  const rising = ease(-pitch, 0.1, 0.88);
  return { eye, focus: hull, focal, yaw, pitch, centerX: width / 2 - 0.07 * size,
    centerY: centerY + (0.105 + 0.08 * rising) * size };
}
