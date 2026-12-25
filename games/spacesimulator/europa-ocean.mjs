import { clamp } from './departure.mjs';

// Metres from the bore. East, north and depth map to THREE (x, -depth, -y).
export const BORE = { x: 0, y: 0, depth: 4 };
export const BERTH = { x: 24, y: 98, depth: 60 };
export const VENT = { x: 26, y: 102, depth: 62, radius: 2.1 };
export const CHIMNEYS = [
  VENT, { x: 17, y: 110, depth: 66, radius: 1.6 }, { x: 35, y: 99, depth: 58, radius: 3.1 },
  { x: 29, y: 115, depth: 64, radius: 1.4 }, { x: -27, y: 87, depth: 55, radius: 2.6 },
];
export const CAVE_START = 30, CAVE_END = 70, CAVE_DEPTH = 53;
export const CAVE_LANES = [0, -50, 55];
export const SUB_RADIUS = 1.2;

// A different bore cuts a different section through the ridge. The bore
// survives winching and launch, so the very same map can be rebuilt in replay.
export function oceanSeed(icePath = '') {
  let seed = 127;
  for (const turn of icePath) seed = (seed * 31 + turn.charCodeAt(0)) % 65521;
  return seed;
}

/** Folded mountain ranges flank a deep trough along the central crossing. */
export function seabedDepth(seed, x, y) {
  const phase = seed * 0.013;
  const fold = x + 7 * Math.sin(y / 16 + phase) + 3 * Math.sin((x - y) / 8);
  const ridges = Math.abs(Math.cos(fold / 18 + phase)) ** 4;
  const peaks = 0.64 + 0.36 * Math.cos(y / 11 - x / 25 + phase);
  const rock = 4 * Math.sin(x / 7 + phase) * Math.sin(y / 8) + 1.6 * Math.cos(y / 3 + x / 4);
  const relief = clamp((Math.abs(x) - 36) / 22, 0, 1) * clamp((Math.abs(y - 50) - 20) / 15, 0, 1);
  return 89 + rock - relief * (14 + 50 * ridges * peaks);
}

/** Elliptical passages through the rock between the two vertical cliff faces.
 * The central passage always contains the line x=0, depth=53. */
export function caveSection(seed, lane, y) {
  const phase = seed * 0.03 + lane;
  return {
    x: lane + 3.4 * Math.sin(y / 10 + phase), y,
    depth: CAVE_DEPTH + 2.5 * Math.sin(y / 8 - phase),
    rx: 14 + 1.7 * Math.cos(y / 4 + phase),
    rd: 15 + 2 * Math.sin(y / 5 + phase),
  };
}

export function caveLane(x) {
  return CAVE_LANES.find(lane => Math.abs(x - lane) < 22);
}

export const overlapsCave = (y, radius = SUB_RADIUS) => y >= CAVE_START - radius && y <= CAVE_END + radius;

export function oceanContact(seed, x, y, depth, radius = SUB_RADIUS) {
  if (depth < radius) return 'Ice';
  if (depth + radius > seabedDepth(seed, x, y)) return 'Seabed';
  if (overlapsCave(y, radius)) {
    const lane = caveLane(x);
    if (lane === undefined) return 'Rock';
    const cave = caveSection(seed, lane, clamp(y, CAVE_START, CAVE_END));
    if (((x - cave.x) / (cave.rx - radius)) ** 2 + ((depth - cave.depth) / (cave.rd - radius)) ** 2 > 1) return 'Rock';
  }
  for (const vent of CHIMNEYS) {
    if (depth + radius > vent.depth && (x - vent.x) ** 2 + (y - vent.y) ** 2 < (radius + vent.radius) ** 2) return 'Chimney';
  }
  return '';
}

export const separation = (a, b) => Math.hypot(a.x - b.x, a.y - b.y, a.depth - b.depth);
export const subPosition = f => ({ x: f.subX, y: f.subY, depth: f.subDepth });
// Enough line to reach the vent even through the long western passage.
export const TETHER_LENGTH = 205;

/** The line pays out through the passage the sub actually took. */
export function subTether(f) {
  const points = [{ x: 0, y: 0, depth: 0 }];
  if (f.subY >= CAVE_START) points.push({ x: f.subLane, y: CAVE_START, depth: CAVE_DEPTH });
  if (f.subY >= CAVE_END) points.push({ x: f.subLane, y: CAVE_END, depth: CAVE_DEPTH });
  points.push(subPosition(f));
  let length = 0;
  for (let i = 1; i < points.length; i++) length += separation(points[i - 1], points[i]);
  return { points, length, taut: length >= TETHER_LENGTH };
}

export const PING_RANGE = 92, PING_SECONDS = 2;
export const pingRadius = f => PING_RANGE * f.subPulse / PING_SECONDS;

// Store integer ping origins as an immutable string. Replaying a snapshot
// reconstructs both the permanent map and the last expanding wavefront.
export function sonarPulses(f) {
  if (!f.subPings) return [];
  const origins = f.subPings.split(';');
  return origins.map((origin, i) => {
    const [x, y, depth] = origin.split(',').map(Number);
    return { x, y, depth, radius: i === origins.length - 1 ? pingRadius(f) : PING_RANGE };
  });
}

/** Test any floor, wall or chimney vertex against the surveyed volume. */
export function sonarMapped(pulses, x, y, depth) {
  return pulses.some(p => (p.x - x) ** 2 + (p.y - y) ** 2 + (p.depth - depth) ** 2 <= p.radius ** 2);
}
