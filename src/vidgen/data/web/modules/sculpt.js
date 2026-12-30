// vidgen/sculpt: soft shapes joined into one skin (sculpt), and a roll bent anew in every frame (Tube),
// for a `web` scene's three.js page. Part of schu-video-generator (MIT licence); imported by a page as
// "vidgen/sculpt". Needs "three".
//
// A shape is a function (x, y, z) -> the distance to its surface, negative inside. The shapes and
// combinations here never change faster than the place does (slope 1), so |distance| > half a
// block's diagonal proves that the surface misses that block: sculpt() leaves such blocks out.

import * as THREE from "three";
import {optionsOf} from "vidgen/checks";

const {abs, max, min, sqrt, ceil} = Math;
/** The length of [x, y, z] (Math.hypot is several times slower). */
const length = (x, y, z = 0) => sqrt(x * x + y * y + z * z);
const fail = (what) => { throw new Error(`vidgen/sculpt: ${what}`); };
const optionsFor = (where, given, defaults) => optionsOf(`vidgen/sculpt: ${where}`, given, defaults);
const isPoint = (v) => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite);
const point = (where, name, v) => (isPoint(v) ? v : fail(`${where}: ${name} must be [x, y, z]`));
const positive = (where, name, v) => (Number.isFinite(v) && v > 0 ? v : fail(`${where}: ${name} must be a number above 0`));

/** Stops at a `color` that is no function, and at `attributes` that are none or have a name in `taken`; `given`: what they are called with. */
function checkPaint(where, color, attributes, taken, given, colorGiven = given) {
  if (color !== undefined && typeof color !== "function") fail(`${where}: color must be a function (${colorGiven}) => [r, g, b]`);
  for (const [name, f] of Object.entries(attributes)) {
    if (taken.includes(name)) fail(`${where}: attributes: the name ${name} is taken (${taken.join(", ")})`);
    if (typeof f !== "function") fail(`${where}: attributes: ${name} must be a function (${given}) => number`);
  }
}
const rgb = (where, c) => (isPoint(c) ? c : fail(`${where}: color must return [r, g, b]`));
const oneNumber = (where, name, v) => (Number.isFinite(v) ? v : fail(`${where}: attributes: ${name} must return a number`));

/** The shapes made here -> [x, y, z, r], a ball that holds the shape. Their slope is at most 1 and they are
 * never nearer than that ball; a function of one's own is not in this map, nor a combination with one. */
const holders = new WeakMap();
const known = (shape, center, radius) => { holders.set(shape, [...center, radius * (1 + 1e-9)]); return shape; };
/** The combination `made`: known if all of `shapes` are; `holder(balls)` gives its ball from theirs. */
function combined(made, shapes, holder) {
  if (shapes.every((s) => holders.has(s))) known(made, ...holder(shapes.map((s) => holders.get(s))));
  return made;
}

// ---- shapes ---------------------------------------------------------------------------------

/** A ball, or an egg with three radii. */
export function ball(center, radii) {
  const [cx, cy, cz] = point("ball", "center", center);
  if (typeof radii === "number") { const r = positive("ball", "radii", radii); return known((x, y, z) => length(x - cx, y - cy, z - cz) - r, center, r); }
  const [a, b, c] = point("ball", "radii", radii);
  for (const r of radii) positive("ball", "each of the radii", r);
  // The nearest point of the egg is (a²x / (s + a² - least), ...) for the one s that puts it on the
  // egg; Newton's steps reach that s from below without passing it.
  const least = min(a, b, c) ** 2, ka = a * a - least, kb = b * b - least, kc = c * c - least;
  return known((x, y, z) => {
    const u = a * max(abs(x - cx), 1e-9 * a), v = b * max(abs(y - cy), 1e-9 * b), w = c * max(abs(z - cz), 1e-9 * c);
    let s = max(u - ka, v - kb, w - kc), p, q, r;
    for (let step = 0; step < 60; step++) {
      p = u / (s + ka); q = v / (s + kb); r = w / (s + kc);
      const over = p * p + q * q + r * r - 1;
      if (over < 1e-11) break;
      s += over / (2 * (p * p / (s + ka) + q * q / (s + kb) + r * r / (s + kc)));
    }
    return (s - least) * length(p / a, q / b, r / c);
  }, center, max(a, b, c));
}

/** A rod with round ends, r0 thick at `from` and r1 at `to` (radii). */
export function rod(from, to, r0, r1 = r0) {
  const [ax, ay, az] = point("rod", "from", from), [bx, by, bz] = point("rod", "to", to);
  positive("rod", "r0", r0); positive("rod", "r1", r1);
  const long = length(bx - ax, by - ay, bz - az);
  if (long <= abs(r0 - r1)) return r0 >= r1 ? ball(from, r0) : ball(to, r1);   // one end holds the other
  const dx = (bx - ax) / long, dy = (by - ay) / long, dz = (bz - az) / long;
  const narrows = (r0 - r1) / long, lean = narrows / sqrt(1 - narrows * narrows);
  return known((x, y, z) => {
    x -= ax; y -= ay; z -= az;
    const along = x * dx + y * dy + z * dz, off = sqrt(max(0, x * x + y * y + z * z - along * along));
    const at = min(long, max(0, along - off * lean));
    return length(along - at, off) - r0 + narrows * at;
  }, [(ax + bx) / 2, (ay + by) / 2, (az + bz) / 2], long / 2 + max(r0, r1));
}

/** A box: its middle, half its sizes, and the radius of its rounded edges. */
export function block(center, half, round = 0) {
  const [cx, cy, cz] = point("block", "center", center), [hx, hy, hz] = point("block", "half", half);
  for (const h of half) positive("block", "each half size", h);
  if (!(round >= 0 && round <= min(hx, hy, hz))) fail(`block: round must be from 0 to the smallest half size (${min(hx, hy, hz)})`);
  return known((x, y, z) => {
    const a = abs(x - cx) - hx + round, b = abs(y - cy) - hy + round, c = abs(z - cz) - hz + round;
    return length(max(a, 0), max(b, 0), max(c, 0)) + min(max(a, b, c), 0) - round;
  }, center, length(hx, hy, hz));
}

/** A ring that lies flat (its hole along y): `radius` to the middle of the roll, `thick` the roll's own radius. */
export function ring(center, radius, thick) {
  const [cx, cy, cz] = point("ring", "center", center);
  positive("ring", "radius", radius); positive("ring", "thick", thick);
  return known((x, y, z) => length(length(x - cx, z - cz) - radius, y - cy) - thick, center, radius + thick);
}

// ---- combinations -----------------------------------------------------------------------------

function check(where, soft, shapes) {
  if (!(Number.isFinite(soft) && soft >= 0)) fail(`${where}: the first argument is soft, the width of the melt (0: a sharp edge)`);
  if (!shapes.length || shapes.some((s) => typeof s !== "function")) fail(`${where}: every shape must be a function (x, y, z) => distance`);
}
/** The smaller of a and b, rounded where they differ by less than soft. */
function melt(soft, a, b) {
  const apart = abs(a - b);
  if (apart >= soft) return min(a, b);
  const h = 1 - apart / soft;
  return min(a, b) - h * h * h * soft / 6;
}

/** All shapes in one skin; `soft` is the width over which they melt into each other. */
export function join(soft, ...shapes) {
  check("join", soft, shapes);
  const [first, ...others] = shapes, rest = others.map((s) => [s, ...(holders.get(s) ?? [0, 0, 0, Infinity])]);
  return combined((x, y, z) => {
    let d = first(x, y, z);
    for (const [s, hx, hy, hz, r] of rest) if (length(x - hx, y - hy, z - hz) - r < d + soft) d = melt(soft, d, s(x, y, z));   // others are too far to matter
    return d;
  }, shapes, ([[x, y, z, r], ...balls]) => [[x, y, z], max(r, ...balls.map((b) => length(b[0] - x, b[1] - y, b[2] - z) + b[3])) + balls.length * soft / 6]);
}
/** `shape` without `away`. */
export function cut(soft, shape, away) {
  check("cut", soft, [shape, away]);
  return combined((x, y, z) => -melt(soft, -shape(x, y, z), away(x, y, z)), [shape, away], ([[x, y, z, r]]) => [[x, y, z], r]);
}
/** Only where a and b overlap. */
export function both(soft, a, b) {
  check("both", soft, [a, b]);
  return combined((x, y, z) => -melt(soft, -a(x, y, z), -b(x, y, z)), [a, b], ([[x, y, z, r]]) => [[x, y, z], r]);
}
/** The half of `shape` at x > 0, on both sides of x = 0. */
export function mirror(shape) {
  check("mirror", 0, [shape]);
  return combined((x, y, z) => shape(abs(x), y, z), [shape], ([[x, y, z, r]]) => [[0, y, z], abs(x) + r]);
}
/** `shape` turned about the origin (`turn`: radians about x, y and z, as three.js's rotation), then moved to `at`. */
export function place(shape, options = {}) {
  check("place", 0, [shape]);
  const {at, turn} = optionsFor("place", options, {at: [0, 0, 0], turn: [0, 0, 0]});
  const [px, py, pz] = point("place", "at", at), m = new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(...point("place", "turn", turn))).elements;
  return combined((x, y, z) => {
    x -= px; y -= py; z -= pz;
    return shape(m[0] * x + m[1] * y + m[2] * z, m[4] * x + m[5] * y + m[6] * z, m[8] * x + m[9] * y + m[10] * z);
  }, [shape], ([[x, y, z, r]]) => [[m[0] * x + m[4] * y + m[8] * z + px, m[1] * x + m[5] * y + m[9] * z + py, m[2] * x + m[6] * y + m[10] * z + pz], r]);
}

// ---- how the surface passes through one cell --------------------------------------------------

// Corner c of a cell is at (c & 1, c >> 1 & 1, c >> 2). EDGES: its 12 edges as [lower corner, axis].
const EDGES = [0, 1, 2].flatMap((axis) => [0, 1, 2, 3, 4, 5, 6, 7].filter((c) => !(c >> axis & 1)).map((c) => [c, axis]));
const EDGE_AT = [0, 1, 2].map((axis) => Array.from({length: 8}, (_, c) => EDGES.findIndex(([d, a]) => d === c && a === axis)));
// FACES: the corners of face 2 * axis + side, in a circle.
const FACES = [0, 1, 2].flatMap((axis) => [0, 1].map((side) => {
  const u = 1 << (axis + 1) % 3, v = 1 << (axis + 2) % 3, c = side << axis;
  return [c, c | u, c | u | v, c | v];
}));

/** For each of the 256 patterns of corners inside: which edges belong to one sheet of the surface
 * (`sheet`, by pattern * 12 + edge) and how many sheets there are (`count`). One point per sheet keeps
 * every edge of the mesh between two triangles. A face with two corners inside, across from each
 * other, keeps them apart. That can join a sheet to itself through the face (`loops`: that face, else
 * -1); where the cell behind the face has the same, both use the row pattern + 256, which joins those
 * corners instead. */
const patterns = (() => {
  const sheet = new Uint8Array(512 * 12), count = new Uint8Array(512), loops = new Int8Array(256).fill(-1);
  for (let row = 0; row < 512; row++) {
    const inside = row & 255, swapped = row > 255 ? loops[inside] : -1, link = EDGES.map((_, e) => e);
    const root = (e) => (link[e] === e ? e : root(link[e])), isIn = (c) => inside >> c & 1;
    const crossed = EDGES.map(([c, axis]) => isIn(c) !== isIn(c | 1 << axis)), open = [];
    FACES.forEach((corners, f) => {
      const edges = corners.map((c, i) => { const d = corners[(i + 1) % 4]; return EDGE_AT[Math.log2(c ^ d)][min(c, d)]; });
      const cuts = edges.filter((e) => crossed[e]);
      if (cuts.length === 2) link[root(cuts[0])] = root(cuts[1]);
      if (cuts.length === 4) {
        open.push([f, edges]);
        const first = isIn(corners[1]) !== (f === swapped ? 1 : 0) ? 0 : 1;         // corner first + 1 is cut off, and the one across
        link[root(edges[first])] = root(edges[first + 1]); link[root(edges[first + 2])] = root(edges[(first + 3) % 4]);
      }
    });
    if (row < 256) for (const [f, edges] of open) if (new Set(edges.map(root)).size === 1) loops[row] = f;
    const roots = [...new Set(EDGES.map((_, e) => e).filter((e) => crossed[e]).map(root))];
    count[row] = roots.length;
    EDGES.forEach((_, e) => { if (crossed[e]) sheet[row * 12 + e] = roots.indexOf(root(e)); });
  }
  return {sheet, count, loops};
})();

// ---- the skin -----------------------------------------------------------------------------------

const BLOCK = 4, MOST_CELLS = 20e6, RESERVED = ["position", "normal", "rest", "shade", "color", "uv"];
const SHADE = [[1 / 8, 0.3], [1 / 4, 0.28], [1 / 2, 0.24], [1, 0.18]];   // [share of the reach, weight]

/** The grid of a box: `n` cells along each axis, none larger than `cell`, and `at[axis][i]`, the place of sample i. */
function gridOf(lo, hi, cell) {
  const count = (size) => lo.map((a, i) => max(1, ceil((hi[i] - a) / size - 1e-9))), total = (n) => n[0] * n[1] * n[2];
  const n = count(cell);
  if (total(n) > MOST_CELLS) {
    const digits = 10 ** (Math.floor(Math.log10(cell)) - 1);
    let fits = cell * Math.cbrt(total(n) / MOST_CELLS);
    do fits = Number((ceil(fits / digits + 1e-6) * digits).toPrecision(3)); while (total(count(fits)) > MOST_CELLS && (fits += digits));
    fail(`sculpt: the box holds ${Math.round(total(n) / 1e6)} million cells of ${cell}, more than ${MOST_CELLS / 1e6} million: use cell: ${fits} or larger, or a smaller box`);
  }
  return {n, at: n.map((cells, a) => Float64Array.from({length: cells + 1}, (_, i) => (lo[a] * (cells - i) + hi[a] * i) / cells))};
}

/** `shape`, stopping at the first distance that is not a number. */
const measured = (shape) => (x, y, z) => { const d = shape(x, y, z); return Number.isFinite(d) ? d : fail(`sculpt: the shape gives ${d} at [${[x, y, z].map((v) => +v.toFixed(4))}]`); };

/** The shape's distance at every sample of the blocks that the surface may pass (`near`), NaN in the others. */
function sample(shape, {n, at}, skip) {
  const [nx, ny, nz] = n, sx = nx + 1, sy = ny + 1, D = new Float32Array(sx * sy * (nz + 1)).fill(NaN);
  const blocks = n.map((c) => ceil(c / BLOCK)), [bx, by, bz] = blocks, near = new Uint8Array(bx * by * bz), middle = new Float64Array(near.length), measure = measured(shape);
  const id = (i, j, k) => i + bx * (j + by * k), from = (b) => b * BLOCK, to = (b, axis) => min(n[axis], (b + 1) * BLOCK);
  const mid = at.map((places, axis) => Float64Array.from({length: blocks[axis]}, (_, b) => (places[from(b)] + places[to(b, axis)]) / 2));
  const half = length(...at.map((places) => (places[min(BLOCK, places.length - 1)] - places[0]) / 2)) * (1 + 1e-6), isKnown = holders.has(shape);
  const all = [];
  for (let k = 0; k < bz; k++) for (let j = 0; j < by; j++) for (let i = 0; i < bx; i++) { all.push([i, j, k]); if (skip) middle[id(i, j, k)] = measure(mid[0][i], mid[1][j], mid[2][k]); }
  // The slope of a function of one's own is unknown: twice the steepest one between this block and its neighbours, at least 2.
  const slope = ([i, j, k]) => {
    let steep = 1; const own = middle[id(i, j, k)];
    if (i) steep = max(steep, abs(own - middle[id(i - 1, j, k)]) / (mid[0][i] - mid[0][i - 1]));
    if (j) steep = max(steep, abs(own - middle[id(i, j - 1, k)]) / (mid[1][j] - mid[1][j - 1]));
    if (k) steep = max(steep, abs(own - middle[id(i, j, k - 1)]) / (mid[2][k] - mid[2][k - 1]));
    if (i < bx - 1) steep = max(steep, abs(own - middle[id(i + 1, j, k)]) / (mid[0][i + 1] - mid[0][i]));
    if (j < by - 1) steep = max(steep, abs(own - middle[id(i, j + 1, k)]) / (mid[1][j + 1] - mid[1][j]));
    if (k < bz - 1) steep = max(steep, abs(own - middle[id(i, j, k + 1)]) / (mid[2][k + 1] - mid[2][k]));
    return 2 * steep;
  };
  const queue = all.filter((b) => !skip || abs(middle[id(...b)]) <= half * (isKnown ? 1 : slope(b)));
  for (const b of queue) near[id(...b)] = 1;
  // Whether a sample that this left-out block shares with its neighbour at `step` lies on the other side of the surface.
  const crossed = (b, step) => {
    const sign = middle[id(...b)] < 0, [i, j, k] = b.map((v, a) => [step[a] < 0 ? to(v, a) : from(v), step[a] > 0 ? from(v) : to(v, a)]);
    for (let z = k[0]; z <= k[1]; z++) for (let y = j[0]; y <= j[1]; y++) for (let x = i[0]; x <= i[1]; x++) if (D[x + sx * (y + sy * z)] < 0 !== sign) return true;
    return false;
  };
  for (const b of queue) {                       // grows while it runs
    const [i, j, k] = b;
    for (let z = from(k); z <= to(k, 2); z++) for (let y = from(j); y <= to(j, 1); y++) for (let x = from(i); x <= to(i, 0); x++) {
      const q = x + sx * (y + sy * z);
      if (D[q] !== D[q]) D[q] = measure(at[0][x], at[1][y], at[2][z]);
    }
    if (isKnown || !skip) continue;
    // Follow the surface into blocks left out by mistake: the skin of a function of one's own has no holes either.
    for (let c = -1; c <= 1; c++) for (let d = -1; d <= 1; d++) for (let e = -1; e <= 1; e++) {
      const other = [i + c, j + d, k + e];
      if (other.some((v, a) => v < 0 || v >= blocks[a]) || near[id(...other)] || !crossed(other, [c, d, e])) continue;
      near[id(...other)] = 1; queue.push(other);
    }
  }
  const isInside = (i, j, k) => { const d = D[i + sx * (j + sy * k)]; return (d === d ? d : middle[id(...[i, j, k].map((v, a) => min(v >> 2, blocks[a] - 1)))]) < 0; };
  return {D, near, blocks, isInside};
}

/** The sides of the box that the shape reaches, such as ["+y"]. */
function openSides({n}, isInside) {
  return [0, 1, 2].flatMap((axis) => [0, n[axis]].map((end) => {
    const u = (axis + 1) % 3, v = (axis + 2) % 3, p = []; p[axis] = end;
    for (p[u] = 0; p[u] <= n[u]; p[u]++) for (p[v] = 0; p[v] <= n[v]; p[v]++) if (isInside(...p)) return `${end ? "+" : "-"}${"xyz"[axis]}`;
    return null;
  })).filter(Boolean);
}

/** One point for each sheet of the surface in each cell, and four points for each grid edge the surface crosses. */
function net({n, at}, {D, near, blocks}) {
  const [nx, ny, nz] = n, stride = [1, nx + 1, (nx + 1) * (ny + 1)], corner = Array.from({length: 8}, (_, c) => (c & 1) + (c >> 1 & 1) * stride[1] + (c >> 2) * stride[2]);
  const {sheet, count, loops} = patterns, points = [], quads = [], sums = new Float64Array(16);
  const pattern = (q) => { let inside = 0; for (let c = 0; c < 8; c++) if (D[q + corner[c]] < 0) inside |= 1 << c; return inside; };
  // the cells of this layer and the one below: their first point and their row in `patterns`
  const layer = nx * ny, first = new Int32Array(2 * layer), rows = new Uint16Array(2 * layer);
  for (let k = 0; k < nz; k++) for (let j = 0; j < ny; j++) {
    const own = (k & 1) * layer, below = layer - own, blockRow = blocks[0] * ((j >> 2) + blocks[1] * (k >> 2));
    for (let i = 0; i < nx; i++) {
      if (!near[blockRow + (i >> 2)]) { i |= 3; continue; }
      const q = i + stride[1] * j + stride[2] * k, inside = pattern(q);
      if (inside === 0 || inside === 255) continue;
      const face = loops[inside], behind = face < 0 ? 0 : pattern(q + (face & 1 ? 1 : -1) * stride[face >> 1]);
      const row = face >= 0 && loops[behind] === (face ^ 1) ? inside + 256 : inside, cell = own + i + nx * j, start = points.length / 3;
      first[cell] = start; rows[cell] = row;
      sums.fill(0);
      for (let e = 0; e < 12; e++) {
        const [c, axis] = EDGES[e], d = c | 1 << axis;
        if ((inside >> c & 1) === (inside >> d & 1)) continue;
        const a = D[q + corner[c]], s = 4 * sheet[row * 12 + e], cut = a / (a - D[q + corner[d]]);
        sums[s] += (c & 1) + (axis === 0 ? cut : 0); sums[s + 1] += (c >> 1 & 1) + (axis === 1 ? cut : 0); sums[s + 2] += (c >> 2) + (axis === 2 ? cut : 0); sums[s + 3]++;
      }
      for (let s = 0; s < count[row]; s++) [i, j, k].forEach((v, a) => { const part = sums[4 * s + a] / sums[4 * s + 3]; points.push(at[a][v] * (1 - part) + at[a][v + 1] * part); });
      // the three edges that leave this cell's first corner; the cells round each are this one and earlier ones
      const isIn = inside & 1;
      for (let axis = 0; axis < 3; axis++) {
        if ((inside >> (1 << axis) & 1) === isIn) continue;
        const u = (axis + 1) % 3, v = (axis + 2) % 3, step = [1, nx, 0];
        const vertex = (du, dv) => {               // the point, in the cell du, dv back along u and v, of the sheet that crosses this edge
          const down = (du && u === 2) || (dv && v === 2), other = (down ? below : own) + i + nx * j - du * step[u] - dv * step[v];
          return first[other] + sheet[rows[other] * 12 + EDGE_AT[axis][du << u | dv << v]];
        };
        const around = [vertex(1, 1), vertex(0, 1), vertex(0, 0), vertex(1, 0)];
        quads.push(...(isIn ? around : around.reverse()));
      }
    }
  }
  return {position: new Float64Array(points), quads};
}

/** The quads as triangles, each cut along its shorter diagonal. */
function triangles(position, quads) {
  const index = new (position.length / 3 > 65535 ? Uint32Array : Uint16Array)(quads.length / 4 * 6);
  const apart = (a, b) => (position[3 * a] - position[3 * b]) ** 2 + (position[3 * a + 1] - position[3 * b + 1]) ** 2 + (position[3 * a + 2] - position[3 * b + 2]) ** 2;
  for (let q = 0, i = 0; q < quads.length; q += 4) {
    const a = quads[q], b = quads[q + 1], c = quads[q + 2], d = quads[q + 3], turned = apart(b, d) < apart(a, c) * (1 - 1e-6);
    index[i++] = a; index[i++] = b; index[i++] = turned ? d : c;
    index[i++] = turned ? b : a; index[i++] = c; index[i++] = d;
  }
  return index;
}

/** `values` averaged with those of the neighbouring points, `rounds` times: a crease as narrow as a cell is not speckled. */
function smoothed(values, quads, rounds) {
  for (let round = 0; round < rounds; round++) {
    const sum = Float64Array.from(values, (v) => 2 * v), weight = new Float64Array(values.length).fill(2);
    for (let q = 0; q < quads.length; q++) { const to = quads[q], from = quads[q % 4 === 3 ? q - 3 : q + 1]; sum[to] += values[from]; weight[to]++; }
    values = Float32Array.from(sum, (v, i) => v / weight[i]);
  }
  return values;
}

/** The surface of `shape` as a BufferGeometry: closed, its faces outward, with `position`, `normal`,
 * `rest` and `shade` (and `color` and `attributes`). Slow: once in `load`, never in `frame`. */
export function sculpt(shape, options = {}) {
  check("sculpt", 0, [shape]);
  const {box, cell, color, attributes, folds, skip} = optionsFor("sculpt", options, {box: undefined, cell: undefined, color: undefined, attributes: {}, folds: undefined, skip: true});
  if (!Array.isArray(box) || box.length !== 2 || !box.every(isPoint) || !box[0].every((a, i) => a < box[1][i])) fail("sculpt: box must be [[x, y, z], [x, y, z]], the low corner first");
  positive("sculpt", "cell", cell);
  const reach = folds ?? max(...box[1].map((b, i) => b - box[0][i])) / 8;
  if (!(Number.isFinite(reach) && reach >= 0)) fail("sculpt: folds must be a length, or 0 for no shade");
  checkPaint("sculpt", color, attributes, RESERVED, "x, y, z", "x, y, z, normal");
  const grid = gridOf(...box, cell), samples = sample(shape, grid, skip), open = openSides(grid, samples.isInside);
  if (open.length) fail(`sculpt: the shape reaches the box's ${open.join(", ")} side${open.length > 1 ? "s" : ""}; make box larger`);
  const {position, quads} = net(grid, samples), count = position.length / 3;
  if (!count) fail(`sculpt: nothing inside the box: the shape lies outside it or is thinner than cell (${cell})`);

  const normal = new Float32Array(3 * count), shade = new Float32Array(count).fill(1), isKnown = holders.has(shape), e = cell / 2, g = [0, 1, 0], measure = measured(shape);
  const own = Object.entries(attributes).map(([name, f]) => ({name, f, values: new Float32Array(count)})), colors = color && new Float32Array(3 * count);
  for (let v = 0; v < count; v++) {
    let x = position[3 * v], y = position[3 * v + 1], z = position[3 * v + 2], slope = 1;
    for (let round = 0; round < 2; round++) {    // onto the surface, along the gradient
      const a = measure(x + e, y, z) - measure(x - e, y, z), b = measure(x, y + e, z) - measure(x, y - e, z), c = measure(x, y, z + e) - measure(x, y, z - e), l = length(a, b, c);
      if (l > 1e-9 * cell) { g[0] = a / l; g[1] = b / l; g[2] = c / l; if (!isKnown) slope = l / cell; }
      const d = max(-cell, min(cell, measure(x, y, z) / slope));
      x -= g[0] * d; y -= g[1] * d; z -= g[2] * d;
    }
    position[3 * v] = x; position[3 * v + 1] = y; position[3 * v + 2] = z;
    normal.set(g, 3 * v);
    if (reach) {
      let hidden = 0;
      for (const [share, weight] of SHADE) { const h = share * reach; hidden += weight * min(1, max(0, 1 - measure(x + g[0] * h, y + g[1] * h, z + g[2] * h) / slope / h)); }
      shade[v] = 1 - hidden;
    }
    if (color) colors.set(rgb("sculpt", color(x, y, z, [...g])), 3 * v);
    for (const {name, f, values} of own) values[v] = oneNumber("sculpt", name, f(x, y, z));
  }
  const geometry = new THREE.BufferGeometry(), set = (name, values, size) => geometry.setAttribute(name, new THREE.BufferAttribute(values, size));
  geometry.setIndex(new THREE.BufferAttribute(triangles(position, quads), 1));
  set("position", new Float32Array(position), 3); set("normal", normal, 3); set("rest", new Float32Array(position), 3); set("shade", reach ? smoothed(shade, quads, 3) : shade, 1);
  if (color) set("color", colors, 3);
  for (const {name, values} of own) set(name, values, 1);
  return geometry;
}

// ---- a roll bent in every frame -----------------------------------------------------------------

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const LENGTHS = 16;                              // a stretch between two points is measured in so many pieces

/** The smooth curve through `points`: {total, at(share, place, way)}; `at` fills in the place at 0 to 1 of the
 * length and the direction there. Centripetal Catmull-Rom (no loops between close points); its first and last
 * stretch go on with the bend of the next. Two equal points are a corner, as two very close ones nearly are. */
function smoothWay(points) {
  const last = points.length - 1, gap = [], speed = points.map(() => [0, 0, 0]);
  for (let k = 0; k < last; k++) { const [a, b] = [points[k], points[k + 1]]; gap.push(sqrt(length(b[0] - a[0], b[1] - a[1], b[2] - a[2]))); }
  for (let k = 1; k < last; k++) {
    const [a, b, c] = [points[k - 1], points[k], points[k + 1]], g = gap[k - 1], h = gap[k];
    if (g && h) for (let q = 0; q < 3; q++) speed[k][q] = (b[q] - a[q]) / g - (c[q] - a[q]) / (g + h) + (c[q] - b[q]) / h;
  }
  const chord = (k, q) => (gap[k] ? (points[k + 1][q] - points[k][q]) / gap[k] : 0);
  for (let q = 0; q < 3; q++) {
    if (last === 1) speed[0][q] = speed[1][q] = chord(0, q);
    else { speed[0][q] = 2 * chord(0, q) - speed[1][q]; speed[last][q] = 2 * chord(last - 1, q) - speed[last - 1][q]; }
  }
  const placeOn = (k, f, out) => {
    const a = points[k], b = points[k + 1], u = speed[k], v = speed[k + 1], g = 1 - f, h = gap[k];
    for (let q = 0; q < 3; q++) out[q] = a[q] + f * f * (3 - 2 * f) * (b[q] - a[q]) + f * g * h * (g * u[q] - f * v[q]);
  };
  const stretches = gap.flatMap((h, k) => (h ? [k] : [])), ends = [0], from = [0, 0, 0], to = [0, 0, 0];
  for (const k of stretches) {
    placeOn(k, 0, from);
    for (let i = 1; i <= LENGTHS; i++) {
      placeOn(k, i / LENGTHS, to);
      ends.push(ends.at(-1) + length(to[0] - from[0], to[1] - from[1], to[2] - from[2]));
      for (let q = 0; q < 3; q++) from[q] = to[q];
    }
  }
  const total = ends.at(-1);
  let piece = 0;
  return {total, at(share, place, way) {
    if (!total) { for (let q = 0; q < 3; q++) { place[q] = points[0][q]; way[q] = 0; } return; }
    const along = share * total;
    if (ends[piece] > along) piece = 0;
    while (piece < ends.length - 2 && ends[piece + 1] < along) piece++;
    const k = stretches[Math.floor(piece / LENGTHS)], long = ends[piece + 1] - ends[piece];
    const f = (piece % LENGTHS + (long ? min(1, (along - ends[piece]) / long) : 0)) / LENGTHS;
    placeOn(k, f, place);
    const e = min(1 - 1e-4, max(1e-4, f)), a = points[k], b = points[k + 1], h = gap[k];   // at a corner itself the speed is 0
    for (let q = 0; q < 3; q++) way[q] = 6 * e * (1 - e) * (b[q] - a[q]) + h * ((1 - e) * (1 - 3 * e) * speed[k][q] + e * (3 * e - 2) * speed[k + 1][q]);
    const l = length(...way) || 1;
    for (let q = 0; q < 3; q++) way[q] /= l;
  }};
}

/** Puts into `side` the direction across `way` that is nearest to `up`; where up lies along way, another one. */
function acrossFrom(way, up, side) {
  const size = length(...up);
  let along = dot(up, way) / size;
  for (let q = 0; q < 3; q++) side[q] = up[q] / size - along * way[q];
  if (length(...side) < 1e-6) {
    const least = way.map(abs).indexOf(min(...way.map(abs)));
    along = way[least];
    for (let q = 0; q < 3; q++) side[q] = (q === least ? 1 : 0) - along * way[q];
  }
  const l = length(...side);
  for (let q = 0; q < 3; q++) side[q] /= l;
}

/** Where the rings lie, 0 to 1: evenly, but for up to a third of them that gather where `thick` changes, as in a round end. */
function ringPlaces(thick, rings) {
  const fine = 1024, change = [0];
  let widest = 0, before = thick(0);
  for (let i = 1; i <= fine; i++) { const r = thick(i / fine); change.push(change.at(-1) + abs(r - before)); widest = max(widest, r, before); before = r; }
  const all = change.at(-1), extra = all ? min(1, all / (2 * widest)) / 2 : 0, reached = (i) => i / fine + (all ? extra * change[i] / all : 0);
  let i = 0;
  return Array.from({length: rings + 1}, (_, ring) => {
    const goal = ring / rings * (1 + extra);
    while (i < fine - 1 && reached(i + 1) < goal) i++;
    return ring === rings ? 1 : (i + (goal - reached(i)) / (reached(i + 1) - reached(i))) / fine;
  });
}

/** A `thick` for a Tube: `radius`, closed and round at both ends over `share` of the length each. */
export function roundEnds(radius, share = 0.12) {
  positive("roundEnds", "radius", radius);
  if (!(share > 0 && share <= 0.5)) fail("roundEnds: share must be above 0 and at most 0.5");
  return (u) => { const k = max(0, 1 - min(u, 1 - u) / share); return radius * sqrt(max(0, 1 - k * k)); };
}

/** A round roll (an arm, a tail, a hose) as one BufferGeometry, `geometry`, that `bend` lays along other points
 * in every frame. `thick(u)`: the radius at 0 to 1 of its length. `color(u, angle)` and `attributes` are asked once. */
export class Tube {
  #radius; #slope; #places; #circle;
  constructor(options = {}) {
    const {thick, rings, sides, color, attributes} = optionsFor("Tube", options, {thick: undefined, rings: 32, sides: 16, color: undefined, attributes: {}});
    if (typeof thick !== "function") fail("Tube: thick must be a function (u) => radius");
    if (!(Number.isInteger(rings) && rings >= 1 && Number.isInteger(sides) && sides >= 3)) fail("Tube: rings must be a whole number from 1, sides one from 3");
    checkPaint("Tube", color, attributes, ["position", "normal", "uv", "color"], "u, angle");
    const radius = (u) => { const r = thick(u); return Number.isFinite(r) && r >= 0 ? r : fail(`Tube: thick(${+u.toFixed(4)}) gives ${r}; it must be a radius, 0 or more`); };
    const places = this.#places = ringPlaces(radius, rings), angles = Array.from({length: sides + 1}, (_, j) => j / sides * 2 * Math.PI);
    this.#radius = places.map(radius);
    this.#slope = places.map((u) => { const a = max(0, u - 1e-4), b = min(1, u + 1e-4); return (radius(b) - radius(a)) / (b - a); });
    this.#circle = angles.map((_, j) => [Math.cos(angles[j % sides]), Math.sin(angles[j % sides])]);   // the last column lies exactly on the first
    const count = (rings + 1) * (sides + 1), geometry = this.geometry = new THREE.BufferGeometry(), index = new (count > 65535 ? Uint32Array : Uint16Array)(6 * rings * sides);
    for (let i = 0, k = 0; i < rings; i++) for (let j = 0; j < sides; j++) { const a = i * (sides + 1) + j, b = a + sides + 1; for (const v of [a, a + 1, b, a + 1, b + 1, b]) index[k++] = v; }
    geometry.setIndex(new THREE.BufferAttribute(index, 1));
    const fill = (name, size, value) => geometry.setAttribute(name, new THREE.BufferAttribute(new Float32Array(places.flatMap((u) => angles.flatMap((angle) => value(u, angle)))), size));
    for (const name of ["position", "normal"]) geometry.setAttribute(name, new THREE.BufferAttribute(new Float32Array(3 * count), 3).setUsage(THREE.DynamicDrawUsage));
    fill("uv", 2, (u, angle) => [u, angle / (2 * Math.PI)]);
    if (color) fill("color", 3, (u, angle) => rgb("Tube", color(u, angle)));
    for (const [name, f] of Object.entries(attributes)) fill(name, 1, (u, angle) => oneNumber("Tube", name, f(u, angle)));
    geometry.boundingSphere = new THREE.Sphere();
  }
  /** Lays the roll along a smooth curve through `points` ([x, y, z], two or more), `fat` times as thick, and returns the
   * tube. Angle 0 lies towards `up` at the first point. Nothing is kept from the bend before. */
  bend(points, options = {}) {
    const {up, fat} = optionsFor("Tube.bend", options, {up: [0, 0, 1], fat: 1});
    if (!Array.isArray(points) || points.length < 2 || !points.every(isPoint)) fail("Tube.bend: points must be a list of two or more [x, y, z]");
    if (!length(...point("Tube.bend", "up", up))) fail("Tube.bend: up must point somewhere");
    if (!(Number.isFinite(fat) && fat >= 0)) fail("Tube.bend: fat must be a number, 0 or more");
    const {position, normal} = this.geometry.attributes, P = position.array, N = normal.array, circle = this.#circle, centers = [];
    const curve = smoothWay(points), way = [0, 0, 0], before = [0, 0, 0], side = [0, 0, 0];
    let k = 0;
    this.#places.forEach((u, i) => {
      const at = [0, 0, 0];
      curve.at(u, at, way);
      centers.push(at);
      if (!curve.total) acrossFrom(up.map((v) => v / length(...up)), [0, 0, 1], way);   // no length: a flat disc
      if (i === 0) acrossFrom(way, up, side);
      else {
        // the smallest turn that brings the way of the ring before to this one's
        const turn = 1 + dot(before, way), lean = turn > 1e-9 ? dot(side, way) / turn : 0;
        for (let q = 0; q < 3; q++) side[q] -= lean * (before[q] + way[q]);
        acrossFrom(way, [...side], side);        // rounding errors do not add up
      }
      for (let q = 0; q < 3; q++) before[q] = way[q];
      const [tx, ty, tz] = way, [ax, ay, az] = side, bx = ty * az - tz * ay, by = tz * ax - tx * az, bz = tx * ay - ty * ax;
      const r = this.#radius[i] * fat, rise = this.#slope[i] * fat, l = length(curve.total, rise), across = l ? curve.total / l : 1, back = l ? rise / l : 0;
      for (const [c, s] of circle) {
        const x = ax * c + bx * s, y = ay * c + by * s, z = az * c + bz * s;
        P[k] = at[0] + x * r; P[k + 1] = at[1] + y * r; P[k + 2] = at[2] + z * r;
        N[k] = x * across - tx * back; N[k + 1] = y * across - ty * back; N[k + 2] = z * across - tz * back;
        k += 3;
      }
    });
    position.needsUpdate = normal.needsUpdate = true;
    const {center} = this.geometry.boundingSphere, middle = [0, 1, 2].map((q) => { const all = centers.map((c) => c[q]); return (min(...all) + max(...all)) / 2; });
    center.set(...middle);
    this.geometry.boundingSphere.radius = max(...centers.map((c, i) => length(c[0] - middle[0], c[1] - middle[1], c[2] - middle[2]) + this.#radius[i] * fat)) * (1 + 1e-6);
    this.geometry.boundingBox = null;            // three.js measures it again when asked
    return this;
  }
}
