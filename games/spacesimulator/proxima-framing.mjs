import { starShift } from './proxima-motion.mjs';
import { PROXIMA_TRANSFER_STAGES } from './proxima-transfer.mjs';

/** The camera looks down −Z. Aberrate the whole sphere, including its faint background.
 * Use the frequency ratio for a visible RGB tint, with compressed brightness for the HUD. */
export function shiftSky(beta, rest, apparent, colors, tinted) {
  for (let i = 0, j = 0; i < rest.length; i += 3, j += 4) {
    const { cosine, doppler } = starShift(beta, -rest[i + 2]);
    apparent[i] = rest[i] / doppler;
    apparent[i + 1] = rest[i + 1] / doppler;
    apparent[i + 2] = -cosine;
    if (!colors) continue;
    tinted[j] = colors[j] / doppler;
    tinted[j + 1] = colors[j + 1];
    tinted[j + 2] = colors[j + 2] * doppler;
    tinted[j + 3] = colors[j + 3] * (0.65 + 0.35 * doppler);
  }
}

/** Indexed by installation order. The drive mates from the stern. */
export function modulePose(f, index) {
  const active = PROXIMA_TRANSFER_STAGES.indexOf(f.stage);
  const moving = active === index;
  return { visible: index <= active, moving,
    x: moving ? f.trimX : 0, z: moving ? -f.trimY : 0,
    y: moving ? f.collarGap * (index ? 1 : -1) : 0,
    roll: moving ? f.collarRoll * Math.PI / 12 : 0 };
}

/** CSS pixels about the centre of the clear area. Keep the suit and its target
 * in frame even if the pilot swings out to the opposite end of the tether. */
export function crossingFrame(view, f, p) {
  const width = Math.max(1, 2 * Math.min(view.left, view.right));
  const height = Math.max(1, view.up + view.down);
  const size = Math.min(width, height);
  const span = Math.min(width, height * 1.8);
  const frame = { width, height, size, span, font: Math.max(10, Math.min(15, size / 25)) };
  if (p.module) {
    const wide = width > height * 1.38;
    const r = Math.min(132, size * (wide ? .325 : .225));
    frame.collar = { x: wide ? span * .298 : width * .46 - r, y: wide ? 0 : height * .465 - r, r };
    frame.ship = { x: wide ? -span * .21 : -width * .05, y: wide ? 0 : -height * .14,
      length: Math.min(width * (wide ? .51 : .88), height * (wide ? .96 : .72)) };
  } else if (p.tether) {
    const ppm = Math.min(width / (Math.abs(f.trimX - p.targetX) + 3.2),
      height / (Math.abs(f.trimY - p.targetY) + 3.8), size / 6.6);
    const x = (p.targetX - f.trimX) * ppm / 2, y = (f.trimY - p.targetY) * ppm / 2;
    frame.walk = { ppm, x, y, originX: x - p.targetX * ppm, originY: y + p.targetY * ppm };
  } else if (p.band !== undefined) {
    const step = Math.min(width / 5.7, height / 3.95, 128);
    const cell = (x, y) => ({ x: step * x, y: -step * y });
    frame.grid = { step, shield: cell(f.trimX, f.trimY), dust: cell(p.targetX, p.targetY) };
  }
  return frame;
}
