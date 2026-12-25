import { clamp } from './departure.mjs';

// East, north and elevation in metres. The survey is a compressed, imagined
// sector of Kraken Mare. The same seed describes air, boat and sonar charts.
export const TITAN_SEED = 20050114;
const { sin, cos, abs, exp, sqrt, PI } = Math;
const smooth = t => t * t * (3 - 2 * t);
const ramp = t => smooth(clamp(t, 0, 1));
const mix = (a, b, t) => a + (b - a) * t;

function lattice(x, y, seed) {
  let n = Math.imul(x, 374761393) + Math.imul(y, 668265263) + seed;
  n = Math.imul(n ^ n >>> 13, 1274126177);
  return (n ^ n >>> 16) / 2147483648;
}

function noise(x, y, size, seed) {
  x /= size;
  y /= size;
  const i = Math.floor(x), j = Math.floor(y), u = smooth(x - i);
  return mix(mix(lattice(i, j, seed), lattice(i + 1, j, seed), u),
    mix(lattice(i, j + 1, seed), lattice(i + 1, j + 1, seed), u), smooth(y - j));
}

function site(id, name, action, x, y, radius, info) {
  return { id, name, action, x, y, radius, info };
}

export const TITAN_SITES = [
  site('rings', 'Echo Rings', 'sonar', 0, 0, 180,
    'Concentric steps rise from the basin floor. The regular spacing of the rings is unexplained.'),
  site('spires', 'Sunken Spires', 'sonar', -2450, 3600, 160,
    'A cluster of narrow pinnacles casts long acoustic shadows on the northern shelf.'),
  site('island', 'Huygens Island', 'photo', -1890, -1950, 730,
    'An island of water ice divides two channels. Water ice is as hard as rock here.'),
  site('inlet', 'Amber Inlet', 'sample', 1110, 1330, 440,
    'Wind piles floating hydrocarbons against the island shore. Methane and ethane mix in the shallows.'),
  site('river', 'Braided Delta', 'sample', 5200, -2740, 490,
    'The river carries methane from the eastern mountains. Silt settles as the current slows.'),
  site('valley', 'Knife Valley', 'low pass', 8400, -3425, 680,
    'Methane runoff has cut a deep gorge across the eastern range.'),
  site('dunes', 'Sable Dunes', 'low pass', -8100, -5100, 950,
    'Prevailing winds align long dunes made of grains rich in organic material.'),
  site('range', 'Ivory Range', 'photo', -8400, 2100, 880,
    'Bright ridges trace a belt of folded ice. Titan’s crust buckles under compression.'),
  site('caldera', 'Frost Caldera', 'photo', 7400, 5400, 800,
    'A steep cone surrounds a collapsed summit. A cryovolcano here might have erupted water and ammonia.'),
  site('sky', 'Saturn Rise', 'sky', 0, -7800, 2600,
    'High above the methane clouds, Saturn hangs almost still in the sky. Titan keeps one face toward Saturn.'),
].map((s, i) => ({ ...s, bit: 1 << i }));

export const titanSite = id => TITAN_SITES.find(s => s.id === id);
const volcano = titanSite('caldera');
const island = titanSite('island');
const spires = titanSite('spires');
const ring = titanSite('rings');

export function titanRiverY(x) {
  return -3150 + 420 * sin((x - 4700) / 710) + 145 * sin((x - 4800) / 240);
}

function basinFloor(x, y) {
  const d = Math.hypot(x - ring.x, y - ring.y);
  if (d < 200) return ramp((200 - d) / 60) * (18 + 14 * cos(d / 7));
  const sx = x - spires.x, sy = y - spires.y;
  if (abs(sx) > 160 || abs(sy) > 160) return 0;
  let height = 0;
  for (let i = 0; i < 6; i++) {
    const dx = sx - 80 * cos(i * 2.4), dy = sy - 80 * sin(i * 2.4);
    height += (42 + i * 6) * exp(-(dx * dx + dy * dy) / 530);
  }
  return height;
}

/** One continuous signed heightfield for collision, rendering and radar. */
export function titanHeight(x, y, seed = TITAN_SEED) {
  const broad = noise(x, y, 1500, seed);
  const folds = noise(x, y, 520, seed + 1);
  const grit = noise(x, y, 135, seed + 2);
  const detail = noise(x, y, 36, seed + 3);
  const u = x + 510 * broad + 240 * folds, v = y + 370 * folds + 85 * grit;
  const coast = Math.hypot(u / 5200, v / 10300) + 0.095 * broad + 0.035 * grit;
  const shore = Math.min(1, coast - 1);
  const floor = -165 + 61 * broad + 36 * folds + 10 * grit + 3 * detail + basinFloor(x, y);
  let h = Math.max(floor, 730 * shore + 11 * detail);
  // Islands vary from bare skerries to a long broken ridge.
  const peak = (cx, cy, w, l) => 1 - sqrt(((u - cx) / w) ** 2 + ((v - cy) / l) ** 2);
  const land = Math.max(peak(island.x, island.y, 1000, 1410), peak(2400, 950, 930, 1800),
    peak(2880, -4840, 1000, 680), peak(-3100, 6700, 1560, 910), peak(-1650, 290, 420, 470));
  h = Math.max(h, land * 480 + 92 * folds + 37 * grit + 12 * detail);
  if (coast > 1) {
    const crest = 1 - abs(sin(u / 520 + 0.5 * sin(v / 820) + folds));
    const range = exp(-(((abs(u) - 8280) / 2050) ** 2));
    const sand = ramp((-y - 3050) / 1300) * ramp((-x - 4800) / 1700);
    const dunes = 61 * (0.5 + 0.5 * cos(y / 53 + x / 314 + 1.8 * folds)) ** 2;
    const ridges = range * (420 + 1110 * crest ** 2) * (1 + 0.48 * broad);
    h += ramp(shore * 5) * (mix(ridges, dunes - 270, sand) + 175 * folds + 45 * grit);
    const r = Math.hypot(x - volcano.x, y - volcano.y);
    if (r < 2300) {
      const cone = 2310 - abs(r - 390) * (r < 390 ? 2.25 : 1.2);
      h = mix(h, cone + 95 * folds + 32 * grit, ramp((2300 - r) / 1100) * ramp(shore * 5));
    }
  }
  // The channels cut through the range to sea level. The distributary
  // rejoins the main river inland, leaving a raised bar between them.
  if (x > 3000 && x < 12800) {
    const delta = y - titanRiverY(x);
    const branch = delta - 730 * ramp((7800 - x) / 2200);
    const bank = Math.min(abs(delta), abs(branch) * 1.45);
    const bed = -38 + 8 * grit + 4 * detail + Math.max(0, bank - 95) ** 1.35 * 0.26;
    h = mix(h, Math.min(h, bed), ramp((x - 3000) / 1200) * ramp((12800 - x) / 1400));
  }
  return h;
}

export const titanDepth = (x, y, seed) => Math.max(0, -titanHeight(x, y, seed));

/** The carrier loiters in a slow figure eight above the northern channel. */
export function carrierAt(time) {
  const a = time / 154;
  return { x: 760 * sin(a), y: 2840 + 410 * sin(2 * a), altitude: 1220,
    vx: 760 / 154 * cos(a), vy: 820 / 154 * cos(2 * a) };
}

/** Weather follows the local clock, including while the boat is anchored.
 * The daylight cycle is compressed to ten pilot minutes at cruise. */
export function titanWeather({ x, y, altitude, titanTime: t, titanSeed: seed = TITAN_SEED }) {
  const phase = 2 * PI * t / 3600 - 0.68;
  const sun = cos(phase);
  const cloudX = x - 13 * t, cloudY = y + 2.5 * t;
  const puff = noise(cloudX, cloudY, 1700, seed + 7);
  const top = 4570 + 430 * puff, base = 2050 + 310 * puff;
  const cloud = ramp((altitude - base) / 400) * ramp((top - altitude) / 440);
  const front = sin((cloudX + 0.33 * cloudY) / 1950) + puff * 0.38;
  const storm = ramp((front - 0.32) / 0.58);
  const rain = storm * ramp((top - altitude) / 1800);
  const gust = (0.25 + 0.75 * storm) * (1 + cloud);
  const east = 2.5 + 10 * ramp(altitude / 3900) + gust * 5 * sin(t / 4 + y / 470);
  const north = -1 + gust * 6 * cos(t / 3 - x / 540);
  const vertical = gust * 3 * sin(t / 2.4 + x / 350 + y / 280);
  return { sun, phase, daylight: ramp((sun + 0.18) / 0.46), cloudX, cloudY, base, top, cloud,
    storm, rain, east, north, vertical };
}
