// Seeded terrain on a 3D lattice. Coordinates, wavelength and radii in metres.
const {abs, floor, imul, sqrt} = Math;
export const mix = (a, b, t) => a + (b - a) * t;
export const clamp = x => Math.min(1, Math.max(0, x));
const fade = t => t*t*(3 - 2*t);
export const ramp = (a, b, x) => fade(clamp((x - a) / (b - a)));

export function hash(n) {
  n = imul(n ^ (n >>> 15), 0x2c1b3c6d);
  n = imul(n ^ (n >>> 12), 0x297a2d39);
  return n ^ (n >>> 15);
}

// Evaluate the same 3D lattice on every tile, at every level of detail.
const X = 0x9e3779b1, Y = 0x85ebca77, Z = 0xc2b2ae3d;
export const seedKey = seed => imul(seed, Z);
export function noise(x, y, z, size, seed) {
  x /= size; y /= size; z /= size;
  const i = floor(x), j = floor(y), k = floor(z);
  const u = fade(x-i), v = fade(y-j), w = fade(z-k);
  const h = imul(i, X) + imul(j, Y) + imul(k, Z) + seed;
  const a = mix(hash(h), hash(h+X), u), b = mix(hash(h+Y), hash(h+Y+X), u);
  const c = mix(hash(h+Z), hash(h+Z+X), u), d = mix(hash(h+Z+Y), hash(h+Z+Y+X), u);
  return mix(mix(a, b, v), mix(c, d, v), w) / 2147483648;
}

export function chord(up, center, radius) {
  const x = up[0]-center[0], y = up[1]-center[1], z = up[2]-center[2];
  return radius * sqrt(x*x + y*y + z*z);
}

export function impact(d) {
  return ramp(0.18, 0.77, d) - 1 + 0.29 * ramp(0.61, 0.77, d) * ramp(1, 0.77, d);
}

// One candidate per cell. A centre stays ≥0.36 cells from any face. Project
// onto the tangent plane, fading out by hypot(0.30,0.18) < 0.36 in 3D.
export function craterField(x, y, z, size, seed, bodyRadius) {
  const i = floor(x / size), j = floor(y / size), k = floor(z / size);
  const h = hash(imul(i, X) + imul(j, Y) + imul(k, Z) + seed);
  const a = x / size - i - 0.36 - (h & 255) * (0.28 / 255);
  const b = y / size - j - 0.36 - (h >>> 8 & 255) * (0.28 / 255);
  const c = z / size - k - 0.36 - (h >>> 16 & 255) * (0.28 / 255);
  const d2 = a*a + b*b + c*c;
  if (d2 > 0.13) return 0;
  const depth = (a*x + b*y + c*z) / bodyRadius;
  const radius = 0.15 + (h >>> 24) * (0.15 / 255);
  const radial = sqrt(Math.max(0, d2 - depth*depth));
  return 0.09 * size * radius * impact(radial / radius) * ramp(0.18, 0.04, abs(depth));
}
