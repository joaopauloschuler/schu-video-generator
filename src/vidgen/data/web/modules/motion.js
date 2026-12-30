// vidgen/motion: the small functions a `web` scene's page moves things with. Part of
// schu-video-generator (MIT licence); imported by a page as "vidgen/motion". Plain JavaScript: no
// three.js, no DOM.
//
// ARGUMENT ORDER: the range first, the value last, as in GLSL and vidgen/music-time:
// ramp(from, to, t), never ramp(t, from, to).

import {clamp, mix, rng, hash, smoothstep, smootherstep} from "vidgen/music-time";
import {shown} from "vidgen/checks";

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

// wave (sin or cos), dying away from a to b; 0 outside, also when a or b is Infinity (a moment that never comes).
const dying = (wave, a, b, t, hz) => (t >= a && t < b ? (1 - (t - a) / (b - a)) ** 2 * wave(2 * Math.PI * hz * (t - a)) : 0);
/** A shake that dies away: starts at 0 at a, swings hz times a second between -1 and 1, still from b on. */
export const ring = (a, b, t, hz = 5) => dying(Math.sin, a, b, t, hz);
/** A blow that dies away: as ring, but starts at 1 at a. */
export const kick = (a, b, t, hz = 5) => dying(Math.cos, a, b, t, hz);

const EASES = {line: (u) => u, smooth: (u) => smooth(0, 1, u), smoother: (u) => smoother(0, 1, u), in: (u) => u ** 3, out: (u) => 1 - (1 - u) ** 3, pop, cut: () => 0};
const isMapping = (v) => v !== null && typeof v === "object" && [Object.prototype, null].includes(Object.getPrototypeOf(v));
const kindOf = (v) => (typeof v === "number" ? "a number" : Array.isArray(v) ? "a list" : isMapping(v) ? "an object" : null);
/** The first number in the value `v` that is not finite, as "value.at[1] is NaN" (`name`: what v is called), or null. */
function notFinite(name, v) {
  if (typeof v === "number") return Number.isFinite(v) ? null : `${name} is ${v}`;
  if (Array.isArray(v)) return v.map((item, i) => notFinite(`${name}[${i}]`, item)).find(Boolean) ?? null;
  return isMapping(v) ? Object.keys(v).map((n) => notFinite(`${name}.${n}`, v[n])).find(Boolean) ?? null : null;
}
/** Why the values a and b cannot be mixed, or null. */
function mismatch(a, b) {
  const kind = kindOf(a), other = kindOf(b);
  if (!kind || !other) return null;                       // the value switches
  if (kind !== other) return `${kind} cannot move to ${other}`;
  if (kind === "a number") return null;
  const names = Object.keys(a), others = Object.keys(b);
  if (kind === "a list" && a.length !== b.length) return `a list of ${a.length} cannot move to a list of ${b.length}`;
  if (names.length !== others.length || !names.every((n) => Object.hasOwn(b, n))) return `an object with ${names} cannot move to one with ${others}`;
  return names.map((n) => mismatch(a[n], b[n])).find(Boolean) ?? null;
}
/** Between a and b at u: numbers mixed, lists and plain objects item by item (always a new one), anything else still a. */
function between(a, b, u) {
  if (kindOf(a) !== kindOf(b)) b = a;                     // the value switches: a copy of a
  if (Array.isArray(a)) return a.map((v, i) => between(v, b[i], u));
  if (isMapping(a)) return Object.fromEntries(Object.keys(a).map((n) => [n, between(a[n], b[n], u)]));
  if (typeof a !== "number") return a;
  const y = mix(a, b, u);
  return u > 1 ? y : clamp(y, Math.min(a, b), Math.max(a, b));   // rounding, as in curve; only pop goes beyond
}
/** A function of t through `keys` ([[time, value, ease], ...]): each value is reached at its time,
 * from the one before, with its own ease (default "smooth"); the first and last are held outside.
 * Two keys at one time are a jump. */
export function track(keys) {
  if (!Array.isArray(keys) || !keys.length) throw new Error(`vidgen/motion: track: give one or more [time, value, ease] keys: track(keys)(t), got ${shown(keys)}`);
  keys.forEach((key, i) => {
    const fail = (what) => new Error(`vidgen/motion: track: key ${i + 1}${Array.isArray(key) ? ` (at ${shown(key[0])})` : ""}: ${what}`);
    if (!Array.isArray(key) || key.length < 2 || key.length > 3 || !Number.isFinite(key[0])) throw fail(`give [time, value] or [time, value, ease], the time a finite number, got ${shown(key)}`);
    if (!Object.hasOwn(EASES, key[2] ?? "smooth")) throw fail(`unknown ease ${shown(key[2])}; use ${Object.keys(EASES).join(", ")}`);
    const before = keys[Math.max(0, i - 1)], odd = notFinite("value", key[1]), problem = odd ? `${odd}, not a finite number` : mismatch(before[1], key[1]);
    if (key[0] < before[0]) throw fail(`times must not go back, but ${key[0]} comes after ${before[0]}`);
    if (problem) throw fail(problem);
  });
  return (t) => {
    let i = 0;
    while (i < keys.length && t >= keys[i][0]) i++;          // keys[i] is the next one to reach
    const from = keys[Math.max(0, i - 1)], to = keys[Math.min(i, keys.length - 1)];
    return from === to ? between(from[1], from[1], 0) : between(from[1], to[1], EASES[to[2] ?? "smooth"](ramp(from[0], to[0], t)));
  };
}

/** A function of x through every one of `points` ([[x, y], ...], x increasing): smooth, and never
 * beyond the two points it is between (monotone cubic); the first and last y are held outside. */
export function curve(points) {
  const fail = (what) => new Error(`vidgen/motion: curve(${shown(points)}): ${what}`);
  if (!Array.isArray(points) || !points.length) throw fail("give one or more [x, y] pairs of numbers");
  const wrong = points.findIndex((p) => !(Array.isArray(p) && p.length === 2 && p.every(Number.isFinite)));
  if (wrong >= 0) throw fail(`give [x, y] pairs of numbers, but point ${wrong + 1} is ${shown(points[wrong])}`);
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

const dot = (a, b) => a.reduce((sum, v, i) => sum + v * b[i], 0);
/** The unit vector across the unit vector `way` that points most towards `pole`; a fixed one when `pole` lies along `way`. */
function across(way, pole) {
  const along = dot(way, pole), rest = pole.map((v, i) => v - along * way[i]), size = Math.hypot(...rest);
  if (size > 1e-6 * Math.hypot(...pole)) return rest.map((v) => v / size);
  return across(way, Math.abs(way[2]) < 0.9 ? [0, 0, 1] : [0, 1, 0]);
}
/** A limb of two parts, `upper` and `lower` long, from `root` towards `target` (lists of 2 or 3 numbers):
 * {mid, end}, the elbow or knee and the point reached. Too far: straight; too near: folded.
 * `side`, on a page (y down): 1 puts mid to the right of the line from root to target as you look
 * along it, -1 to the left; in space: the direction [x, y, z] that mid points towards. */
export function joint(root, target, upper, lower, side = 1) {
  const fail = (what) => new Error(`vidgen/motion: joint(${[root, target, upper, lower, side].map(shown).join(", ")}): ${what}`);
  const isPoint = (p) => Array.isArray(p) && (p.length === 2 || p.length === 3) && p.every(Number.isFinite);
  const wrong = !isPoint(root) ? `root is ${shown(root)}` : !isPoint(target) ? `target is ${shown(target)}` : root.length !== target.length ? `root has ${root.length} and target ${target.length}` : null;
  if (wrong) throw fail(`give root and target as two lists of 2 or of 3 numbers, but ${wrong}`);
  if (![upper, lower].every((v) => Number.isFinite(v) && v > 0)) throw fail("upper and lower must be lengths above 0");
  const flat = root.length === 2;
  if (flat && side !== 1 && side !== -1) throw fail("side must be 1 or -1");
  if (!flat && !(isPoint(side) && side.length === 3)) throw fail("in space, side must be the direction [x, y, z] the joint points towards");
  const line = target.map((v, i) => v - root[i]), distance = Math.hypot(...line), longest = upper + lower, shortest = Math.abs(upper - lower);
  const way = distance > 1e-12 * longest ? line.map((v) => v / distance) : flat ? [1, 0] : [1, 0, 0];   // on the root: along x
  // The same numbers bend the other way in solve_two_bone (cartoon/limbs.py): its ELBOW_BEND counts y upwards.
  const out = flat ? [-side * way[1], side * way[0]] : across(way, side);
  const reach = clamp(distance, shortest, longest);
  const along = reach > 0 ? clamp(((upper - lower) * longest / reach + reach) / 2, -upper, upper) : 0;
  const off = Math.sqrt((upper - along) * (upper + along));
  return {mid: root.map((v, i) => v + along * way[i] + off * out[i]),
    end: reach === distance ? [...target] : root.map((v, i) => v + reach * way[i])};
}
