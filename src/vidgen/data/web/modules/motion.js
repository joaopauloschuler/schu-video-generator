// vidgen/motion: the small functions a `web` scene's page moves things with. Part of
// schu-video-generator (MIT licence); imported by a page as "vidgen/motion". Plain JavaScript: no
// three.js, no DOM.
//
// ARGUMENT ORDER: the range first, the value last, as in GLSL and vidgen/music-time:
// ramp(from, to, t), never ramp(t, from, to).

import {clamp, mix, rng, hash, smoothstep, smootherstep} from "vidgen/music-time";

export {clamp, mix, rng, hash};

/** 0 at a, 1 at b, a straight line between, held outside. a > b falls instead; a === b is a step at a. */
export const ramp = (a, b, x) => (a === b ? (x < a ? 0 : 1) : clamp((x - a) / (b - a)));
/** ramp with a soft start and stop (cubic). */
export const smooth = (a, b, x) => smoothstep(0, 1, ramp(a, b, x));
/** ramp with a softer start and stop (quintic: no jump in acceleration). */
export const smoother = (a, b, x) => clamp(smootherstep(ramp(a, b, x)));
/** Something appearing: 0 up to u = 0, a little too large (about 1.1 near u = 0.6), 1 from u = 1. */
export const pop = (u) => (u <= 0 ? 0 : u >= 1 ? 1 : 1 + 2.7 * (u - 1) ** 3 + 1.7 * (u - 1) ** 2);
/** Up and down again: 0 at a, 1 halfway, 0 at b (half a sine), 0 outside. */
export const hump = (a, b, x) => { const u = ramp(a, b, x); return u > 0 && u < 1 ? Math.sin(Math.PI * u) : 0; };

/** A function of x through every one of `points` ([[x, y], ...], x increasing): smooth, and never
 * beyond the two points it is between (monotone cubic); the first and last y are held outside. */
export function curve(points) {
  const fail = (what) => new Error(`vidgen/motion: curve(${JSON.stringify(points)}): ${what}`);
  if (!Array.isArray(points) || !points.length || !points.every((p) => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite))) throw fail("give one or more [x, y] pairs of numbers");
  const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]), last = xs.length - 1;
  const unsorted = xs.findIndex((x, i) => i > 0 && x <= xs[i - 1]);
  if (unsorted > 0) throw fail(`x must increase, but ${xs[unsorted]} comes after ${xs[unsorted - 1]}`);
  const rise = xs.slice(1).map((x, i) => (ys[i + 1] - ys[i]) / (x - xs[i]));
  // the slope at a point: the harmonic mean of its two sides, 0 where they turn round
  const slope = xs.map((_, i) => (i === 0 ? rise[0] : i === last ? rise[last - 1] : rise[i - 1] * rise[i] > 0 ? 2 / (1 / rise[i - 1] + 1 / rise[i]) : 0));
  return (x) => {
    if (x <= xs[0]) return ys[0];
    if (x >= xs[last]) return ys[last];
    let i = 0;
    while (x > xs[i + 1]) i++;
    const h = xs[i + 1] - xs[i], u = (x - xs[i]) / h, v = 1 - u;
    const y = ys[i] * (1 + 2 * u) * v * v + ys[i + 1] * (1 + 2 * v) * u * u + h * u * v * (slope[i] * v - slope[i + 1] * u);
    // rounding may leave y just outside, and a canvas ignores a globalAlpha of 1.0000000000000002
    return clamp(y, Math.min(ys[i], ys[i + 1]), Math.max(ys[i], ys[i + 1]));
  };
}
