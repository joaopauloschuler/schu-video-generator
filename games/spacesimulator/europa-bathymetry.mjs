import { CAVE_END, CAVE_LANES, CAVE_START, CHIMNEYS, caveSection, seabedDepth } from './europa-ocean.mjs';

const TAU = Math.PI * 2;
const SIDES = 64;

// The cliff and tunnel share their boundary vertices. Each annulus runs
// from the actual ellipse to one rectangle in the surrounding rock face.
export function caveRing(seed, lane, y, angle) {
  const section = caveSection(seed, lane, y);
  const c = Math.cos(angle), s = Math.sin(angle);
  const rim = y === CAVE_START || y === CAVE_END;
  const relief = rim ? 0 : 0.19 * Math.sin(17 * angle + y) + 0.12 * Math.cos(9 * angle - y * 1.8);
  return { x: section.x + (section.rx + relief) * c, y, depth: section.depth + (section.rd + relief) * s };
}

function cave(patch, seed, lane, west, east) {
  patch(SIDES, CAVE_END - CAVE_START, 1, (u, v) => {
    const { x, y, depth } = caveRing(seed, lane, CAVE_START + v * (CAVE_END - CAVE_START), u * TAU);
    return [x, -depth, -y];
  });
  for (const y of [CAVE_START, CAVE_END]) {
    patch(SIDES, 23, 0, (u, v) => {
      const angle = u * TAU;
      const { x, depth } = caveRing(seed, lane, y, angle);
      const c = Math.cos(angle), s = Math.sin(angle), r = 1 / Math.max(Math.abs(c), Math.abs(s));
      const edgeX = (east + west + (east - west) * c * r) / 2;
      const edgeDepth = 50 + 55 * s * r;
      const relief = Math.sin(Math.PI * v) * (0.32 * Math.sin(x + depth + v * 30) + 0.13 * Math.cos(x * 8 + v * 81));
      return [x + (edgeX - x) * v, -depth + (depth - edgeDepth) * v, -y + relief];
    });
  }
}

function chimney(patch, vent) {
  // Bladed mineral deposits around an open throat, cooling down the flanks.
  const { x, y, depth, radius } = vent;
  patch(52, 48, 3, (u, v) => {
    const angle = u * TAU;
    const flute = Math.sin(9 * angle) * Math.sin(21 * angle + 5 * v);
    const lip = Math.min(1, v * 12);
    const r = radius * lip * (0.76 + 0.13 * v + 0.12 * flute + 0.06 * Math.sin(22 * v + angle * 5));
    const drop = Math.max(0, v - 0.1) ** 2 * 51 + 0.79 * (1 - lip) + 0.27 * (1 + flute) * lip;
    return [x + Math.cos(angle) * r, -depth - drop, -y + Math.sin(angle) * r, Math.exp(-drop * 0.48)];
  });
}

/** Indexed patches in world metres. Only the bore seed changes the geometry. */
export function bathymetry(seed) {
  const positions = [], indices = [], surface = [];
  function patch(columns, rows, kind, sample) {
    const first = positions.length / 3;
    for (let j = 0; j <= rows; j++) for (let i = 0; i <= columns; i++) {
      const [x, y, z, heat = 0] = sample(i / columns, j / rows);
      positions.push(x, y, z);
      surface.push(kind, heat);
      if (i && j) {
        const a = first + j * (columns + 1) + i, b = a - columns - 1;
        indices.push(b - 1, b, a, b - 1, a, a - 1);
      }
    }
  }
  // Denser samples around the crossing. Include the longest legal tether
  // plus a fog-length margin so neither horizon ends in an exposed edge.
  const axis = t => (t - 0.5) * 344 + Math.sign(t - 0.5) * 276 * (2 * t - 1) ** 6;
  patch(200, 200, 0, (u, v) => {
    const x = axis(u), y = axis(v) + 45;
    return [x, -seabedDepth(seed, x, y), -y];
  });
  patch(146, 146, 2, (u, v) => {
    const x = axis(u), y = axis(v) + 45;
    const keel = 0.17 * Math.sin(1.7 * x - y) + 0.21 * Math.cos(y * 2.3 + Math.sin(x));
    return [x, keel, -y];
  });
  for (const lane of CAVE_LANES) {
    const west = lane < 0 ? -88 : lane ? 26 : -24;
    const east = lane < 0 ? -24 : lane ? 88 : 26;
    cave(patch, seed, lane, west, east);
  }
  for (const y of [CAVE_START, CAVE_END]) for (const side of [-1, 1]) {
    patch(1, 1, 0, (u, v) => [side * (88 + 360 * u), 5 - 110 * v, -y]);
  }
  // Close the four sides beyond visibility. Horizontal rays now sample the
  // same directional fog as the ceiling and the floor all the way to the horizon.
  for (const side of [-1, 1]) {
    patch(1, 1, 0, (u, v) => [axis(u), 5 - 110 * v, side * axis(1) - 45]);
    patch(1, 1, 0, (u, v) => [side * axis(1), 5 - 110 * v, axis(u) - 45]);
  }
  for (const vent of CHIMNEYS) chimney(patch, vent);
  return { positions, indices, surface };
}
