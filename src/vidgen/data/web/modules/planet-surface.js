// vidgen/planet-surface · Distances in metres, angles in degrees. Unit [x,y,z]
// directions use space-bodies axes. Keep them in double precision down to the ground.
import {chord, clamp, craterField, impact, mix, noise, ramp, seedKey} from "./planet-noise.js";

export const VERSION = 1;
export const MARS_RADIUS = 3389500;
export const MARS_SEED = 15;

const {abs, cos, sin, sqrt} = Math;
const RAD = Math.PI / 180;
const dot = (a, b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
const combine = (a, u, b, v) => [a[0]*u + b[0]*v, a[1]*u + b[1]*v, a[2]*u + b[2]*v];
function unit(a) {
  const k = 1 / sqrt(dot(a, a));
  return [a[0]*k, a[1]*k, a[2]*k];
}

/** Latitude north, longitude east, with +X at (0, 0) and +Y at the north pole. */
export function onGlobe(lat, lon) {
  if (abs(lat) === 90) return [0, Math.sign(lat), 0];
  const r = cos(lat * RAD);
  return [r * cos(lon * RAD), sin(lat * RAD), -r * sin(lon * RAD)];
}

/** [Latitude, longitude], using the prime meridian at either pole. */
export function latLon([x, y, z]) {
  const h = Math.hypot(x, z);
  return [Math.atan2(y, h) / RAD, h ? Math.atan2(-z, x) / RAD : 0];
}

/** Sparse cube cells for metre-scale searches, including across poles and the date line.
 * Insert one item at a time, as one or more consecutive padded chords. */
export function surfaceGrid(radius,spacing) {
  const cells = new Map(), scale = radius/spacing, stride = 2*Math.ceil(scale)+8;
  const key = (x,y,z) => (x*stride+y)*stride+z;
  const empty = [];
  function insert(item,a,b,padding) {
    const lo = a.map((v,j) => Math.floor(Math.min(v,b[j])*scale-padding/spacing));
    const hi = a.map((v,j) => Math.floor(Math.max(v,b[j])*scale+padding/spacing));
    for (let x = lo[0]; x <= hi[0]; x++) for (let y = lo[1]; y <= hi[1]; y++) {
      for (let z = lo[2]; z <= hi[2]; z++) {
        const id = key(x,y,z), list = cells.get(id);
        if (!list) cells.set(id,[item]);
        else if (list.at(-1) !== item) list.push(item);
      }
    }
  }
  const lookup = q => cells.get(key(Math.floor(q[0]*scale),Math.floor(q[1]*scale),Math.floor(q[2]*scale))) ?? empty;
  return {insert,lookup};
}

/** Local axes as in space-land.placeFrame. East × north points outwards. */
export function tangentFrame(up) {
  const [x, y, z] = up, h = Math.hypot(x, z);
  const c = h ? x / h : 1, s = h ? -z / h : 0;
  const east = [-s, 0, -c], north = [-y*c, h, y*s];
  return {up, east, north, south: [y*c, -h, -y*s]};
}

/** Unit tangent for a compass bearing clockwise from north. */
export function headingVector(up, degrees) {
  const {east, north} = tangentFrame(up);
  return combine(east, sin(degrees * RAD), north, cos(degrees * RAD));
}

/** Follow a great circle by a signed distance, parallel transporting a unit tangent. */
export function advance(up, forward, metres, radius = MARS_RADIUS) {
  const angle = metres / radius, c = cos(angle), s = sin(angle);
  const next = unit(combine(up, c, forward, s));
  const tangent = combine(forward, c, up, -s);
  return {up: next, forward: unit(combine(tangent, 1, next, -dot(next, tangent)))};
}

function along(up, tangent, angle) {
  return combine(up, cos(angle), tangent, sin(angle));
}

/** Apply an east/north displacement in the start's tangent plane along a great circle. */
export function offsetDirection(up, eastM, northM, radius = MARS_RADIUS) {
  const length = Math.hypot(eastM, northM);
  if (!length) return up.slice();
  const {east, north} = tangentFrame(up);
  return unit(along(up, combine(east, eastM / length, north, northM / length), length / radius));
}

/** Shortest arc length. Half-angle chords retain precision near both 0 and π. */
export function distance(a, b, radius = MARS_RADIUS) {
  return 2 * radius * Math.atan2(Math.hypot(a[0]-b[0], a[1]-b[1], a[2]-b[2]),
    Math.hypot(a[0]+b[0], a[1]+b[1], a[2]+b[2]));
}

// OpenGL cube faces in space-bodies order. Increasing v then u gives outward winding.
const FACES = [
  [[1, 0, 0], [0, 0, -1], [0, -1, 0]], [[-1, 0, 0], [0, 0, 1], [0, -1, 0]],
  [[0, 1, 0], [1, 0, 0], [0, 0, 1]], [[0, -1, 0], [1, 0, 0], [0, 0, -1]],
  [[0, 0, 1], [1, 0, 0], [0, -1, 0]], [[0, 0, -1], [-1, 0, 0], [0, -1, 0]],
];

/** Face 0…5 (+X, −X, +Y, −Y, +Z, −Z), u,v in [−1,1]. Can reuse an output array. */
export function faceDirection(face, u, v, out = [0, 0, 0]) {
  const basis = FACES[face], k = 1 / sqrt(1 + (u*u + v*v));
  for (let i = 0; i < 3; i++) out[i] = (basis[0][i] + u*basis[1][i] + v*basis[2][i]) * k;
  return out;
}

/** Recover cube coordinates. Ties on shared edges go to X before Y before Z. */
export function cubeFace(up) {
  const x = abs(up[0]), y = abs(up[1]), z = abs(up[2]);
  const axis = x >= y && x >= z ? 0 : y >= z ? 1 : 2;
  const face = axis * 2 + (up[axis] < 0 ? 1 : 0), k = abs(up[axis]);
  return {face, u: dot(up, FACES[face][1]) / k, v: dot(up, FACES[face][2]) / k};
}

// Synthetic relief. Landforms stay at fixed coordinates as the seed changes
// the erosion, impact fields and weathering around them.
export const MARS_SITES = Object.freeze([
  {id: "rift", name: "Marineris Narrows", lat: -11.9984, lon: -70.0006, heading: 80},
  {id: "olympus", name: "Olympus Caldera", lat: 18.6496, lon: -133.0696, heading: 270},
  {id: "gale", name: "Gale Twin Rings", lat: -4.8598, lon: 137.4004, heading: 70},
  {id: "dunes", name: "Syrtis Dunes", lat: 9.0014, lon: 66.9992, heading: 115},
  {id: "hellas", name: "Hellas Basin", lat: -41.9984, lon: 69.9984, heading: 340},
  {id: "ice", name: "Boreal Ice Shelf", lat: 84.9996, lon: 156.001, heading: 185},
].map(Object.freeze));

const rift = tangentFrame(onGlobe(-12, -70)), hellas = onGlobe(-42, 70);
const syrtis = onGlobe(9, 67), gale = onGlobe(-5.4, 137.8);
const twins = onGlobe(-4.86, 137.4);
const smallTwin = offsetDirection(twins, 1050, 350);
const olympus = onGlobe(18.65, -133.8), ascraeus = onGlobe(11.8, -104);
const pavonis = onGlobe(0.8, -113.4), arsia = onGlobe(-8.35, -120.1);

/** Broad volcanic cone with a stepped summit caldera. All lengths in metres. */
export function shield(up, summit, radius, height, roughness, bodyRadius = MARS_RADIUS) {
  const d = chord(up, summit, bodyRadius) / radius;
  if (d > 1.2) return 0;
  const r = d * (1 + roughness * 0.035);
  const cone = ramp(1, 0.12, r) * 0.91 + ramp(0.95, 0.87, r) * 0.09;
  const caldera = 0.16 * ramp(0.135, 0.091, r) + 0.045 * ramp(0.074, 0.055, r);
  return (cone - caldera) * height;
}

function canyon(up, folds, erosion) {
  // Reject the far hemisphere before projecting to the rift's local axes.
  if (dot(up, rift.up) < 0.8) return 0;
  const x = dot(up, rift.east) * MARS_RADIUS, y = dot(up, rift.north) * MARS_RADIUS;
  if (abs(x) > 1820000 || abs(y) > 350000) return 0;
  const shift = 65000*sin(x/239000) + 14000*sin(x/51000) + 2100*sin(x/9700);
  const bank = y - shift + (5400*folds + 630*erosion) * ramp(0, 18000, abs(x));
  const width = 26000 + 23000*(1 - cos(x/217000)) + 4100*folds;
  const main = ramp(width, 0.08*width, abs(bank));
  const gorge = ramp(2250, 480, abs(bank + 470*sin(x/2400) + 175*erosion));
  const branch = ramp(18000, 2000, abs(bank - 85000*sin(x/465000) - 52000));
  return ramp(1820000, 1300000, abs(x)) * (6400*main + 1050*gorge + 2700*branch*(1-main));
}

function terrain(up, seed, out) {
  // Rotate the lattice off the geographic axes. These three rows are orthonormal.
  const x = MARS_RADIUS * (2*up[0] - 2*up[1] + up[2]) / 3;
  const y = MARS_RADIUS * (up[0] + 2*up[1] + 2*up[2]) / 3;
  const z = MARS_RADIUS * (-2*up[0] - up[1] + 2*up[2]) / 3;
  const key = seedKey(seed);
  const plate = noise(x, y, z, 1280000, key);
  const plains = noise(x, y, z, 348000, key+1);
  const hills = noise(x + 124000*plate, y, z, 83000, key+2);
  const folds = noise(x, y + 15300*hills, z, 20100, key+3);
  const erosion = noise(x, y, z + 3250*folds, 5100, key+4);
  const ridges = noise(x + 880*erosion, y, z, 1200, key+5);
  const north = ramp(-0.26, 0.43, up[1] + 0.34*plate + 0.16*plains);
  const ice = ramp(0.963, 0.992, abs(up[1]) + 0.014*plains + 0.006*hills + 0.002*folds);
  const basalt = ramp(1100000, 205000, chord(up, syrtis, MARS_RADIUS) + 235000*hills + 65000*folds);
  const lava = shield(up, olympus, 310000, 22600, folds)
    + shield(up, ascraeus, 235000, 15800, folds)
    + shield(up, pavonis, 195000, 12600, folds)
    + shield(up, arsia, 242000, 14500, folds);
  const chasm = canyon(up, folds, erosion);
  const basin = chord(up, hellas, MARS_RADIUS) / 1240000 + 0.027*hills;
  const galeD = chord(up, gale, MARS_RADIUS);
  const impacts = 10000*impact(basin) + 3600*impact(galeD / 99000)
    + 3700*ramp(28500, 1200, galeD) + 107*impact(chord(up, twins, MARS_RADIUS) / 920)
    + 63*impact(chord(up, smallTwin, MARS_RADIUS) / 555);
  const age = (1 - 0.7*north) * (1 - ice) * (1 - 0.85*ramp(0, 6600, chasm + lava));
  const craters = craterField(x, y, z, 210000, key+6, MARS_RADIUS) + craterField(y, z, x, 23000, key+7, MARS_RADIUS)
    + craterField(z, x, y, 2650, key+8, MARS_RADIUS) + craterField(x, y, z, 320, key+9, MARS_RADIUS);
  const highlands = ramp(-0.49, 0.58, hills + 0.28*plains + 0.17*folds);
  const roughness = 0.33 + 0.85*highlands;
  let h = 1850 - 5650*north + 1640*plate + 990*plains + 740*hills + 1550*ice;
  h += lava - chasm + impacts + craters*age;
  h += roughness * (420*folds + 207*erosion + 92*(0.36 - sqrt(ridges*ridges + 0.004)));

  const outcrop = noise(x, y + 195*ridges, z, 280, key+10);
  const drift = noise(x, y, z + 61*outcrop, 79, key+11);
  const gravel = noise(x + 9*drift, y, z, 18, key+12);
  const stones = noise(x, y, z, 4.3, key+13);
  const grit = noise(x, y, z, 1.1, key+14);
  const sand = (1 - ice) * Math.max(basalt, ramp(-0.17, 0.53, folds - 0.53*erosion));
  const rock = clamp(0.29 + 0.39*highlands + 0.39*outcrop + 0.24*gravel - 0.38*sand);
  const wave = sin(0.057*x + 0.037*z + 2.8*outcrop + 1.25*drift);
  const dunes = sand * (2.8*wave + 0.64*wave*wave + 0.31*sin(0.22*y - 0.16*z + 4*drift));
  h += dunes + roughness * (14*outcrop + 3.4*drift + 0.79*gravel);
  h += (0.42 + rock) * (0.21*stones + 0.044*grit);

  if (out) {
    const dark = clamp(0.92*basalt + 0.76*ramp(0.15, 0.71, -plains + 0.48*hills + 0.16*folds)
      + 0.33*ramp(4300, 7200, chasm) + 0.24*ramp(1000, 12000, lava));
    const dust = clamp(0.5 + 0.31*erosion + 0.19*drift + 0.16*wave*sand + 0.1*gravel + 0.08*stones);
    const value = (0.74 + 0.52*dust) * (1 - 0.32*rock);
    const iceValue = Math.min(value, 1 / 0.89);
    out.height = h;
    out.dark = dark;
    out.ice = ice;
    out.sand = sand;
    out.rock = rock;
    out.r = mix(value * mix(0.63, 0.112, dark), 0.89*iceValue, ice);
    out.g = mix(value * mix(0.158 + 0.107*dust, 0.055, dark), 0.85*iceValue, ice);
    out.b = mix(value * mix(0.055 + 0.049*dust, 0.043, dark), 0.82*iceValue, ice);
  }
  return h;
}

/** Signed height above the Mars sphere, given a unit direction and 32-bit seed. */
export function marsHeight(up, seed = MARS_SEED) {
  return terrain(up, seed, null);
}

/** Height, linear RGB albedo (r,g,b), and dark, ice, sand and rock weights in [0,1]. */
export function marsSurface(up, seed = MARS_SEED, out = {}) {
  terrain(up, seed, out);
  return out;
}

/** Surface plus outward normal in body axes and slope (rise/run) at a metre-scale reach. */
export function marsGround(up, seed = MARS_SEED, reach = 1) {
  return groundAt(up, reach, MARS_RADIUS, marsSurface(up, seed), point => marsHeight(point, seed));
}

/** Estimate a radial surface normal and slope by sampling heights one reach away in metres. */
export function groundAt(up, reach, radius, surface, height) {
  if (!(Number.isFinite(reach) && reach > 0)) throw new RangeError("Ground needs a positive sampling distance");
  // Differentiate in fixed body axes, then project to the tangent plane.
  // A compass-aligned stencil would spin with longitude at either pole.
  const step = reach / radius, span = 2*step*(radius + surface.height);
  const gradient = [0, 0, 0];
  for (let i = 0; i < 3; i++) {
    const point = up.slice();
    point[i] = up[i] + step;
    const high = height(unit(point));
    point[i] = up[i] - step;
    gradient[i] = (high - height(unit(point))) / span;
  }
  const tangent = combine(gradient, 1, up, -dot(up, gradient));
  surface.normal = unit(combine(up, 1, tangent, -1));
  surface.slope = sqrt(dot(tangent, tangent));
  return surface;
}

/** Bind a radial terrain(up, seed, out) to one world. Return metres and, if out
 * is supplied, write linear r,g,b and rock in [0,1]. Relief bounds |height|.
 * On liquid worlds return the contact surface and write depth in metres, zero on land.
 * A buried ocean uses spec.oceanDepth(up, seed) in metres below the ice. */
export function defineWorld(spec, terrain) {
  const {seed, radius} = spec;
  const height = up => terrain(up, seed, null);
  function surface(up, out = {}) {
    out.height = terrain(up, seed, out);
    return out;
  }
  const depth = spec.liquid ? up => surface(up).depth : () => 0;
  const floor = spec.liquid ? up => {
    const sample = surface(up);
    return sample.height - sample.depth;
  } : height;
  return Object.freeze({
    ...spec, ...(spec.oceanDepth && {oceanDepth: up => spec.oceanDepth(up, seed)}),
    depth, floor, isLiquid: up => depth(up) > 0, sites: Object.freeze(spec.sites.map(Object.freeze)),
    climate: Object.freeze(spec.climate), height, surface,
    ground: (up, reach = 1) => groundAt(up, reach, radius, surface(up), height),
    withSeed: next => defineWorld({...spec, seed: next}, terrain),
  });
}

export const MARS = defineWorld({
  id: "mars", name: "Mars", radius: MARS_RADIUS, gravity: 3.71, seed: MARS_SEED, relief: 40000, sites: MARS_SITES,
  climate: {air: {like: "mars", density: 1.85, absorb: [0, .013, .031]}, preset: "mars",
    light: 1.24, sunSize: .21, elevation: 26, dust: .65, solarDaySeconds: 88775, rotationSeconds: 88643,
    minC: -107, maxC: 18, pressureKPa: .61, scaleHeight: 11100, lapseRate: 2.5, windMps: 9},
}, terrain);
