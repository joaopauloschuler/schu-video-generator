import { clamp } from './departure.mjs';
import { subPosition } from './europa-ocean.mjs';
import { titanDepth } from './titan-world.mjs';

// Keep north ahead, even when the sub is strafing. Sweep the entire boom,
// tipping it upward to clear the back of a steep ridge before shortening it.
function chase(f, range) {
  const maxTilt = Math.asin(clamp((f.subDepth - 1.6) / range, 0, 1));
  const tilt = 0.66 + 0.025 * f.subSink;
  for (const angle of [tilt, 1.13, 1.48, Math.PI / 2]) {
    const pitch = Math.min(maxTilt, angle);
    const dx = 0.28 * Math.cos(pitch), dy = -0.96 * Math.cos(pitch);
    for (let i = 1; i <= 24; i++) {
      const along = i / 24 * range;
      const x = f.subX + along * dx, y = f.subY + along * dy, depth = f.subDepth - along * Math.sin(pitch);
      if (titanDepth(x, y, f.titanSeed) < depth + 1.2) break;
      if (i === 24) return { x, y, depth };
    }
  }
  return { x: f.subX, y: f.subY, depth: Math.max(0.7, f.subDepth - range) };
}

export function titanSubCamera(f, view, width, height) {
  const focus = subPosition(f);
  const size = Math.max(1, Math.min(view.up + view.down, 2 * view.left, 2 * view.right));
  const focal = Math.max(height * 0.53, Math.min(width, height) * 0.69);
  const eye = chase(f, clamp(5.1 * focal / size + 0.8, 4.8, 14));
  return { eye, focus, focal, centerX: width / 2 + size * 0.035,
    centerY: view.centerY + (view.down - view.up) / 2 + size * 0.092,
    pitch: 0.69 + f.subSink * 0.04, yaw: f.subVx * 0.034 };
}
