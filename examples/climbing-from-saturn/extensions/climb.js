// Climbing from Saturn: one continuous flight from inside Saturn's clouds to its rings, drawn from song time alone.
//
// Each scene of video.yaml opens this page with `data.shot` (a key of SHOTS) and `data.bar` (the bar it starts on,
// from 0: it must be the shot's own, a check that video.yaml and this table agree). Song time is T = bar x BAR + t, and
// every picture is a function of T: the camera's height, latitude, place and aim (pose()), the words. The scenes only
// split the render; the camera never cuts. The picture's brightness never follows the music.
//
// Three pictures of one world, crossfaded by the camera's height (OUTER_FADE) or laid over each other:
// - inside the atmosphere (the place's own frame, metres: x east, y up, z south, the origin on the deepest level drawn,
//   LEVEL0, under the place at 30 S): vidgen/space-air with an air built here from Saturn's hydrogen (AIR), the cloud
//   decks of vidgen/space-clouds at the heights the thermochemical models predict (DECKS), the rings traced over the sky
//   with their measured profile (RING_FRAG), the stars (vidgen/space-sky). The air and the decks stand on a sphere (the
//   1-bar level at 30 S); flying north, the camera keeps its height over the 1-bar level of the oblate planet;
// - from space (the planet's frame, Saturn radii, the pole +y): vidgen/space-bodies' oblate Saturn (the rings' shadow
//   on its globe from its ring texture, which holds this film's profile; its own ring meshes hidden) and the same ring
//   tracer without the gas (RING_SPACE_FRAG: the globe's shadow on the rings), the stars;
// - the ring layer close up (metres round the camera's landing on the A ring, its up the rings' south pole: buildNear,
//   ported from an earlier ring film of the owner's, all of it in this file): clumps of ice, sprites and the layer's
//   bed, drawn over the far picture with the depth cleared.
// The route (bars 1-based): the climb at 30 S to 150 km (bars 1-25); north under the rings' arch at 150 km to 18 S
// (25-30); up out of the gas toward the rings' sunlit south face, the camera's up turning from the planet's vertical to
// the rings' south pole (30-38); down to 30 m over the A ring's middle plane (bar 38.5); the skim outward; the turn back
// (39.5-47) to Saturn rising over its rings. The Sun stands 26.7 degrees south of the ring plane (the southern midsummer,
// as in 2032: the south face, the one the camera stays on, is the sunlit one) at 18:00 local solar time (90 degrees west
// of the meridian): 13 degrees up in the west-southwest at 30 S.
//
// Taste rules kept in code: the camera moves smoothly (each track a monotone curve, the aim eased; no cut); in the gas it
// yaws to the right and trucks to its right, so stars and clouds both slide left on screen (the wind blows to the left
// as well); the turn back over the rings is to the right; the rings, the planet or its limb are in every frame once the
// camera is out of the gas.
import * as THREE from "three";
import {FullScreenQuad} from "three/addons/postprocessing/Pass.js";
import {air, AIR_GLSL} from "vidgen/space-air";
import {clouds, giantSky} from "vidgen/space-clouds";
import {planet} from "vidgen/space-bodies";
import {spaceSky} from "vidgen/space-sky";
import {Finish} from "vidgen/three-finish";
import {smoothstep, clamp, hash as mhash} from "vidgen/music-time";

// ---------- pure: begin (numbers; tools/profile.mjs reads this block) ----------
// ---------- the grid: 72 BPM, 4/4: a bar is 10/3 s (100 frames at 30 fps); 54 bars = 180 s ----------
export const BPM = 72, BAR = 240 / BPM, BARS = 54;
const RAD = Math.PI / 180;

// ---------- Saturn (NASA fact sheet; see the README's science table) ----------
export const RS = 60268e3;             // equatorial radius at 1 bar, metres
export const RP = 54364e3;             // polar radius at 1 bar
export const FLAT = 1 - RP / RS;       // 0.098
export const LAT = -30;                // the place: 30 degrees south (planetocentric)
// the 1-bar level's distance from the middle at that latitude (the oblate figure): 58,614 km
export const R1 = RS * RP / Math.hypot(RP * Math.cos(LAT * RAD), RS * Math.sin(LAT * RAD));

// ---------- the climb's numbers: temperature, pressure and height ----------
// Heights are measured from the 1-bar level (positive up). The temperature profile: 134 K at 1 bar and 84 K at 0.1 bar
// (NASA fact sheet); below 1 bar a dry adiabat of hydrogen and helium, T ~ p^0.29 (a model: 214 K at 5 bar); over the
// tropopause the stratosphere warms to ~140 K at 1 mbar (Cassini CIRS, rounded). Gravity at 30 S: 9.9 m/s^2 (GM/r^2 with
// the J2 term, less the spin's pull: derived); mean molecular weight 2.07. So the scale height at 1 bar is 54 km here
// (59.5 km at the equator, where gravity is weaker: the fact sheet's value).
export const GAS = {R: 8314.46, mu: 2.07, g: 9.9};
export function tempAt(p) {                   // p in bar -> K
  if (p >= 1) return 134 * Math.pow(p, 0.29);
  const lp = Math.log10(p), pts = [[0, 134], [-1, 84], [-2, 105], [-3, 140], [-6, 145], [-9, 420]];
  for (let i = 0; i + 1 < pts.length; i++) { const [a, ta] = pts[i], [b, tb] = pts[i + 1]; if (lp <= a && lp >= b) return ta + (tb - ta) * (lp - a) / (b - a); }
  return 420;
}
// the hypsometric table: height (m) at ln p, from 20 bar to 1 nanobar
const PROFILE = (() => {
  const n = 3000, a = Math.log(20), b = Math.log(1e-9), out = {lnp: new Float64Array(n + 1), z: new Float64Array(n + 1)};
  let z = 0;
  // integrate from 1 bar both ways
  const zAt = (lnp) => { const m = 400, s = lnp / m; let acc = 0; for (let i = 0; i < m; i++) { const l = s * (i + 0.5); acc -= GAS.R * tempAt(Math.exp(l)) / (GAS.mu * GAS.g) * s; } return acc; };
  for (let i = 0; i <= n; i++) { const l = a + (b - a) * i / n; out.lnp[i] = l; out.z[i] = zAt(l); }
  return out;
})();
/** The height (m, from the 1-bar level) of the pressure p (bar). */
export function heightOf(p) {
  const l = Math.log(p), t = PROFILE.lnp, z = PROFILE.z;
  for (let i = 0; i + 1 < t.length; i++) if (l <= t[i] && l >= t[i + 1]) return z[i] + (z[i + 1] - z[i]) * (l - t[i]) / (t[i + 1] - t[i]);
  return NaN;
}
/** The pressure (bar) at the height z (m, from the 1-bar level). */
export function pressureAt(zm) {
  const t = PROFILE.lnp, z = PROFILE.z;
  for (let i = 0; i + 1 < z.length; i++) if (zm >= z[i] && zm <= z[i + 1]) return Math.exp(t[i] + (t[i + 1] - t[i]) * (zm - z[i]) / (z[i + 1] - z[i]));
  return NaN;
}
export const H1 = GAS.R * 134 / (GAS.mu * GAS.g);   // the scale height at 1 bar here, metres (54.4 km)

// ---------- the layers (heights from the 1-bar level, metres; pressures from the models and observations) ----------
// The thermochemical models predict, from the top down: ammonia ice condensing at 1.8 bar, ammonium hydrosulfide at
// 5.7 bar, water around 20 bar (Atreya et al. 1999, as quoted by Fletcher et al. 2018). Hazes: a tropospheric haze from the
// tropopause down to the first deck, a stratospheric haze at 1-90 mbar (Fletcher et al. 2018). Each deck's top is chosen
// (a look: real decks thin out upward). The deepest level drawn is LEVEL0: the air and the decks stand on it.
export const LEVEL0 = -100e3;
export const LAYERS = {
  nh4sh: {base: LEVEL0 + 500, top: -86e3, name: "ammonium hydrosulfide cloud", note: "predicted, from 5.7 bar"},
  nh3: {base: heightOf(1.8), top: 5e3, name: "ammonia ice cloud", note: "from 1.8 bar"},
  haze: {base: 10e3, top: heightOf(0.1), name: "tropospheric haze"},
  strat: {base: heightOf(0.09), top: heightOf(0.001), name: "stratospheric haze", note: "1–90 mbar"},
};

// ---------- the route: the camera's height (m, from the 1-bar level / over the cloud tops) at song time T ----------
// One flight in five parts (bars 1-based):
//   1-25   the climb at 30 S: from between the decks, up through the ammonia deck (out of its top on bar 15), to the
//          tropopause (bar 23) and on to 150 km, where it levels off (bar 25.5);
//   25-30  north under the rings at 150 km, from 30 S to 18 S: the rings' arch rises overhead (the flight sped up);
//   30-38  up to the rings: out of the gas, outward and north toward the ring plane, which the camera nears on its sunlit
//          south face; the camera's "up" turns from the planet's vertical to the rings' south pole, so the rings that
//          were overhead become the floor; it comes down over the B ring, the Cassini Division and the inner A ring;
//   38-40  skimming the A ring 30 m over its middle plane, outward, moving with the ring's orbit;
//   40-45  the turn: the camera yaws right through 180 degrees and looks back: Saturn rising over its rings; the camera
//          drifts on outward (backward now) to the end.
// The height is a monotone cubic in asinh(z / 50 km) through keyframes up to bar 30: linear through the clouds; it holds
// 150 km from bar 25.5 to 30. From bar 30 the camera's way to the rings is the distance still to go outward, REACH (a
// monotone cubic in asinh(distance / 10 m)), keyed with its distance under the ring plane (UNDER): far out it covers
// tens of thousands of km a second, and near the rings its speed shrinks with its height over them, so the rings below
// pass at a steady few heights a second; it ends on the ring's radius (RING_AT) with no speed, where the skim's own
// slow drift takes over (SKIM).
export const RING_AT = 2.12;                              // where the camera comes down: the inner A ring (Saturn radii)
export const H_LAND = (RING_AT - 1) * RS;                 // its height over the equator's 1-bar level (67,500 km)
export const LEVEL = 150e3;                               // the flight north under the rings
export const RISE = 29 * BAR;                             // bar 30: up from 150 km toward the rings
export const LAND = 37.5 * BAR;                           // bar 38.5: down at SKIM.height over the ring plane
export const CLIMB = [
  [0, -83e3], [5 * BAR, -72e3], [11 * BAR, -38e3], [14 * BAR, LAYERS.nh3.top - 1000], [22 * BAR, heightOf(0.1)], [24.5 * BAR, LEVEL],
  [RISE, LEVEL], [RISE + BAR, LEVEL]];
// the way still to go outward to RING_AT (m) against song time, and the distance under the ring plane (m) wanted then
export const REACH = [[RISE - BAR, H_LAND - LEVEL], [RISE, H_LAND - LEVEL], [30.5 * BAR, H_LAND - 1.5e6], [32 * BAR, H_LAND - 1.0e7],
  [33.5 * BAR, 2.5e7], [35 * BAR, 1.5e6], [36.5 * BAR, 2.0e4], [LAND, 0], [LAND + BAR, 0]];
export const UNDER = [[RISE, null], [30.5 * BAR, 15.5e6], [32 * BAR, 8.0e6], [33.5 * BAR, 3.5e6], [35 * BAR, 4.0e5], [36.5 * BAR, 3.0e3], [LAND, 30]];
const SQ = 50e3, fwd = (z) => Math.asinh(z / SQ), back = (y) => SQ * Math.sinh(y);
// a monotone cubic through keyframes [x, y] (Fritsch-Carlson): no overshoot, no stop at a keyframe unless it is a turn
export function monotone(keys, f = (y) => y, g = (y) => y) {
  const x = keys.map((k) => k[0]), y = keys.map((k) => f(k[1])), n = x.length, d = [], m = new Array(n);
  for (let i = 0; i + 1 < n; i++) d.push((y[i + 1] - y[i]) / (x[i + 1] - x[i]));
  m[0] = d[0]; m[n - 1] = d[n - 2];
  for (let i = 1; i + 1 < n; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : 3 * (x[i + 1] - x[i - 1]) / ((2 * x[i + 1] - x[i] - x[i - 1]) / d[i - 1] + (x[i + 1] + x[i] - 2 * x[i - 1]) / d[i]);
  return (T) => {
    if (T <= x[0]) return g(y[0] + m[0] * (T - x[0]));
    if (T >= x[n - 1]) return g(y[n - 1] + m[n - 1] * (T - x[n - 1]));
    let i = 0; while (T > x[i + 1]) i++;
    const h = x[i + 1] - x[i], s = (T - x[i]) / h, s2 = s * s, s3 = s2 * s;
    return g((2 * s3 - 3 * s2 + 1) * y[i] + (s3 - 2 * s2 + s) * h * m[i] + (-2 * s3 + 3 * s2) * y[i + 1] + (s3 - s2) * h * m[i + 1]);
  };
}
// the skim: SKIM.height over the ring plane, drifting outward at SKIM.speed (eased in over a bar from the landing's standstill)
export const SKIM = {height: 30, speed: 7};
export const skimDist = (T) => { const u = Math.max(0, T - LAND); return SKIM.speed * (u < BAR ? u * u / (2 * BAR) : u - BAR / 2); };
const climbAt = monotone(CLIMB, fwd, back), reachAt = monotone(REACH, (x) => Math.asinh(x / 10), (y) => 10 * Math.sinh(y));
export const heightAt = (T) => (T <= RISE ? climbAt(T) : T <= LAND ? H_LAND - reachAt(T) : H_LAND + skimDist(T));

// The latitude: 30 S through the climb (the camera's truck moves it a little), then north. Its track is a monotone
// cubic in q = ln(sin(-latitude)), which is the logarithm of the camera's distance under the ring plane over its
// distance from the middle: it falls by equal factors as the camera comes down to the rings. UNDER's keys are the
// distances wanted under the ring plane (the latitude follows from the height at each key).
export const LAT_NORTH = -18;                             // the flight under the rings ends here (bar 30)

// ---------- the Sun ----------
// 26.73 degrees south of the ring plane (Saturn's obliquity: the southern solstice), 90 degrees west of the place's
// meridian (18:00 local solar time; the Sun is still 13 degrees up: it is summer here). In the planet's
// frame (the pole +y, the place's meridian toward +z, east +x), then turned into the place's frame.
export const SUN_DECL = -26.73, SUN_HOUR = -90;
export const SUN_PLANET = [Math.cos(SUN_DECL * RAD) * Math.sin(SUN_HOUR * RAD), Math.sin(SUN_DECL * RAD), Math.cos(SUN_DECL * RAD) * Math.cos(SUN_HOUR * RAD)];
// the place's frame -> the planet's: a turn about x by 90 - LAT degrees (the place's up is the planet's [0, sin LAT, cos LAT])
const TILT = (90 - LAT) * RAD;
export const toPlanet = (v) => [v[0], v[1] * Math.cos(TILT) - v[2] * Math.sin(TILT), v[1] * Math.sin(TILT) + v[2] * Math.cos(TILT)];
export const toPlace = (v) => [v[0], v[1] * Math.cos(TILT) + v[2] * Math.sin(TILT), -v[1] * Math.sin(TILT) + v[2] * Math.cos(TILT)];
export const SUN_PLACE = toPlace(SUN_PLANET);
export const POLE_PLACE = toPlace([0, 1, 0]);            // [0, -0.5, -0.866]: north is -z, under the northern horizon
export const SUN_DISTANCE = 9.537;                        // AU (mean)
export const SUN_RADIUS = 0.2665 / SUN_DISTANCE;          // degrees: 0.028 (a disc 0.056 degrees across)
export const SUN_LIGHT = 1 / (SUN_DISTANCE * SUN_DISTANCE);

// ---------- the camera at song time T ----------
// Heading 0 north, 90 east; pitch up from the camera's own horizontal. Inside the gas the camera yaws right and trucks to
// its right (toward heading 50, at 1.5 km/s, easing to a stop by bar 25): the tiny Sun (upper left) and the rings'
// western arch (upper right) are both in the picture over the deck; then it turns to the north and tilts up to the
// arch, and flies north under it. From bar 30 its orientation turns (one rotation, a slerp: a pitch down with no roll)
// to the rings' own: facing outward along the ring plane, its up the rings' south pole (the sunlit face is under it),
// looking down at the rings by RING_PITCH; from bar 40 it yaws right through 180 degrees (YAW) and looks back at
// Saturn. Each track is a monotone curve through its keys, and each blend is eased: no stop, no jump.
const HEADING = monotone([[0, 262], [14 * BAR, 272], [20 * BAR, 290], [26 * BAR, 356], [27.5 * BAR, 362], [29 * BAR, 368], [31.5 * BAR, 400], [54 * BAR, 400]]);
const PITCH = monotone([[0, 0], [8 * BAR, 5], [9.5 * BAR, 9], [11.3 * BAR, 34], [13 * BAR, 12], [14 * BAR, 5], [17 * BAR, 3], [22 * BAR, 6], [26 * BAR, 23], [29 * BAR, 27.9], [54 * BAR, 27.9]]);
const FOV = monotone([[0, 58], [14 * BAR, 58], [17 * BAR, 54], [22 * BAR, 58], [26 * BAR, 64], [29 * BAR, 68], [30.5 * BAR, 74], [32.5 * BAR, 70], [34.5 * BAR, 62], [LAND, 58], [46 * BAR, 54], [54 * BAR, 52]]);
// the rings' orientation: down from the ring plane's horizon by RING_PITCH degrees (negative: up), turned right by YAW
const RING_PITCH = monotone([[29 * BAR, 58], [31 * BAR, 58], [33 * BAR, 50], [34.5 * BAR, 32], [36 * BAR, 13], [LAND, 7], [38.5 * BAR, 6], [46 * BAR, -7], [54 * BAR, -8]]);
const YAW = monotone([[0, 40], [32 * BAR, 40], [36 * BAR, 0], [38.5 * BAR, 0], [46 * BAR, 180], [54 * BAR, 183]]);
export const TO_RINGS = [30.5 * BAR, 34.5 * BAR];         // the slerp from the local orientation to the rings'
// rising out of the gas (from bar 30), the local aim rides LIMB_ABOVE degrees over the horizon's dip: the limb stays low
// in the picture with the rings' arch over it, until the turn to the rings' orientation takes over
export const LIMB_ABOVE = 32;         // the slerp from the local orientation to the rings'
const TRUCK = {heading: 50, speed: 1500, ease: [20 * BAR, 24 * BAR]};
const ease = (s) => { const u = Math.min(1, Math.max(0, s)); return u * u * u * (u * (u * 6 - 15) + 10); };
const within = (w, T) => ease((T - w[0]) / (w[1] - w[0]));
const norm = (v) => { const l = Math.hypot(v[0], v[1], v[2]); return [v[0] / l, v[1] / l, v[2] / l]; };
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
// orientations as quaternions [x, y, z, w]: from a forward and an up (the camera looks down its -z, up its +y), and back
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
function quatOf(forward, up) {
  const z = norm(forward.map((x) => -x)), x = norm(cross(up, z)), y = cross(z, x);
  const m00 = x[0], m11 = y[1], m22 = z[2], tr = m00 + m11 + m22;
  let q;
  if (tr > 0) { const k = 0.5 / Math.sqrt(tr + 1); q = [(y[2] - z[1]) * k, (z[0] - x[2]) * k, (x[1] - y[0]) * k, 0.25 / k]; }
  else if (m00 > m11 && m00 > m22) { const k = 2 * Math.sqrt(1 + m00 - m11 - m22); q = [0.25 * k, (y[0] + x[1]) / k, (z[0] + x[2]) / k, (y[2] - z[1]) / k]; }
  else if (m11 > m22) { const k = 2 * Math.sqrt(1 + m11 - m00 - m22); q = [(y[0] + x[1]) / k, 0.25 * k, (z[1] + y[2]) / k, (z[0] - x[2]) / k]; }
  else { const k = 2 * Math.sqrt(1 + m22 - m00 - m11); q = [(z[0] + x[2]) / k, (z[1] + y[2]) / k, 0.25 * k, (x[1] - y[0]) / k]; }
  return q;
}
function qslerp(a, b, s) {
  let c = a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3];
  if (c < 0) { b = b.map((v) => -v); c = -c; }
  if (c > 0.99999) return a.map((v, i) => v + (b[i] - v) * s);
  const w = Math.acos(c), ka = Math.sin((1 - s) * w) / Math.sin(w), kb = Math.sin(s * w) / Math.sin(w);
  return a.map((v, i) => v * ka + b[i] * kb);
}
function axesOf(q) {
  const [x, y, z, w] = q.map((v) => v / Math.hypot(...q));
  const up = [2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x)];
  const back = [2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)];
  return {forward: back.map((v) => -v), up};
}
/** The oblate 1-bar level's distance from the middle (m) at a planetocentric latitude (degrees). */
export const surfaceR = (lat) => RS * RP / Math.hypot(RP * Math.cos(lat * RAD), RS * Math.sin(lat * RAD));
// the truck: 1.5 km/s toward heading 50 until bar 21, slowing evenly to a stop by bar 25 (m east, m north)
function truck(T) {
  const [a, b] = TRUCK.ease, u = Math.min(T, b);
  const s = TRUCK.speed * (u <= a ? u : a + (u - a) - (u - a) * (u - a) / (2 * (b - a)));
  return [Math.sin(TRUCK.heading * RAD) * s, Math.cos(TRUCK.heading * RAD) * s];
}
// the latitude track (see UNDER): q = ln sin(-latitude), keyed from bar 25 (where the truck has stopped)
const LATQ = (() => {
  const lat0 = LAT + truck(TRUCK.ease[1])[1] / R1 / RAD, q = (lat) => Math.log(Math.sin(-lat * RAD));
  const keys = [[TRUCK.ease[1] - BAR, q(lat0)], [TRUCK.ease[1], q(lat0)], [UNDER[0][0], q(LAT_NORTH)]];
  for (const [T, d] of UNDER.slice(1)) { const r = RS + heightAt(T); keys.push([T, Math.log(d / r)]); }
  keys.push([LAND + BAR, keys[keys.length - 1][1]]);
  return monotone(keys);
})();
/** The camera's latitude (planetocentric degrees, negative south) at song time T. */
export function latitudeAt(T) {
  if (T <= TRUCK.ease[1]) return LAT + truck(T)[1] / R1 / RAD;
  return -Math.asin(Math.exp(LATQ(Math.min(T, LAND + BAR)))) / RAD;
}
/** The camera at song time T.
 * pos: in the place's frame (m; the origin on LEVEL0 under the place, the planet's middle at [0, -(R1 + LEVEL0), 0]),
 *   for the picture inside the gas: its air and decks stand on a sphere (the 1-bar level at 30 S, R1), so the camera is
 *   put at its height over the 1-bar level over that sphere, in its true direction from the middle;
 * centre: its true place (m) from the planet's middle in the place's axes, on the oblate planet (the rings, the globe);
 * P: the same in the planet's frame, Saturn radii; forward, up (unit, the place's axes); fov (vertical, degrees);
 * z: the height over the 1-bar level (m); lat (degrees); under: the distance under the ring plane (m, south);
 * rho: the distance from the planet's axis (m). */
export function pose(T) {
  const z = heightAt(T), lat = latitudeAt(T), a = (lat - LAT) * RAD, R0 = R1 + LEVEL0, [te] = truck(T);
  const rot = (v) => [v[0], v[1] * Math.cos(a) + v[2] * Math.sin(a), -v[1] * Math.sin(a) + v[2] * Math.cos(a)];
  const inner = rot([te, R1 + z, 0]), centre = rot([te, surfaceR(lat) + z, 0]);
  const pos = [inner[0], inner[1] - R0, inner[2]];
  const P = toPlanet(centre).map((x) => x / RS);
  const radial = norm(inner);
  const head = HEADING(T) * RAD, h0 = rot([Math.sin(head), 0, -Math.cos(head)]), k = dot(h0, radial);
  const flat = norm(h0.map((x, i) => x - k * radial[i]));                      // the heading in the camera's own horizontal
  const dip = Math.acos(Math.min(1, R1 / (R1 + Math.max(z, 0)))) / RAD;          // how far the horizon lies under the level
  const pitch = (T < RISE ? PITCH(T) : LIMB_ABOVE - dip) * RAD;
  const fIn = norm(flat.map((x, i) => x * Math.cos(pitch) + radial[i] * Math.sin(pitch)));
  const uIn = norm(cross(cross(fIn, radial), fIn));
  const out = {pos, centre, P, fov: FOV(T), z, lat, under: -P[1] * RS, rho: Math.hypot(P[0], P[2]) * RS};
  const s = within(TO_RINGS, T);
  if (s <= 0) return {...out, forward: fIn, up: uIn};
  // the rings' orientation (the planet's frame): outward along the ring plane, up the south pole, yawed and pitched
  const eOut = norm([P[0], 0, P[2]]), eUp = [0, -1, 0], eRight = cross(eOut, eUp);
  const yaw = YAW(T) * RAD, pd = RING_PITCH(T) * RAD;
  const hz = eOut.map((x, i) => x * Math.cos(yaw) + eRight[i] * Math.sin(yaw));
  const fR = toPlace(hz.map((x, i) => x * Math.cos(pd) - eUp[i] * Math.sin(pd)));
  const uR = toPlace(hz.map((x, i) => x * Math.sin(pd) + eUp[i] * Math.cos(pd)));
  if (s >= 1) return {...out, forward: fR, up: uR};
  const {forward, up} = axesOf(qslerp(quatOf(fIn, uIn), quatOf(fR, uR), s));
  return {...out, forward, up};
}

// the outer picture's share: 0 under 600 km, 1 over 1,500 km (eased in the logarithm of the height)
export const OUTER_FADE = [600e3, 1500e3];
// the inside picture's exposure closes by INNER_CLOSE stops between these heights (as the view widens from the haze to
// the planet's limb), so the decks seen from above meet the planet drawn from space at the crossfade
export const INNER_CLOSE = {stops: 1.5, from: 150e3, to: 700e3};
export const innerGain = (z) => Math.pow(2, -INNER_CLOSE.stops * ease((z - INNER_CLOSE.from) / (INNER_CLOSE.to - INNER_CLOSE.from)));
export const outerShare = (z) => ease((Math.log(Math.max(z, 1)) - Math.log(OUTER_FADE[0])) / (Math.log(OUTER_FADE[1]) - Math.log(OUTER_FADE[0])));

// ---------- the lightning under the camera: when each flash begins (song seconds) ----------
// Groups of one to three flashes from the first bar until the camera nears the ammonia deck, placed on the
// sixteenths of the score's grid from a fixed table of numbers (no clock, no random source): the same film every time.
export const FLASHES = (() => {
  const out = [], h = (k) => { const x = Math.sin(k * 91.7 + 13.1) * 43758.5453; return x - Math.floor(x); };
  for (let k = 0, T = 0.3 * BAR; T < 10.1 * BAR; k++) {
    const n = 1 + Math.floor(h(k) * 3);
    for (let j = 0; j < n; j++) out.push(T + j * (0.14 + 0.3 * h(k * 7 + j + 0.5)));
    T += BAR / 16 * Math.round(5 + 9 * h(k + 0.25));
  }
  return out;
})();
// the picture's exposure against song time (a camera's eye, a look): open in the dark depths, a white flare as the
// camera breaks out of the ammonia deck (bar 15) that settles in about two seconds. The picture's brightness never
// follows the music.
export const BREAK = 14 * BAR, FLARE = 1.4;
export function eye(T, z) {
  const deep = 1 + 0.9 * (1 - ease((z + 60e3) / 50e3));
  const flare = FLARE * (T < BREAK ? ease((T - BREAK + 3) / 3) : Math.exp(-(T - BREAK) / 0.7));
  const fog = 1 + 1.0 * ease((z + 31e3) / 8e3) * (1 - ease((z + 10e3) / 10e3));       // inside the ammonia deck the eye opens
  const day = 1 - 0.34 * ease((z - 2e3) / 6e3) * (1 - ease((z - 60e3) / 90e3));   // over the bright deck the eye closes a little
  return deep * fog * day * (1 + Math.max(0, flare));
}

// ---------- the shots: the scenes of video.yaml (bar from 0, bars) ----------
export const SHOTS = {
  deep: {bar: 0, bars: 8},          // under the ammonia deck: the ammonium hydrosulfide deck below, the title
  cloud: {bar: 8, bars: 6},         // up into the ammonia deck
  haze: {bar: 14, bars: 8},         // out of its top on bar 15; up through the haze to the tropopause
  under: {bar: 22, bars: 7},        // to 150 km; north under the rings' arch
  rise: {bar: 29, bars: 8},         // up out of the gas to the rings; down onto them
  over: {bar: 37, bars: 7},         // skimming the A ring; the turn begins
  back: {bar: 44, bars: 6},         // Saturn over its rings
  coda: {bar: 50, bars: 4},         // still skimming; the end card
};
// ---------- pure: end ----------

// ---------- the rings: radius (Saturn radii) -> optical depth and colour (as in the owner's earlier ring film) ----------
// D 1.110-1.236 (very faint; drawn ~10x too bright), C 1.239-1.527 (0.05-0.15, plateaus to ~0.4), B 1.527-1.951 (1 to
// over 3), the Cassini Division 1.951-2.025 (~0.1, the Huygens gap at its inner edge), A 2.025-2.267 (0.65 -> 0.4, the
// Encke gap at 2.214, 325 km wide), F at 2.326 (narrow). Published values rounded (Colwell et al. 2009; Cuzzi et al. 2009).
export const RING_IN = 1.11, RING_OUT = 2.34;
const hash = (i, k) => { const s = Math.sin(i * 127.1 + k * 311.7) * 43758.5453; return s - Math.floor(s); };
const vn = (x, k) => { const i = Math.floor(x), f = x - i, u = f * f * (3 - 2 * f); return hash(i, k) * (1 - u) + hash(i + 1, k) * u; };
const clamp01 = (x) => Math.min(1, Math.max(0, x));
export function ringTau(r) {
  let t = 0;
  if (r >= 1.11 && r < 1.236) t = 0.012 * (0.6 + 0.8 * vn(r * 300, 1));
  else if (r >= 1.239 && r < 1.527) t = 0.08 + 0.06 * smoothstep(1.45, 1.52, r) + 0.3 * (vn(r * 90, 2) > 0.62 ? 1 : 0) * (r > 1.35 ? 1 : 0);
  else if (r >= 1.527 && r < 1.951) t = (1.1 + 1.5 * smoothstep(1.53, 1.66, r)) * (1 - 0.35 * smoothstep(1.88, 1.95, r)) + 0.8 * smoothstep(1.72, 1.76, r) * (1 - smoothstep(1.86, 1.9, r));
  else if (r >= 1.951 && r < 2.025) t = r < 1.96 ? 0 : 0.1 + 0.06 * vn(r * 400, 3);
  else if (r >= 2.025 && r < 2.267) t = (0.65 + (0.42 - 0.65) * smoothstep(2.03, 2.26, r)) * (Math.abs(r - 2.214) < 0.0027 ? 0 : 1);
  else if (Math.abs(r - 2.326) < 0.0012) t = 0.5;
  if (t > 0.05) t *= Math.max(0.15, 1 + 0.8 * (vn(r * 140, 6) - 0.5) + 0.6 * (vn(r * 900, 4) - 0.5) + 0.4 * (vn(r * 2600, 5) - 0.5));   // ringlets
  return Math.max(0, t);
}
export function ringTint(r) {
  const dark = [0.30, 0.28, 0.26], bright = [0.78, 0.68, 0.55], a = [0.69, 0.61, 0.51], dust = [0.42, 0.38, 0.34];
  if (r < 1.236) return dust;
  if (r < 1.527) return dark.map((x, i) => x + (bright[i] - x) * smoothstep(1.48, 1.53, r));
  if (r < 1.951) { const k = 0.9 + 0.2 * vn(r * 60, 7); return bright.map((x) => x * k); }
  if (r < 2.025) return dark.map((x) => x * 1.15);
  return a;
}
function profileData(n, sub) {
  const d = new Uint8Array(n * 4);
  for (let i = 0; i < n; i++) {
    let tau = 0; const r0 = RING_IN + (RING_OUT - RING_IN) * i / n, dr = (RING_OUT - RING_IN) / n;
    for (let k = 0; k < sub; k++) tau += ringTau(r0 + dr * (k + 0.5) / sub) / sub;
    const c = ringTint(r0 + dr / 2);
    for (let j = 0; j < 3; j++) d[4 * i + j] = Math.round(255 * Math.sqrt(clamp01(c[j])));
    d[4 * i + 3] = Math.round(255 * clamp01(tau / 4));
  }
  return d;
}
// the body's ring texture: the module's 1024 texels replaced by this profile's 4096 (18 km each)
function useRealRings(body) {
  const n = 4096, tex = new THREE.DataTexture(profileData(n, 4), n, 1, THREE.RGBAFormat, THREE.UnsignedByteType);
  tex.magFilter = THREE.LinearFilter; tex.minFilter = THREE.LinearMipmapLinearFilter; tex.generateMipmaps = true;
  tex.wrapS = tex.wrapT = THREE.ClampToEdgeWrapping; tex.needsUpdate = true;
  const old = body.rings.texture;
  for (const u of [body.uniforms, body.rings.back.material.uniforms, body.rings.front.material.uniforms]) { u.uRing.value = tex; u.uRings.value.z = n; }
  body.rings.texture = tex; old.dispose();
}
// in the planet's shadow the rings are lit only by the planet's own light (Saturnshine): a share of the sunlight, a look
const RING_SHINE = 0.03;
// the rings seen from inside the gas: traced per pixel against the ring plane, single scattering on the lit or the unlit
// face, the planet's shadow (the oblate globe), hidden behind the globe up to the cloud tops (the sphere the air and the
// decks are drawn on), dimmed and reddened by the gas on the line of sight (as in the owner's earlier ring film)
const RING_FRAG = /* glsl */`
${AIR_GLSL}
#define SHINE ${RING_SHINE.toFixed(3)}
varying vec3 vD;
uniform vec3 uPos; uniform vec3 uPole; uniform float uFlat, uCloudR, uGain; uniform sampler2D uProfile; uniform vec2 uSpan;
float ball(vec3 p, vec3 d, vec3 n) {
  vec3 pp = p + n * dot(p, n) * (1.0 / uFlat - 1.0), dd = d + n * dot(d, n) * (1.0 / uFlat - 1.0);
  float a = dot(dd, dd), b = dot(pp, dd), c = dot(pp, pp) - 1.0, disc = b * b - a * c;
  if (disc < 0.0) return -1.0;
  float s = (-b - sqrt(disc)) / a; return s > 0.0 ? s : -1.0;
}
void main() {
  vec3 d = normalize(vD), s = normalize(uAirSun), n = uPole;
  float dn = dot(d, n), pn = dot(uPos, n);
  if (abs(dn) < 1e-6) discard;
  float t = -pn / dn; if (t <= 0.0) discard;
  float bq = dot(uPos, d), disc = bq * bq - dot(uPos, uPos) + uCloudR * uCloudR;
  if (disc > 0.0 && bq < 0.0) discard;
  vec3 X = uPos + t * d; float r = length(X);
  float u = (r - uSpan.x) / (uSpan.y - uSpan.x); if (u < 0.0 || u > 1.0) discard;
  vec4 p = texture2D(uProfile, vec2(u, 0.5)); float tau = p.a * 4.0; if (tau <= 0.0) discard;
  float mu = max(abs(dn), 0.01), mu0 = max(abs(dot(s, n)), 0.01);
  float lit = ball(X, s, n) > 0.0 ? 0.0 : 1.0;
  float same = sign(pn) * sign(dot(s, n)), P = 1.3;
  float I = same > 0.0 ? 0.25 * P * mu0 / (mu0 + mu) * (1.0 - exp(-tau * (1.0 / mu + 1.0 / mu0)))
    : (abs(mu0 - mu) < 1e-3 ? 0.25 * P * tau / mu * exp(-tau / mu) : 0.25 * P * mu0 / (mu0 - mu) * (exp(-tau / mu0) - exp(-tau / mu)));
  vec3 T = exp(-airTau(uAirGeo.y, dot(d, normalize(uAirUp))));
  if (bq < 0.0) T *= smoothstep(0.0, 0.004, sqrt(max(-disc, 0.0)));
  vec3 col = p.rgb * p.rgb * 1.6 * I * max(lit, SHINE) * uAirLight * T * uGain;
  gl_FragColor = vec4(col, (1.0 - exp(-tau / mu)) * dot(T, vec3(0.3333)));
}`;

// the rings from space, the same profile and the same scattering, drawn over the planet: hidden where the oblate globe
// stands in front of them, in the globe's shadow where the line to the Sun crosses it; the planet's own ring meshes are
// hidden (their shadow on the globe stays: vidgen/space-bodies draws it from the same texture)
const RING_SPACE_FRAG = /* glsl */`
#define SHINE ${RING_SHINE.toFixed(3)}
varying vec3 vD;
uniform vec3 uPos, uPole, uSun, uLight; uniform float uFlat; uniform sampler2D uProfile; uniform vec2 uSpan;
float ball(vec3 p, vec3 d, vec3 n) {
  vec3 pp = p + n * dot(p, n) * (1.0 / uFlat - 1.0), dd = d + n * dot(d, n) * (1.0 / uFlat - 1.0);
  float a = dot(dd, dd), b = dot(pp, dd), c = dot(pp, pp) - 1.0, disc = b * b - a * c;
  if (disc < 0.0) return -1.0;
  float s = (-b - sqrt(disc)) / a; return s > 0.0 ? s : -1.0;
}
// the globe's shadow at X (the Sun toward s): 0 in it, 1 out of it, the edge soft Saturn radii wide (the true penumbra, about
// 100 km at the rings, is under a pixel from where the whole planet is seen: the edge is softened by a pixel and no more)
float shade(vec3 X, vec3 s, vec3 n, float soft) {
  vec3 pp = X + n * dot(X, n) * (1.0 / uFlat - 1.0), dd = normalize(s + n * dot(s, n) * (1.0 / uFlat - 1.0));
  float b = dot(pp, dd); if (b > 0.0) return 1.0;
  return smoothstep(1.0 - soft, 1.0 + soft, length(pp - dd * b));
}
void main() {
  vec3 d = normalize(vD), s = normalize(uSun), n = uPole;
  float dn = dot(d, n), pn = dot(uPos, n);
  if (abs(dn) < 1e-7) discard;
  float t = -pn / dn; if (t <= 0.0) discard;
  float hit = ball(uPos, d, n); if (hit > 0.0 && hit < t) discard;
  vec3 X = uPos + t * d; float r = length(X);
  float u = (r - uSpan.x) / (uSpan.y - uSpan.x); if (u < 0.0 || u > 1.0) discard;
  vec4 p = texture2D(uProfile, vec2(u, 0.5)); float tau = p.a * 4.0; if (tau <= 0.0) discard;
  float mu = max(abs(dn), 0.003), mu0 = max(abs(dot(s, n)), 0.01);
  float lit = shade(X, s, n, max(fwidth(r) * 1.5, 0.002));
  float same = sign(pn) * sign(dot(s, n)), P = 1.3;
  float I = same > 0.0 ? 0.25 * P * mu0 / (mu0 + mu) * (1.0 - exp(-tau * (1.0 / mu + 1.0 / mu0)))
    : (abs(mu0 - mu) < 1e-3 ? 0.25 * P * tau / mu * exp(-tau / mu) : 0.25 * P * mu0 / (mu0 - mu) * (exp(-tau / mu0) - exp(-tau / mu)));
  vec3 col = p.rgb * p.rgb * 1.6 * I * max(lit, SHINE) * uLight;
  gl_FragColor = vec4(col, 1.0 - exp(-tau / mu));
}`;
const BOX_VERT = "varying vec3 vD; void main() { vD = position; gl_Position = projectionMatrix * vec4(mat3(viewMatrix) * position, 1.0); gl_Position.z = 0.0; }";
const OVER = {blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor, blendSrcAlpha: THREE.OneFactor, blendDstAlpha: THREE.OneMinusSrcAlphaFactor};
function profileTexture() {
  // mipmapped: where a pixel spans more than a narrow ring (the F ring, 140 km) it reads the mean, not dashes
  const n = 2048, tex = new THREE.DataTexture(profileData(n, 6), n, 1, THREE.RGBAFormat);
  tex.magFilter = THREE.LinearFilter; tex.minFilter = THREE.LinearMipmapLinearFilter; tex.generateMipmaps = true; tex.needsUpdate = true;
  return tex;
}

// ---------- the air: Saturn's hydrogen and helium, built here ----------
// Rayleigh scattering of the gas: per molecule of H2 about 1.0e-27 cm^2 at 550 nm (from hydrogen's refractivity,
// (n - 1) = 1.39e-4 at STP: (1.39 / 2.93)^2 = 0.22 of the Earth's air's 4.6e-27); a column over 1 bar of p / (m g) =
// 3.0e26 molecules per cm^2 (mean molecular weight 2.07, g 9.9 m/s^2), 96 % of them H2 (helium scatters ~15 times less):
// zenith optical depth 0.29 at 550 nm over the 1-bar level, as lambda^-4 0.15 at 650 nm and 0.64 at 450 nm. The model
// is one scale height (H1, the one at 1 bar) over LEVEL0, scaled so the column over the 1-bar level is right. A little
// haze in the gas and a weak blue-green absorber (the haze's unknown colouring agent) are a look; the hazes and clouds
// themselves are DECKS.
const TAU1 = [0.15, 0.29, 0.64];
const OVER0 = Math.exp(-LEVEL0 / H1);                    // the column over LEVEL0 against the column over 1 bar (6.3)
export const AIR = {air: {rayleigh: TAU1.map((x) => x * OVER0), haze: [0.05, 0.05, 0.05], absorb: [0.0, 0.03, 0.08], height: H1 / (R1 + LEVEL0), forward: 0.7, glow: [0, 0, 0]},
  radius: R1 + LEVEL0, ground: [0.02, 0.02, 0.02]};

// the sunlight on the rings seen from space, in the outer picture's units (matched by eye to the rings drawn inside the gas
// at the crossfade: OUTER_FADE)
const RING_LIGHT = [1.0, 0.95, 0.86];

// the lightning's look: each flash a glow in the lowest deck (its place: buildInner)
const STORM = {radius: 30000, power: 0.38, color: [0.82, 0.86, 1.0]};

let S = {};

// ---------- inside: the air, the decks, the rings over the sky ----------
function buildInner() {
  const R = S.R, scene = new THREE.Scene(), D = S.dbg;
  scene.background = new THREE.Color(0x000000);
  const cam = new THREE.PerspectiveCamera(58, S.W / S.H, 5, 4e9);
  const stars = spaceSky(R, {seed: 23, look: "natural", brightness: D.stars ?? 0.9}); scene.add(stars.object);
  const sky = air(R, D.air ? {...AIR, air: {...AIR.air, ...D.air}} : AIR, {sun: SUN_PLACE, stars, scene, sunSize: SUN_RADIUS, light: SUN_LIGHT, ev: Math.log2(1 / SUN_LIGHT) + (D.ev ?? 0), exposure: "film", quality: "standard", ...(D.common ?? {})});
  scene.add(sky.object);
  const H = H1, base = giantSky("saturn", {scale: H, latitude: LAT, squeeze: 1, radius: R1 + LEVEL0});
  const at = (z) => z - LEVEL0;                            // a height from the 1-bar level -> over LEVEL0
  const main = base.decks.find((d) => d.name === "main");
  const L = LAYERS;
  const decks = [
    {type: "stratus", name: "nh4sh", base: at(L.nh4sh.base), top: at(L.nh4sh.top), cover: 0.9, size: 30000, stretch: 5, fronts: 0, puff: 0.3, rise: 0.5, floor: 0.3, weather: 0.4,
      density: 10 / (L.nh4sh.top - L.nh4sh.base), color: [0.55, 0.3, 0.16]},
    {type: "stratus", name: "nh3", base: at(L.nh3.base), top: at(L.nh3.top), cover: 1, size: 26000, stretch: 6, fronts: 0, puff: 0.25, rise: 0.4, floor: 0.85, soft: 0.12, fray: 0.08, weather: 0.35,
      density: 9 / (L.nh3.top - L.nh3.base), color: [0.82, 0.6, 0.32], stripes: main.stripes},
    {type: "cirrus", name: "haze", base: at(L.haze.base), top: at(L.haze.top), cover: 0.7, size: 90000, stretch: 10, fronts: 0, weather: 0.3,
      density: 0.05 / (L.haze.top - L.haze.base), color: [0.9, 0.78, 0.58]},
    {type: "cirrus", name: "strat", base: at(L.strat.base), top: at(L.strat.top), cover: 0.8, size: 160000, stretch: 12, fronts: 0, weather: 0.2,
      density: 0.02 / (L.strat.top - L.strat.base), color: [0.9, 0.84, 0.72]},
  ].map((d) => ({...d, ...((D.decks ?? {})[d.name] ?? {})}));
  // the wind blows toward heading 80 (to the left of every heading the camera faces): far slower than the camera's truck
  const weather = clouds(R, sky, {decks, floor: base.floor, seed: 21, wind: 60, direction: 80, quality: D.quality ?? "standard",
    lightning: {times: FLASHES, seed: 5, ...STORM, ...(D.storm ?? {})}, ...(D.clouds ?? {})});
  scene.add(weather.object);
  // each flash is put ahead of the camera, 90 to 220 km away and within 38 degrees of where it faces, at the module's own
  // height in the lowest deck (the module scatters them all round the camera: most would be out of the picture, and one
  // under the camera would whiten the whole frame). This sets the module's own list (`_flashes`): a work-around.
  if (Array.isArray(weather._flashes)) weather._flashes = weather._flashes.map((f, k) => {
    const a = (HEADING(f.time) + 76 * (hash(k, 31) - 0.5)) * RAD, d = 90e3 + 130e3 * hash(k, 57);
    return {...f, place: [Math.sin(a) * d, f.place[1], -Math.cos(a) * d], follows: true};
  });
  // the rings over the sky (drawn before the decks: a deck over the camera hides them)
  const cloudTop = L.nh3.top - LEVEL0;
  const tex = profileTexture();
  const uniforms = {...sky.uniforms, uPos: {value: new THREE.Vector3()}, uPole: {value: new THREE.Vector3(...POLE_PLACE)}, uFlat: {value: 1 - FLAT},
    uCloudR: {value: (R1 + LEVEL0 + cloudTop) / RS}, uProfile: {value: tex}, uSpan: {value: new THREE.Vector2(RING_IN, RING_OUT)}, uGain: {value: D.ringGain ?? 1}};
  const mat = new THREE.ShaderMaterial({uniforms, vertexShader: "varying vec3 vD; void main() { vD = position; gl_Position = projectionMatrix * vec4(mat3(viewMatrix) * position, 1.0); gl_Position.z = 0.0; }",
    fragmentShader: RING_FRAG, side: THREE.BackSide, depthTest: false, depthWrite: false, toneMapped: false, transparent: true,
    blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor, blendSrcAlpha: THREE.OneFactor, blendDstAlpha: THREE.OneMinusSrcAlphaFactor});
  const rings = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), mat); rings.frustumCulled = false; rings.renderOrder = -950;
  scene.add(rings);
  return {scene, cam, sky, weather, rings: {mesh: rings, uniforms}};
}

// ---------- from space: the oblate planet with its rings (the planet's frame, Saturn radii) ----------
function buildOuter() {
  const R = S.R, scene = new THREE.Scene(), D = S.dbg;
  scene.background = new THREE.Color(0x000000);
  const cam = new THREE.PerspectiveCamera(58, S.W / S.H, 2e-5, 400);
  const stars = spaceSky(R, {seed: 23, look: "natural", brightness: D.outerStars ?? 0.6});
  const q = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), TILT);   // the place's frame -> the planet's
  stars.object.quaternion.copy(q); stars.object.traverse((o) => { o.renderOrder = -50; }); scene.add(stars.object);
  const body = planet(R, "saturn", {tilt: 0, size: D.size ?? (S.H >= 900 ? 2048 : 1024), contrast: D.contrast ?? 0.65, turbulence: 0.7, air: {like: "giant", density: D.limb ?? 4, height: D.limbH ?? H1 / RS},
    rings: {seed: 17, inner: RING_IN, outer: RING_OUT, gaps: 0, dust: 0.3}});
  useRealRings(body);
  const sun = new THREE.Vector3(...SUN_PLANET);
  body.setSun(sun, {color: [1.0, 0.95, 0.86], intensity: D.outerGain ?? 1.0});
  body.update(0, {sun});
  // ring-shine on the night side and planet-shine on the rings in shadow (as in the owner's earlier ring film)
  body.fill.direction.set(-sun.x * 0.6, -0.7, -sun.z * 0.6).normalize(); body.fill.color.setRGB(...[0.05, 0.041, 0.029].map((x) => x * (D.fill ?? 1)));
  scene.add(body.object);
  body.rings.back.visible = false; body.rings.front.visible = false;
  const uniforms = {uPos: {value: new THREE.Vector3()}, uPole: {value: new THREE.Vector3(0, 1, 0)}, uSun: {value: sun.clone()}, uLight: {value: new THREE.Vector3(...RING_LIGHT.map((x) => x * (D.outerRingGain ?? 1)))},
    uFlat: {value: 1 - FLAT}, uProfile: {value: profileTexture()}, uSpan: {value: new THREE.Vector2(RING_IN, RING_OUT)}};
  const rings = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), new THREE.ShaderMaterial({uniforms, vertexShader: BOX_VERT, fragmentShader: RING_SPACE_FRAG, side: THREE.BackSide,
    depthTest: false, depthWrite: false, toneMapped: false, transparent: true, ...OVER}));
  rings.frustumCulled = false; rings.renderOrder = 50; scene.add(rings);
  return {scene, cam, body, sun, q, rings: {mesh: rings, uniforms}};
}

// ---------- the ring layer close up (the skim), in metres (ported from an earlier ring film of the owner's) ----------
// Ring particles are not rocks: they are loose, frosty clumps of water ice that stick, break up and stick again. Three
// tiers draw the layer round the camera's way over the A ring: clumps as meshes near it (balls of ice grown onto each
// other, frost in the shader), lit sprites for the smaller ones further off, and under them the "bed": the rest of the
// layer as one sheet (ringlets along the orbit; the A ring's self-gravity wakes: streaks ~60 m apart, trailing, pitched
// ~21 degrees to the orbit: Colwell et al. 2006, Hedman et al. 2007). The layer is about 10 m thick (the pieces stand
// within 4.5 m of its middle plane). A piece is in the sun or in another's shadow by its depth in the layer (a random
// draw against the sunlight's path through the layer, the Sun 26.7 degrees over it: not a traced shadow).
// The near frame: x along the ring's orbit (backward), y the rings' south pole (the sunlit face's side: "up"), z outward
// from Saturn; the origin on the middle plane under the camera's landing (NEAR.at). Drawn after the far picture with the
// depth cleared, by a second camera (0.5 m to 40,000 km) that follows the far one.
const WAKE = {pitch: 21 * RAD, lambda: 62};
const wakeAt = (x, z) => {   // 0..1: how crowded the layer is at (x, z) metres (x along the orbit, z outward)
  const c = -x * Math.sin(WAKE.pitch) + z * Math.cos(WAKE.pitch), a = x * Math.cos(WAKE.pitch) + z * Math.sin(WAKE.pitch);
  const w = 0.5 + 0.5 * Math.sin(2 * Math.PI * c / WAKE.lambda + 1.4 * Math.sin(a / 410) + 1.1 * Math.sin(c / 173 + a / 900));
  return w * w * (3 - 2 * w);
};
const ICE_GLSL = /* glsl */`
float h31(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float n3(vec3 x) { vec3 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(h31(i), h31(i + vec3(1, 0, 0)), f.x), mix(h31(i + vec3(0, 1, 0)), h31(i + vec3(1, 1, 0)), f.x), f.y),
             mix(mix(h31(i + vec3(0, 0, 1)), h31(i + vec3(1, 0, 1)), f.x), mix(h31(i + vec3(0, 1, 1)), h31(i + vec3(1, 1, 1)), f.x), f.y), f.z); }
// frost: a soft terminator (a loose surface scatters light round its edge), the sun, Saturn-shine (warm, from the
// planet's side), the glow of the lit pieces round about, light let through a thin edge against the sun
vec3 iceShade(vec3 N, vec3 V, vec3 Ls, vec3 Lp, float lit, float ao, float tone, float glint) {
  float nl = dot(N, Ls), d = mix(max(nl, 0.0), smoothstep(-0.2, 0.75, nl), 0.4);
  vec3 sun = vec3(1.0, 0.94, 0.85) * 0.86 * d * lit;
  vec3 shine = vec3(1.0, 0.72, 0.40) * 0.28 * (0.35 + 0.65 * max(dot(N, Lp), 0.0));
  vec3 amb = vec3(0.42, 0.58, 0.90) * 0.085 + vec3(0.95, 0.84, 0.68) * 0.13 * (0.5 - 0.5 * N.y);
  float rim = pow(1.0 - max(dot(N, V), 0.0), 3.0) * (0.25 + 0.75 * max(dot(-V, Ls), 0.0)) * (0.3 + 0.7 * lit);
  return tone * (sun + (shine + amb) * ao) + vec3(0.75, 0.87, 1.0) * rim * 0.55 * ao + vec3(1.0, 0.97, 0.92) * glint * lit;
}`;
// a clump: `nb` balls of ice grown onto each other (each on the side of an earlier one), within radius 1
function clumpGeometry(seed, detail, nb) {
  const blobs = [{c: new THREE.Vector3(), r: 0.62}], v = new THREE.Vector3();
  for (let k = 1; k < nb; k++) {
    const p = blobs[Math.floor(mhash(seed * 13 + k, 91) * Math.min(k, 3))];
    const z = 2 * mhash(seed * 17 + k, 92) - 1, a = 2 * Math.PI * mhash(seed * 19 + k, 93), s = Math.sqrt(1 - z * z);
    const r = p.r * (0.42 + 0.4 * mhash(seed * 23 + k, 94));
    blobs.push({c: p.c.clone().add(v.set(s * Math.cos(a), z * 0.8, s * Math.sin(a)).multiplyScalar(p.r * 0.92)), r});
  }
  const mid = new THREE.Vector3(); let wsum = 0;
  for (const b of blobs) { mid.addScaledVector(b.c, b.r ** 3); wsum += b.r ** 3; }
  mid.multiplyScalar(1 / wsum);
  let ext = 0; for (const b of blobs) { b.c.sub(mid); ext = Math.max(ext, b.c.length() + b.r); }
  for (const b of blobs) { b.c.multiplyScalar(1 / ext); b.r /= ext; }
  const ico = new THREE.IcosahedronGeometry(1, detail), ip = ico.attributes.position;
  const pos = [], nrm = [], aos = [], P = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()], D = [0, 0, 0], A = [0, 0, 0], Nn = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()];
  blobs.forEach((b, bi) => {
    for (let t = 0; t < ip.count; t += 3) {
      for (let j = 0; j < 3; j++) {
        v.fromBufferAttribute(ip, t + j).normalize();
        const bump = 1 + 0.10 * Math.sin(4.1 * v.x + seed + bi) * Math.cos(3.3 * v.y - bi) + 0.07 * Math.sin(6.3 * v.z + 2.1 * v.x + seed * 0.7);
        Nn[j].copy(v); P[j].copy(v).multiplyScalar(b.r * bump).add(b.c);
        let deep = 1e9, ao = 1;
        blobs.forEach((o, oi) => { if (oi === bi) return; const d = P[j].distanceTo(o.c) - o.r; deep = Math.min(deep, d); ao *= clamp(0.22 + d / (0.55 * o.r), 0.22, 1); });
        D[j] = deep; A[j] = ao;
      }
      if (D[0] < -0.03 && D[1] < -0.03 && D[2] < -0.03) continue;     // inside another ball: never seen
      for (let j = 0; j < 3; j++) { pos.push(P[j].x, P[j].y, P[j].z); nrm.push(Nn[j].x, Nn[j].y, Nn[j].z); aos.push(A[j]); }
    }
  });
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute("normal", new THREE.Float32BufferAttribute(nrm, 3)); g.setAttribute("aAO", new THREE.Float32BufferAttribute(aos, 1));
  return g;
}
const CLUMP_VERT = /* glsl */`
attribute float aAO; attribute vec4 aI;
varying vec3 vO, vN, vW; varying float vAO; varying vec4 vI;
void main() {
  vO = position; vAO = aAO; vI = aI;
  vec4 w = modelMatrix * instanceMatrix * vec4(position, 1.0);
  vN = normalize(mat3(instanceMatrix) * normal); vW = w.xyz;
  gl_Position = projectionMatrix * viewMatrix * w;
}`;
const CLUMP_FRAG = /* glsl */`
uniform vec3 uSun, uShine; uniform float uGain;
varying vec3 vO, vN, vW; varying float vAO; varying vec4 vI;
${ICE_GLSL}
void main() {
  vec3 N = normalize(vN), V = normalize(cameraPosition - vW);
  // frost: bumps of two sizes on the ball (the page's units: the clump's radius is 1)
  float h = 0.68 * n3(vO * 5.0 + vI.z * 31.0) + 0.32 * n3(vO * 12.0 + vI.z * 17.0);
  vec3 dpx = dFdx(vW), dpy = dFdy(vW); float hx = dFdx(h), hy = dFdy(h);
  vec3 r1 = cross(dpy, N), r2 = cross(N, dpx); float det = dot(dpx, r1);
  float fine = 1.0 - smoothstep(0.03, 0.12, length(fwidth(vO)));
  N = normalize(N - 0.34 * fine * vI.w * (hx * r1 + hy * r2) * sign(det) / (abs(det) + 1e-9));
  // glints: a few facets of clean ice that catch the sun
  vec3 cell = floor(vO * 34.0 + vI.z * 7.0); float pick = step(0.985, h31(cell));
  vec3 fn = normalize(N + (vec3(h31(cell + 1.3), h31(cell + 2.7), h31(cell + 4.1)) - 0.5) * 1.1);
  float glint = pick * pow(max(dot(reflect(-uSun, fn), V), 0.0), 18.0) * 3.5 * (1.0 - smoothstep(0.012, 0.03, length(fwidth(vO))));
  float ao = vAO * (0.75 + 0.25 * h);
  gl_FragColor = vec4(iceShade(N, V, uSun, uShine, vI.x, ao, vI.y * (0.86 + 0.2 * h), glint) * uGain, 1.0);
}`;
const SPRITE_VERT = /* glsl */`
attribute vec4 aP; uniform float uScale;
varying vec4 vP; varying float vPx;
void main() {
  vec4 mv = viewMatrix * modelMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * mv;
  float px = 2.0 * aP.x * uScale / max(-mv.z, 0.01);
  vPx = px; vP = aP;
  gl_PointSize = clamp(px, 1.5, 400.0);
  if (px > 380.0) gl_Position = vec4(2.0, 2.0, 2.0, 1.0);          // too near to be a sprite: the meshes stand there
}`;
const SPRITE_FRAG = /* glsl */`
uniform vec3 uSunV, uShineV, uBed, uUpV; uniform float uGain;
varying vec4 vP; varying float vPx;
${ICE_GLSL}
float hs(float x) { return fract(sin(x * 127.1) * 43758.5453); }
void main() {
  vec2 q = gl_PointCoord * 2.0 - 1.0; q.y = -q.y;
  float seed = vP.y * 61.0, big = smoothstep(4.0, 9.0, vPx), best = -1.0;
  vec3 N = vec3(0.0, 0.0, 1.0);
  if (vPx > 4.0) {
    // a clump: a ball and three smaller ones grown on its sides (the nearest surface wins)
    for (int i = 0; i < 4; i++) {
      float fi = float(i);
      vec2 c = i == 0 ? vec2(0.0) : (vec2(hs(seed + fi * 1.7), hs(seed + fi * 2.9 + 4.0)) - 0.5) * 0.95;
      float r = i == 0 ? 0.6 : 0.28 + 0.22 * hs(seed + fi * 5.3 + 2.0);
      vec2 dq = q - c; float z2 = r * r - dot(dq, dq);
      if (z2 > 0.0) { float z = sqrt(z2) + (i == 0 ? 0.0 : 0.12); if (z > best) { best = z; N = vec3(dq, sqrt(z2)) / r; } }
    }
    if (best < 0.0) discard;
  } else { float rad = length(q); if (rad > 0.8) discard; N = vec3(q / 0.8, sqrt(max(1.0 - rad * rad / 0.64, 0.0))); best = 0.5; }
  float h = n3(vec3(q * 2.6, seed)) * 0.6 + n3(vec3(q * 6.5, seed + 9.0)) * 0.4;
  N = normalize(N + vec3((vec2(n3(vec3(q * 3.1, seed + 3.0)), n3(vec3(q * 3.1, seed + 5.0))) - 0.5) * 0.8 * big, 0.0));
  float ao = mix(1.0, (0.45 + 0.55 * smoothstep(0.0, 0.3, best)) * (0.7 + 0.3 * h), big);
  // the same light as the meshes', in the camera's axes
  float nl = dot(N, uSunV), d = mix(max(nl, 0.0), smoothstep(-0.2, 0.75, nl), 0.4);
  vec3 sun = vec3(1.0, 0.94, 0.85) * 0.86 * d * vP.z;
  vec3 shine = vec3(1.0, 0.72, 0.40) * 0.28 * (0.35 + 0.65 * max(dot(N, uShineV), 0.0));
  vec3 amb = vec3(0.42, 0.58, 0.90) * 0.085 + vec3(0.95, 0.84, 0.68) * 0.13 * (0.5 - 0.5 * dot(N, uUpV));
  float rim = pow(1.0 - N.z, 3.0) * (0.25 + 0.75 * max(-uSunV.z, 0.0)) * (0.3 + 0.7 * vP.z);
  vec3 col = vP.w * (0.86 + 0.2 * h) * (sun + (shine + amb) * ao) + vec3(0.75, 0.87, 1.0) * rim * 0.4 * ao;
  // under a pixel and a half the piece fades out into the bed under it (no sparkle from frame to frame, and no dark
  // patch where the pieces are drawn, seen from high over the rings)
  float a = smoothstep(0.9, 2.4, vPx);
  gl_FragColor = vec4(col * uGain * a, a);
}`;
// The bed: the rest of the layer as one sheet under the pieces. Far off (and from high above) the mean brightness of
// the lit layer with its structure: ringlets and gaps along the orbit (from 60 km down to 3 m), density waves (trains of
// ripples that tighten away from their resonance: placed at invented radii), the wakes and a grain at the pixel's own
// scale (pieces too small to draw). Near the camera: the shadowed depths of the layer, with a few lit tops. Lit as the
// far rings are (single scattering on the sunlit face, the same profile: RING_SPACE_FRAG), so the two meet where the
// bed fades out (4,000-12,000 km off).
const FLOOR_FRAG = /* glsl */`
uniform sampler2D uProfile; uniform vec2 uSpan; uniform vec3 uSunDir, uCam, uLight; uniform float uFade, uR0; varying vec3 vW;
float h1(float n) { return fract(sin(n * 127.1) * 43758.5453); }
float h2(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float n1(float x) { float i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f); return mix(h1(i), h1(i + 1.0), f); }
float n2(vec2 x) { vec2 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(h2(i), h2(i + vec2(1, 0)), f.x), mix(h2(i + vec2(0, 1)), h2(i + vec2(1, 1)), f.x), f.y); }
float hg(float g, float c) { return (1.0 - g * g) / pow(1.0 + g * g - 2.0 * g * c, 1.5); }
void main() {
  // the distance outward from the landing's orbit (the sheet is flat; the orbits are circles: x^2 / 2R)
  float rho = vW.z + vW.x * vW.x / (2.0 * (uR0 + vW.z)), fw = max(fwidth(rho), 1e-4), fx = max(fwidth(vW.x), 1e-4), fp = max(fw, fx);
  vec4 pf = texture2D(uProfile, vec2(((uR0 + rho) / 60268000.0 - uSpan.x) / (uSpan.y - uSpan.x), 0.5));
  // ringlets: plateaus and sharp-edged grooves (odd octaves), soft swells (even ones)
  float s = 0.0, a = 0.26;
  for (int k = 0; k < 13; k++) {
    float lam = 250000.0 / pow(2.6, float(k)), n = n1(rho / lam + float(k) * 13.7);
    float v = mod(float(k), 2.0) < 0.5 ? n - 0.5 : smoothstep(0.38, 0.62, n) - 0.5;
    s += a * (1.0 - smoothstep(0.12, 0.5, fw / lam)) * v;
    a *= 0.9;
  }
  // density waves: the wavelength falls as 1 / the distance from the resonance (lam = sig / d)
  for (int k = 0; k < 4; k++) {
    float x0 = -260000.0 + 150000.0 * float(k) + 40000.0 * h1(float(k) + 3.0), d = rho - x0, sig = 3.0e7 + 2.0e7 * h1(float(k) + 8.0);
    float lam = sig / max(d, 2000.0), env = smoothstep(0.0, 12000.0, d) * exp(-clamp(d, 0.0, 2.0e6) / 45000.0);
    d = clamp(d, 0.0, 4.0e5);
    s += 0.3 * env * sin(3.14159 * d * d / sig) * (1.0 - smoothstep(0.1, 0.4, fw / lam));
  }
  // the wakes: streaks along the orbit, pitched 21 degrees, ~62 m apart
  float c = -vW.x * 0.3584 + rho * 0.9336, al = vW.x * 0.9336 + rho * 0.3584;
  float wk = sin(6.28318 * c / 62.0 + 1.4 * sin(al / 410.0) + 1.1 * sin(c / 173.0 + al / 900.0));
  float wake = wk * (1.0 - smoothstep(0.12, 0.45, max(fw, fx * 0.36) / 62.0)) * (0.55 + 0.45 * n2(vec2(al / 900.0, c / 300.0)));
  // lit as the far rings are: single scattering on the sunlit face (P = 1.3, as RING_SPACE_FRAG), the structure on top
  vec3 rd = normalize(vW - uCam);
  float tau = pf.a * 4.0 * clamp(1.0 + 1.5 * s + 0.35 * wake, 0.08, 2.6), mu = max(abs(rd.y), 3e-3), mu0 = max(abs(uSunDir.y), 1e-2);
  float I = 0.25 * 1.3 * mu0 / (mu0 + mu) * (1.0 - exp(-tau * (1.0 / mu + 1.0 / mu0)));
  float lit = I * clamp(1.0 + 0.22 * wake + 1.5 * s, 0.25, 1.9);
  // near: the depths of the layer, in the shadow of the pieces above, with lit tops where the wakes crowd
  float d = length(vW - uCam), nearF = (1.0 - smoothstep(60.0, 700.0, d)) * (1.0 - smoothstep(0.5, 3.0, fp));
  float lump = smoothstep(0.5, 0.8, 0.55 * n2(vW.xz * 1.5) + 0.45 * n2(vW.xz * 4.3 + 11.0)) * (1.0 - smoothstep(0.15, 0.6, fp));
  float deep = 0.75 * hg(-0.32, dot(rd, uSunDir)) * mu0 / (mu0 + mu) * (0.16 + 0.10 * wake + 0.75 * lump * (0.6 + 0.4 * wake)) * 0.3;
  float alpha = mix(1.0 - exp(-tau / mu), 1.0, 0.85 * nearF) * uFade * (1.0 - smoothstep(4.0e6, 1.2e7, d));
  vec3 col = pf.rgb * pf.rgb * 1.6 * uLight * mix(lit, deep, nearF);
  gl_FragColor = vec4(col * alpha, alpha);
}`;
// the near frame (see above): its axes in the planet's frame and its origin (Saturn radii), from the camera's landing
function nearFrame() {
  const A = pose(LAND).P, out = norm([A[0], 0, A[2]]), up = [0, -1, 0], x = cross(up, out);
  const at = [out[0] * RING_AT, 0, out[2] * RING_AT];
  const to = (v) => [dot(v, x), dot(v, up), dot(v, out)];                      // a direction, planet -> near
  return {at, x, up, out, to, place: (P) => to(P.map((c, i) => (c - at[i]) * RS))};
}
function buildNear() {
  const D = S.dbg, F = nearFrame();
  const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(50, S.W / S.H, 0.5, 4e7);
  const sunDir = new THREE.Vector3(...F.to(SUN_PLANET)).normalize();
  const uSun = {value: sunDir}, uShine = {value: new THREE.Vector3(0, 0.12, -1).normalize()}, uGain = {value: D.nearGain ?? 1};
  const sinSun = Math.max(0.05, sunDir.y);
  // the share of the sun a piece at height y (m from the middle plane) gets: the sunlight's path through the layer above
  const litAt = (y, i) => { const p = Math.exp(-0.5 * clamp((4.5 - y) / 9) / sinSun); return mhash(i, 24) < p ? 1 : 0.04 + 0.5 * mhash(i, 25) ** 2; };
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler();
  const meshes = [];
  // the camera's way over the layer: from z = PATH[0] to PATH[1] (m outward), 30 m up; the pieces crowd along it
  const PATH = [-150, 420];
  const group = (variants, count, r0, r1, amin, base) => {
    const per = Math.ceil(count / variants.length);
    variants.forEach((geo, vi) => {
      const mat = new THREE.ShaderMaterial({uniforms: {uSun, uShine, uGain}, vertexShader: CLUMP_VERT, fragmentShader: CLUMP_FRAG});
      const mesh = new THREE.InstancedMesh(geo, mat, per), aI = new Float32Array(per * 4);
      let n = 0;
      for (let t = 0; n < per && t < per * 12; t++) {
        const i = base + vi * 100003 + t;
        const rr = r0 * Math.exp(mhash(i, 11) * Math.log(r1 / r0)), a = mhash(i, 12) * 2 * Math.PI, zc = PATH[0] + (PATH[1] - PATH[0]) * mhash(i, 28);
        const x = Math.cos(a) * rr, z = zc + Math.sin(a) * rr;
        if (mhash(i, 26) > 0.12 + 0.88 * wakeAt(x, z) ** 1.5) continue;                       // the wakes: crowded streaks, emptier lanes
        // sizes from a power law n(a) ~ a^-3 (the measured slope in most of the main rings): a = a_min / sqrt(1 - u)
        const u = mhash(i, 13), size = Math.min(4.5, amin / Math.sqrt(Math.max(1e-4, 1 - u))) * (0.8 + 0.4 * mhash(i, 14));
        const y = ((mhash(i, 15) + mhash(i, 16) + mhash(i, 27)) / 1.5 - 1) * 4.5 * (size > 2 ? 0.5 : 1);
        q.setFromEuler(e.set(mhash(i, 17) * 6.283, mhash(i, 18) * 6.283, mhash(i, 19) * 6.283));
        m4.compose(new THREE.Vector3(x, y, z), q, new THREE.Vector3(size, size * (0.85 + 0.25 * mhash(i, 20)), size));
        mesh.setMatrixAt(n, m4);
        aI.set([litAt(y, i), 0.8 + 0.2 * mhash(i, 21), mhash(i, 22), size], n * 4); n++;
      }
      mesh.count = n; mesh.instanceMatrix.needsUpdate = true; mesh.frustumCulled = false;
      geo.setAttribute("aI", new THREE.InstancedBufferAttribute(aI, 4));
      scene.add(mesh); meshes.push(mesh);
    });
  };
  group([0, 1, 2, 3].map((k) => clumpGeometry(11 + k * 7, 2, 7 + (k % 3))), D.clumps ?? 1800, 3, 120, 0.26, 0);
  group([0, 1, 2].map((k) => clumpGeometry(53 + k * 5, 1, 5)), D.clumps2 ?? 3000, 110, 900, 0.55, 500000);
  // the smaller pieces as sprites: denser near the camera's way, thinning out to 600 m from it
  const NP = D.sprites ?? 160000, pp = new Float32Array(NP * 3), pa = new Float32Array(NP * 4);
  let np = 0;
  for (let t = 0; np < NP && t < NP * 6; t++) {
    const rr = 2 + 600 * mhash(t, 111) ** 1.45, a = mhash(t, 112) * 2 * Math.PI, zc = PATH[0] + (PATH[1] - PATH[0]) * mhash(t, 121);
    const x = Math.cos(a) * rr, z = zc + Math.sin(a) * rr;
    if (mhash(t, 113) > 0.06 + 0.94 * wakeAt(x, z) ** 1.6) continue;
    const size = Math.min(rr < 45 ? 0.3 : 0.9, 0.085 / Math.sqrt(Math.max(1e-4, 1 - mhash(t, 114)))) * (0.8 + 0.4 * mhash(t, 115));
    const y = ((mhash(t, 116) + mhash(t, 117) + mhash(t, 118)) / 1.5 - 1) * 4.8;
    pp.set([x, y, z], np * 3); pa.set([size, mhash(t, 119), litAt(y, t + 7000000), 0.78 + 0.22 * mhash(t, 120)], np * 4); np++;
  }
  const pg = new THREE.BufferGeometry();
  pg.setAttribute("position", new THREE.BufferAttribute(pp.subarray(0, np * 3), 3)); pg.setAttribute("aP", new THREE.BufferAttribute(pa.subarray(0, np * 4), 4));
  const spriteU = {uSunV: {value: new THREE.Vector3()}, uShineV: {value: new THREE.Vector3()}, uUpV: {value: new THREE.Vector3()}, uScale: {value: 1000}, uGain,
    uBed: {value: new THREE.Vector3(...ringTint(RING_AT)).multiplyScalar(D.bed ?? 0.12)}};
  const sprites = new THREE.Points(pg, new THREE.ShaderMaterial({uniforms: spriteU, vertexShader: SPRITE_VERT, fragmentShader: SPRITE_FRAG,
    transparent: true, depthWrite: false, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor}));
  sprites.renderOrder = 2;
  sprites.frustumCulled = false; scene.add(sprites);
  const floorU = {uProfile: {value: profileTexture()}, uSpan: {value: new THREE.Vector2(RING_IN, RING_OUT)}, uSunDir: uSun, uR0: {value: RING_AT * RS}, uFade: {value: 1},
    uCam: {value: new THREE.Vector3()}, uLight: {value: new THREE.Vector3(...RING_LIGHT.map((x) => x * (D.floorGain ?? 1)))}};
  // a fan of rings round the camera's foot, each 1.45 times the last (4 m to 20,000 km): one huge quad would lose metres
  // of precision where it is seen from 20 m
  const fp = [0, 0, 0], fi = [], RINGS = 42, SEGS = 72;
  for (let i = 0; i < RINGS; i++) for (let j = 0; j < SEGS; j++) { const r = 4 * 1.45 ** i, a = j / SEGS * 2 * Math.PI; fp.push(r * Math.cos(a), 0, r * Math.sin(a)); }
  for (let j = 0; j < SEGS; j++) fi.push(0, 1 + (j + 1) % SEGS, 1 + j);
  for (let i = 0; i + 1 < RINGS; i++) for (let j = 0; j < SEGS; j++) {
    const a = 1 + i * SEGS + j, b = 1 + i * SEGS + (j + 1) % SEGS, c = a + SEGS, d = b + SEGS;
    fi.push(a, b, c, b, d, c);
  }
  const fg = new THREE.BufferGeometry(); fg.setAttribute("position", new THREE.Float32BufferAttribute(fp, 3)); fg.setIndex(fi);
  const floor = new THREE.Mesh(fg, new THREE.ShaderMaterial({uniforms: floorU, transparent: true, depthWrite: false, side: THREE.DoubleSide,
    blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor,
    vertexShader: "varying vec3 vW; void main(){ vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }",
    fragmentShader: FLOOR_FRAG}));
  floor.position.y = -5.2; floor.renderOrder = -1; floor.frustumCulled = false; scene.add(floor);
  return {F, scene, cam, floor, meshes, sprites, spriteU, uSun, uShine, floorU, on: false};
}
// the near camera follows the far one: the same aim, its place in metres from the near frame's origin
const _f = new THREE.Vector3();
function placeNear(p) {
  const n = S.near, F = n.F, pos = F.place(p.P), fw = F.to(toPlanet(p.forward)), up = F.to(toPlanet(p.up));
  place(n.cam, pos, fw, up, p.fov);
  const h = pos[1];
  n.on = h < 7e6 && S.wOut > 0;
  n.floorU.uFade.value = 1 - smoothstep(1.2e6, 6e6, h);
  n.floorU.uCam.value.set(...pos);
  n.floor.position.set(pos[0], -5.2, pos[2]); n.floor.updateMatrixWorld();
  for (const m of n.meshes) m.visible = h < 2500;
  n.sprites.visible = h < 2500;
  const u = n.spriteU, inv = n.cam.matrixWorldInverse;
  u.uSunV.value.copy(n.uSun.value).transformDirection(inv); u.uShineV.value.copy(n.uShine.value).transformDirection(inv); u.uUpV.value.set(0, 1, 0).transformDirection(inv);
  u.uScale.value = S.H / (2 * Math.tan(n.cam.fov * RAD / 2));
}

// ---------- the two pictures crossfaded ----------
// the inside picture is graded toward the outside one as its exposure closes (its hydrogen sky leaves the decks seen from
// above a little bluer than the planet painted from space: a grade, so the limb keeps its colour through the crossfade)
const INNER_TINT = [1.0, 0.98, 0.84];
// each picture is drawn into its own target and laid into the frame with its share and its gain (the inside's exposure
// closes as the camera leaves the gas: innerGain)
const MIX_FRAG = "uniform sampler2D tColor; uniform vec3 uW; varying vec2 vUv; void main() { vec4 c = texture2D(tColor, vUv); gl_FragColor = vec4(c.rgb * uW, 1.0); }";
function ownTarget(name, w, h) {
  let t = S[name];
  if (!t || t.width !== w || t.height !== h) { if (t) t.dispose(); t = S[name] = new THREE.WebGLRenderTarget(w, h, {type: THREE.HalfFloatType, depthBuffer: true}); }
  return t;
}
class Climb extends Finish {
  _drawScene(rt) {
    const r = this.renderer, w = S.wOut, u = S.mix.material.uniforms;
    const parts = [];
    if (w < 1) parts.push([S.inner, INNER_TINT.map((c) => (1 - w) * S.innerGain * (1 + (c - 1) * S.tint)), "innerRT"]);
    if (w > 0) parts.push([S.outer, [w, w, w], "outerRT"]);
    r.setRenderTarget(rt); r.clear();
    for (const [P, k, name] of parts) {
      const t = ownTarget(name, rt.width, rt.height);
      r.setRenderTarget(t); r.clear(); r.render(P.scene, P.cam);
      u.tColor.value = t.texture; u.uW.value.set(...k);
      r.setRenderTarget(rt); S.mix.render(r);
    }
    if (S.near && S.near.on) { r.setRenderTarget(rt); r.clearDepth(); r.render(S.near.scene, S.near.cam); }
  }
}

// ---------- every frame ----------
const _m = new THREE.Matrix4(), _v = new THREE.Vector3();
function place(cam, pos, forward, up, fov) {
  if (Math.abs(cam.fov - fov) > 1e-6) { cam.fov = fov; cam.updateProjectionMatrix(); }
  cam.position.set(...pos); cam.up.set(...up);
  cam.lookAt(pos[0] + forward[0], pos[1] + forward[1], pos[2] + forward[2]);
  cam.updateMatrixWorld();
}
function step(T) {
  const p = pose(T), D = S.dbg;
  if (D.pose) Object.assign(p, D.pose);
  S.wOut = D.wOut ?? outerShare(p.z);
  S.innerGain = D.innerGain ?? innerGain(p.z);
  S.p = p;
  S.tint = ease((p.z - INNER_CLOSE.from) / (OUTER_FADE[0] - INNER_CLOSE.from));
  if (S.inner && S.wOut < 1) {
    const I = S.inner;
    place(I.cam, p.pos, p.forward, p.up, p.fov);
    I.sky.update(T, {camera: I.cam});
    I.weather.update(T, {camera: I.cam});
    // the rings and the globe's shadow from the camera's true place on the oblate planet; the cloud tops hide the rings
    // up to the local 1-bar radius plus the ammonia deck's top
    I.rings.uniforms.uPos.value.set(p.centre[0] / RS, p.centre[1] / RS, p.centre[2] / RS);
    I.rings.uniforms.uCloudR.value = (surfaceR(p.lat) + LAYERS.nh3.top) / RS;
    // the ammonia deck is opaque (optical depth ~9: the module draws it with gaps, a look): under it the rings are hidden
    I.rings.uniforms.uGain.value = (D.ringGain ?? 1) * smoothstep(LAYERS.nh3.top - 4e3, LAYERS.nh3.top + 2e3, p.z) / S.innerGain;
    I.rings.mesh.visible = I.rings.uniforms.uGain.value > 0;
  }
  if (S.outer && S.wOut > 0) {
    const O = S.outer;
    place(O.cam, p.P, toPlanet(p.forward), toPlanet(p.up), p.fov);
    O.body.update(T, {sun: O.sun});
    O.rings.uniforms.uPos.value.set(...p.P);
  }
  if (S.near) placeNear(p);
}

// ---------- the words, placed for 16:9 ----------
// The title over the deep clouds; a small readout low on the left (the height from the 1-bar level and the pressure
// there while in the gas; then the height over the cloud tops); a layer's name as the camera passes it; the end card.
const WORDS = [
  [1.6 * BAR, 5.2 * BAR, "ammonium hydrosulfide cloud below <span class=n>· predicted by models</span>"],
  [5.6 * BAR, 10.2 * BAR, "lightning in the depths <span class=n>· Cassini saw it flash in Saturn's storms</span>"],
  [11.5 * BAR, 13.7 * BAR, "inside the ammonia ice cloud"],
  [15.0 * BAR, 19.6 * BAR, "over the ammonia clouds <span class=n>· a sky of hydrogen and helium</span>"],
  [21.3 * BAR, 23.9 * BAR, "the tropopause <span class=n>· the coldest level · −189 °C at 0.1 bar</span>"],
  [24.3 * BAR, 26.6 * BAR, "flying north under the rings <span class=n>· sped up: up to 1,000 km a second</span>"],
  [26.9 * BAR, 29.0 * BAR, "the rings <span class=n>· about 10 m thick, 280,000 km across</span>"],
  [29.4 * BAR, 31.6 * BAR, "out of the gas <span class=n>· Saturn has no surface</span>"],
  [31.9 * BAR, 33.6 * BAR, "up to the rings <span class=n>· they begin 6,600 km over the equator's clouds</span>"],
  [33.3 * BAR, 34.6 * BAR, "over the B ring and the Cassini Division"],
  [34.9 * BAR, 37.6 * BAR, "down to the A ring <span class=n>· moving with its orbit, 17 km a second</span>"],
  [38.0 * BAR, 40.6 * BAR, "ice, centimetres to metres across <span class=n>· in a layer about 10 m thick</span>"],
  [40.9 * BAR, 43.4 * BAR, "the pieces crowd into streaks <span class=n>· self-gravity wakes</span>"],
  [45.3 * BAR, 49.6 * BAR, "Saturn over its rings <span class=n>· the Sun, 27° south of them, lights this face</span>"],
];
function makeText(ctx) {
  const div = document.createElement("div"), k = ctx.height / 100;
  const shadow = `text-shadow:0 0 ${1.2 * k}px rgba(20,12,4,.75),0 ${0.15 * k}px ${0.5 * k}px rgba(0,0,0,.7),0 0 ${3.5 * k}px rgba(20,12,4,.45);`;
  div.style.cssText = `position:fixed;inset:0;font-family:${ctx.theme.fonts.body}, sans-serif;color:#f6eee2;${shadow}pointer-events:none;`;
  const style = `<style>.n{opacity:.72;font-weight:500}</style>`;
  let html = style;
  html += `<div id="title" style="position:absolute;left:0;right:0;top:${36 * k}px;text-align:center;opacity:0">` +
    `<div style="font-family:${ctx.theme.fonts.heading}, sans-serif;font-weight:800;font-size:${8.6 * k}px;letter-spacing:.07em;white-space:nowrap">CLIMBING FROM SATURN</div>` +
    `<div style="font-size:${3.3 * k}px;font-weight:500;letter-spacing:.3em;margin-top:${2.4 * k}px;color:#f0d9b0">FROM INSIDE THE CLOUDS TO THE RINGS</div></div>`;
  html += `<div id="read" style="position:absolute;left:${5.5 * k}px;bottom:${7 * k}px;opacity:0;font-variant-numeric:tabular-nums">` +
    `<div id="layer" style="font-size:${3.0 * k}px;font-weight:600;letter-spacing:.02em;margin-bottom:${1.2 * k}px;opacity:0"></div>` +
    `<div style="display:flex;align-items:baseline;gap:${2.2 * k}px"><span id="km" style="font-size:${4.6 * k}px;font-weight:700"></span><span id="bar" style="font-size:${3.0 * k}px;font-weight:500;opacity:.85"></span></div>` +
    `<div id="ref" style="font-size:${2.1 * k}px;font-weight:500;opacity:.7;margin-top:${0.6 * k}px"></div></div>`;
  html += `<div id="end" style="position:absolute;inset:0;opacity:0"><div style="position:absolute;left:0;right:0;bottom:${9 * k}px;text-align:center">` +
    `<div style="font-family:${ctx.theme.fonts.heading}, sans-serif;font-weight:800;font-size:${6.2 * k}px;letter-spacing:.07em">CLIMBING FROM SATURN</div>` +
    `<div style="font-size:${3.4 * k}px;font-weight:700;letter-spacing:.04em;margin-top:${2.2 * k}px">made with schu-video-generator</div>` +
    `<div style="font-size:${2.9 * k}px;font-weight:700;letter-spacing:.02em;margin-top:${1.2 * k}px;color:#ffe3b8">https://github.com/joaopauloschuler/schu-video-generator</div></div></div>`;
  div.innerHTML = html;
  document.body.appendChild(div);
  S.text = {k, box: div};
  for (const id of ["title", "read", "layer", "km", "bar", "ref", "end"]) S.text[id] = div.querySelector("#" + id);
}
const fmt = (x) => Math.round(x).toLocaleString("en-US");
function pressureText(p) {
  if (p >= 0.1) return `${p.toFixed(p >= 1 ? 1 : 2)} bar`;
  if (p >= 1e-3) return `${(p * 1000).toFixed(p >= 0.01 ? 0 : 1)} mbar`;
  return `${(p * 1e6).toFixed(0)} µbar`;
}
// the readout: the height from the 1-bar level and the pressure (and, flying north, the latitude) in the gas; then the
// height over the cloud tops; from bar 35.5 the height over the ring plane and the distance from Saturn's middle
export const OVER_RINGS = 34.5 * BAR;
function textAt(T) {
  const x = S.text, win = (a, b, fi = 0.8, fo = 0.8) => smoothstep(a, a + fi, T) * (1 - smoothstep(b - fo, b, T));
  x.title.style.opacity = win(0.8 * BAR, 3.2 * BAR, 1.4, 1.2).toFixed(3);
  // the readout: from bar 2 to the end card, faded out and in where it changes what it measures
  const swap = 1 - smoothstep(OVER_RINGS - 0.6, OVER_RINGS, T) * (1 - smoothstep(OVER_RINGS, OVER_RINGS + 0.6, T));
  x.read.style.opacity = (win(1.6 * BAR, 50.2 * BAR, 1.2, 1.5) * swap).toFixed(3);
  const p = S.p, z = p.z;
  if (T >= OVER_RINGS) {
    const d = p.under;
    x.km.textContent = d >= 1000 ? `${fmt(d / 1000)} km` : `${fmt(d)} m`;
    x.bar.textContent = "over the ring plane";
    x.ref.textContent = `${fmt(p.rho / 1000)} km from Saturn's middle`;
  } else if (z < 600e3) {
    const zk = z / 1000, pr = pressureAt(z);
    x.km.textContent = `${zk < 0 ? "−" : zk >= 0.5 ? "+" : ""}${fmt(Math.abs(zk))} km`;
    x.bar.textContent = (pr > 1.5e-6 ? pressureText(pr) : "") + (T > 24.2 * BAR ? ` · ${Math.round(-p.lat)}° S` : "");
    x.ref.textContent = "0 km: the level where the pressure is 1 bar";
  } else {
    x.km.textContent = `${fmt(z / 1000)} km`;
    x.bar.textContent = `${Math.round(-p.lat)}° S`;
    x.ref.textContent = "over the cloud tops";
  }
  let layer = "", lw = 0;
  for (const [a, b, html] of WORDS) { const w = win(a, b); if (w > lw) { lw = w; layer = html; } }
  if (x.layer.innerHTML !== layer && layer) x.layer.innerHTML = layer;
  x.layer.style.opacity = lw.toFixed(3);
  x.end.style.opacity = win(50.6 * BAR, 60 * BAR, 1.6, 1).toFixed(3);
}

export async function load(ctx) {
  const W = ctx.width, H = ctx.height, d = ctx.data ?? {};
  const key = d.shot;
  if (!SHOTS[key]) throw new Error(`climb.js: unknown shot ${key} (known: ${Object.keys(SHOTS).join(", ")})`);
  if (Number(d.bar) !== SHOTS[key].bar) throw new Error(`video.yaml starts ${key} on bar ${d.bar}; the page has ${SHOTS[key].bar}`);
  S = {key, dbg: d.debug ?? {}, W, H, sh: SHOTS[key]};      // debug: probes only, never in video.yaml
  S.s0 = S.sh.bar * BAR;
  document.documentElement.style.background = "#000"; document.body.style.background = "#000"; document.body.style.margin = "0"; document.body.style.overflow = "hidden";
  S.R = new THREE.WebGLRenderer({canvas: ctx.canvas, antialias: false});
  S.R.setPixelRatio(1); S.R.setSize(W, H, false); S.R.setClearColor(0x000000, 1);
  // what this shot's span needs: the inside under 3,000 km, the outside over 500 km
  let lo = Infinity, hi = -Infinity, low = Infinity;
  for (let i = 0; i <= 128; i++) { const p = pose(S.s0 + S.sh.bars * BAR * i / 128); lo = Math.min(lo, p.z); hi = Math.max(hi, p.z); if (p.rho > RING_IN * RS) low = Math.min(low, p.under); }
  const want = {inner: lo < OUTER_FADE[1], outer: hi > OUTER_FADE[0], near: low < 7e6, ...(S.dbg.build ?? {})};
  if (want.inner) S.inner = buildInner();
  if (want.outer) S.outer = buildOuter();
  if (want.near && S.outer) S.near = buildNear();
  S.mix = new FullScreenQuad(new THREE.ShaderMaterial({uniforms: {tColor: {value: null}, uW: {value: new THREE.Vector3()}},
    vertexShader: "varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }", fragmentShader: MIX_FRAG,
    depthTest: false, depthWrite: false, transparent: true, blending: THREE.AdditiveBlending}));
  const main = S.inner ?? S.outer;
  S.fin = new Climb(S.R, main.scene, main.cam, ctx, {update: (T) => step(T), toneMapping: "aces", antialias: "none", grain: 0.018,
    exposure: () => S.exposure ?? 1, bloom: S.dbg.bloom ?? {strength: 0.32, radius: 0.55, threshold: 1.0, scale: 0.5}, vignette: {amount: 0.2, inner: 0.4, outer: 1.3},
    grade: {saturation: 1.05, contrast: 1.03}, dof: false});
  makeText(ctx);
  if (d.words === false) S.text.box.style.display = "none";      // the `clean` variant: thumbnails
}

// the scene's clock t plus where the scene starts in the song: the picture is a function of song time alone
export function frame(t) {
  const T = S.s0 + t;
  S.exposure = (S.dbg.eye === false ? 1 : eye(T, heightAt(T))) * (S.dbg.gain ?? 1);
  S.fin.render(T);                 // places the camera (step) and draws
  textAt(T);
}
