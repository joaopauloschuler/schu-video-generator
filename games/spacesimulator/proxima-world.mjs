import { clamp } from './departure.mjs';

// A compressed north–south transect across a hypothetical terminator.
// Coordinates in metres. Runway 18 starts in the north and points into the ice.
export const PROXIMA_PAD = { name: 'Dusk', x: -144, y: -120, radius: 7 };
export const PROXIMA_STRIP = { x: 0, y: 0, halfLength: 120, halfWidth: 18 };
export const PROXIMA_BUILD = [
  { name: 'Power', x: -108, y: -120, action: 'unfold panels' },
  { name: 'Habitat', x: -72, y: -120, action: 'inflate shelter' },
  { name: 'Lab', x: -36, y: -120, action: 'connect the lab' },
  { name: 'South end', x: 0, y: -120, action: 'set survey stakes' },
  { name: 'North end', x: 0, y: 120, action: 'pave the runway' },
];
export const PROXIMA_SITES = [
  { name: 'Ice fissure', x: 0, y: -1200, radius: 230, bit: 1, finding: 'Methane in the ice' },
  { name: 'Sun basin', x: 0, y: 1200, radius: 230, bit: 2, finding: 'Oxygen over hot rock' },
  { name: 'Dusk spring', x: -96, y: 110, radius: 10, bit: 4, finding: 'Pigments in brine' },
];

function smooth(t) {
  const x = clamp(t, 0, 1);
  return x * x * (3 - 2 * x);
}

/** The strip, landing ellipse and camp share a flat basalt shelf. */
export function proximaHeight(x, y) {
  const shelf = smooth((Math.max(Math.abs(x + 64) - 135, Math.abs(y) - 175)) / 310);
  const spine = Math.sin(x / 94 + 1.7 * Math.cos(y / 130));
  const rubble = Math.sin(y / 12 - x / 13) + Math.cos(x / 5 + y / 7);
  return shelf * (4 + 19 * spine ** 4 + 9 * Math.sin(y / 63) ** 2 + 0.7 * rubble);
}

/** Fixed stellar elevation in degrees. Light and ice vary smoothly across the terminator. */
export function proximaLight(x, y) {
  const elevation = 42 * Math.tanh(y / 1260);
  const daylight = smooth((elevation + 24) / 52);
  const ice = smooth((-y + 32 * Math.sin(x / 70) - 270) / 510);
  const zone = y > 440 ? 'Day' : y < -440 ? 'Night' : 'Twilight';
  return { zone, daylight, ice, elevation };
}

/** The habitat receiver predicts particle fronts. Deep night lies in the planet's shadow. */
export function proximaFlare(f) {
  const phase = (f.flareTime + 55) % 80;
  const active = f.base >= 2 && phase >= 72;
  const warning = f.base >= 2 && phase >= 60 && !active;
  const shelter = PROXIMA_BUILD[1];
  const sheltered = f.y <= -600 || (f.base >= 2 && f.stage !== 'proximaFlight' &&
    Math.hypot(f.x - shelter.x, f.y - shelter.y) <= 22);
  return { warning, active, sheltered, seconds: (active ? 80 : 72) - phase };
}
