import { clamp } from './departure.mjs';
import { titanHeight } from './titan-world.mjs';

const rad = Math.PI / 180;
function smooth(value) {
  const t = clamp(value, 0, 1);
  return t*t*(3 - 2*t);
}

// Reflection of the wing about the centreline also reverses its root hinge.
export function titanWingAngles(spread, side) {
  const fold = 1 - spread;
  return { root: side*(.06 + 1.28*fold), tip: .08 - 2.98*fold };
}

/** Both directions of the transformation use sea clearance, including on a replay seek. */
export function titanChase(f, air, view, width, height) {
  const spread = smooth((f.altitude - 2) / 12);
  const breakout = smooth((f.altitude - air.top + 360) / 580);
  const heading = f.heading * rad;
  const bank = spread ? f.bank * rad * spread : 0;
  const pitch = spread ? f.pitch * rad * smooth((f.altitude - 2) / 28) : 0;
  const yaw = heading - 0.13 - 0.22 * (1 - spread) - 0.24 * bank;
  const room = Math.max(1, view.up + view.down);
  const across = Math.max(1, Math.min(width, 2*view.left, 2*view.right));
  const focal = Math.max(height * .53, Math.min(.89 * height, 1.06 * room));
  const centerY = view.centerY - view.up + room * (.66 + .057 * breakout);
  const shoulder = Math.min(.62 * across, room * (1.11 - .61 * Math.abs(bank)));
  const range = 3 + (12 + 6 * spread) * focal / shoulder;
  let tilt = (.255 + .105 * (1 - spread) - .148 * breakout) * room / focal - .46 * pitch;
  const direction = { x: -Math.sin(yaw), y: -Math.cos(yaw) };
  // Raise the boom beside a cliff or during a steep climb near the sea.
  const focus = f.altitude + 1.35;
  let rise = Math.sin(tilt) * range;
  for (let i = 1; i <= 8; i++) {
    const d = Math.cos(tilt) * range * i / 8;
    const floor = Math.max(0, titanHeight(f.x + direction.x * d, f.y + direction.y * d, f.titanSeed));
    rise = Math.max(rise, (floor + 1 - focus) * 8 / i);
  }
  tilt = Math.asin(Math.min(.998, rise / range));
  const back = Math.cos(tilt) * range;
  const eye = { x: f.x + direction.x * back, y: f.y + direction.y * back, altitude: focus + range * Math.sin(tilt) };
  return { eye, tilt, yaw, bank, pitch, spread, breakout, heading, focal, centerY };
}
