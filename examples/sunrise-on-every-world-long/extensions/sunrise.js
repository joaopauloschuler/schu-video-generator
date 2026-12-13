// Sunrise on Every World (the long film): a journey through sunrises, drawn from song time alone.
//
// Each scene of video.yaml opens this script with `data.shot` (a key of SHOTS) and `data.bar` (the bar the scene starts
// on, from 0: it must be the shot's own, a check that video.yaml and this table agree). Song time is T = bar x 8/3 + t.
// A *visit* is one world's whole sunrise (VISITS): night or twilight, the Sun's arrival, morning light. Its Sun climbs
// as a straight line in song time across the visit; a *shot* (SHOTS) is one camera move inside a visit. Every world
// is one continuous shot (the owner: no cut may make the Sun jump on screen): the camera's moves happen inside the
// shot. The order: Mars (the title), Saturn, Titan, Venus, Jupiter, Uranus, and the Earth last (the end card).
//
// Every sky is vidgen/space-air's scattering model with that world's own air (the module's Earth and Mars presets, the
// giants' airs of vidgen/space-clouds, or an air built here from published values: AIRS_HERE), under it the world's sea
// (vidgen/space-sea), ground (vidgen/space-land) or cloud decks (vidgen/space-clouds), the stars behind
// (vidgen/space-sky); for Saturn its rings (traced here: the rings' measured radii and optical depths, single
// scattering on the lit or the unlit face, the planet's shadow).
// The Sun's angular size and its light follow the world's distance (SUN); each camera opens up by the light it lacks.
//
// Taste rules kept in code: the camera moves are smooth (constant speeds; cranes, tilts and zooms eased in and out over
// their window of the shot); over land it glides at one height (the mean of the ground under its whole path: never
// following the ground under it); in every shot the camera yaws to the right, and trucks right or pushes ahead, so
// stars, clouds, sea and ground all move left on screen (the winds blow to the left as well); the music never moves
// the camera nor the picture's brightness (a sunrise holds still; no pulse on the beat).
import * as THREE from "three";
import {air, sunDirection, AIR_GLSL} from "vidgen/space-air";
import {sea} from "vidgen/space-sea";
import {land} from "vidgen/space-land";
import {clouds, giantSky, giantAir} from "vidgen/space-clouds";
import {spaceSky} from "vidgen/space-sky";
import {Finish} from "vidgen/three-finish";
import {smoothstep} from "vidgen/music-time";

// ---------- the grid: 90 BPM, a bar of 80 frames (8/3 s); 68 bars = 181.33 s ----------
export const BAR = 8 / 3, BARS = 68;
const RAD = Math.PI / 180;

// ---------- the Sun seen from each world: distance (AU, mean), angular radius (degrees), light (Earth = 1) ----------
const SUN_RADIUS_AT_1AU = 0.2665;
export const DISTANCE = {earth: 1, venus: 0.723, mars: 1.524, jupiter: 5.203, titan: 9.537, saturn: 9.537, uranus: 19.19};
export const SUN = Object.fromEntries(Object.entries(DISTANCE).map(([k, d]) => [k, {radius: SUN_RADIUS_AT_1AU / d, light: 1 / (d * d)}]));

// ---------- airs built here (the others are the generator's): see the README's science table ----------
// zenith optical depths per colour (red, green, blue), the scale height as a share of the radius, the haze's forward
// throw. The model sums single scattering exactly and the rest as an isotropic series, so a deep air is given an
// effective depth that keeps the measured colour of the light at the ground (Venus: Venera; Titan: Huygens).
const VENUS_LIGHT = [1.0, 0.45, 0.10];
const AIRS_HERE = {
  venus: {air: {rayleigh: [0.5, 0.9, 2.0], haze: [0.3, 0.3, 0.3], absorb: [0, 0.02, 0.1], height: 15900 / 6.0518e6, forward: 0.5, twilight: 1.5, glow: [0, 0, 0]},
    radius: 6.0518e6, ground: [0.10, 0.07, 0.05]},
  titan: {air: {rayleigh: [0.03, 0.06, 0.15], haze: [1.1, 1.25, 1.4], absorb: [0.04, 0.28, 0.9], height: 40000 / 2.5747e6, forward: 0.65, twilight: 1.5, glow: [0, 0, 0]},
    radius: 2.5747e6, ground: [0.08, 0.05, 0.03]},
};

// ---------- pure: begin (the tables and the camera's and the Sun's directions; tools/sun_cuts.mjs reads this block) ----------
// ---------- the visits: one world's sunrise each ----------
// bars: [first, last + 1] (from 0); elev: the Sun's elevation (degrees) at the visit's start and end, a straight line in
// song time between; az: its azimuth (0 north, 90 east); ev: stops the camera opens beyond the light the world lacks;
// stop: stops the camera closes over the visit (as the light grows); lamp: Venus's overcast as the light (no disc);
// clears: the Sun's elevation when its upper limb clears the visible horizon, where it is lower than the Sun's own;
// name, fact, accent: the words (shown in the visit's first shot).
export const VISITS = {
  // Mars: the limb clears the far plain (from 900 m) at about -1.8 degrees, on the downbeat of bar 3 (bar 2 from 0): the
  // lens's glare arrives with it (MARS_GLARE). The climb is twice the first version's, so the disc is whole 4 s after
  // the hit; the Sun stays under a degree: higher, the module draws its glow as a white blob and loses the disc
  mars:    {world: "mars", bars: [0, 10], elev: [-2.275, 0.1], az: 90, stop: 0.8, ev: 0.2, clears: -1.8,
    name: "Mars", fact: "The sunrise on Mars is <b>blue</b>", accent: "#9cc6ff"},
  saturn:  {world: "saturn", bars: [10, 22], elev: [-0.4, 8], az: 80,
    name: "Saturn", fact: "The <b>rings</b> arch across the sky", accent: "#f3dcae"},
  titan:   {world: "titan", bars: [22, 30], elev: [1.5, 11], az: 90,
    name: "Titan", fact: "A sea of liquid <b>methane</b> under an orange haze", accent: "#ffbe63"},
  venus:   {world: "venus", bars: [30, 36], elev: [2, 16], az: 270, lamp: 70,
    name: "Venus", fact: "The Sun rises in the west, <b>unseen</b> behind the clouds", accent: "#ffb04a"},
  jupiter: {world: "jupiter", bars: [36, 46], elev: [-0.4, 6], az: 90,
    name: "Jupiter", fact: "Clouds of <b>ammonia</b> ice under a Sun a fifth as wide", accent: "#f0d6a8"},
  uranus:  {world: "uranus", bars: [46, 54], elev: [-0.6, 6], az: 90,
    name: "Uranus", fact: "Methane takes the red: a <b>blue-green</b> sky", accent: "#8ff2de"},
  // home: the Sun's limb clears the sea on the downbeat of bar 59 (bar 58 from 0)
  earth:   {world: "earth", bars: [54, 68], elev: [-3.6, 7.5], az: 90, stop: 1.0, clears: -0.44,
    name: "Earth", fact: "The low Sun turns <b>gold</b>: air scatters the blue away", accent: "#ffc56b"},
};

// ---------- the shots: one continuous shot per world ----------
// visit; bar: the first bar (from 0); bars: how many; fov: vertical field (degrees), or [start, end] for a zoom; look:
// [heading, pitch] at the start (degrees; heading 0 north, 90 east); turn: degrees the camera yaws to the right over the
// shot (at a constant rate); pitch: [start, end] when it tilts; move: [heading of travel, metres a second] (a constant
// speed); height: metres over the ground, the sea or a giant's level 0, or [start, end] for a crane; crane: [from, to]
// (shares of the shot) the window the crane, the tilt and the zoom are eased over (the whole shot by default).
export const SHOTS = {
  // Mars: the title over the butterscotch sky; the Sun's limb comes up on bar 3 with the blue glow round it; a slow
  // glide over the plain and its craters
  mars:    {visit: "mars", bar: 0, bars: 10, fov: 36, look: [76.5, 2.2], turn: 7, move: [165, 70], height: 900},
  // Saturn: dawn over the decks, the rings come up out of the haze beside the Sun; the camera turns right, away from
  // the Sun toward the south, craning up from the cloud tops and tilting up, widening: the whole arch across the sky
  saturn:  {visit: "saturn", bar: 10, bars: 12, fov: [48, 76], look: [71.1, 2.47], turn: 112, pitch: [2.47, 27], move: [190, 2500], height: [92000, 115000], crane: [0.1, 0.85]},
  // Titan: 10 m over the methane sea and the small red Sun's glitter; a crane up into the brightening haze
  titan:   {visit: "titan", bar: 22, bars: 8, fov: 40, look: [50, 4], turn: 32, pitch: [4, 8], move: [170, 2.5], height: [10, 500], crane: [0.3, 1]},
  // Venus: over the basalt plains toward the west, where the Sun rises unseen: a crane up and a tilt to the overcast
  venus:   {visit: "venus", bar: 30, bars: 6, fov: 42, look: [258, -8], turn: 8, pitch: [-8, -2], move: [320, 80], height: [700, 1800]},
  // Jupiter: just over the cloud tops at dawn, the bands running to the horizon, the small Sun coming up; a slow rise
  jupiter: {visit: "jupiter", bar: 36, bars: 10, fov: 44, look: [76, 3], turn: 8, move: [175, 2500], height: [94000, 112000]},
  // Uranus: the faintest Sun of all over blue-green decks; a slow rise
  uranus:  {visit: "uranus", bar: 46, bars: 8, fov: 40, look: [84.6, -3.3], turn: 7, pitch: [-3.3, -2], move: [172, 2000], height: [82000, 95000]},
  // home: the last minutes before sunrise, the disc comes up (its limb clears the sea on bar 58), then the crane up into
  // the morning and the end card
  earth:   {visit: "earth", bar: 54, bars: 14, fov: [32, 40], look: [91.4, 3.5], turn: 4, pitch: [3.5, 9.5], move: [170, 12], height: [28, 420], crane: [0.58, 1]},
};
for (const [k, sh] of Object.entries(SHOTS)) {               // the shots tile the visits, and the visits the film
  const v = VISITS[sh.visit];
  if (sh.bar < v.bars[0] || sh.bar + sh.bars > v.bars[1]) throw new Error(`shot ${k} lies outside its visit ${sh.visit}`);
}
const ease = (s) => 0.5 - 0.5 * Math.cos(Math.PI * Math.min(1, Math.max(0, s)));
const pair = (x) => Array.isArray(x) ? x : [x, x];
// the share of the crane's window gone at the shot's share s (eased in and out)
const craneShare = (sh, s) => { const [a, b] = sh.crane ?? [0, 1]; return ease((s - a) / (b - a)); };
// the camera's heading, pitch (degrees) and vertical field at the shot's share s
export function aim(sh, s) {
  const c = craneShare(sh, s), f = pair(sh.fov), p = sh.pitch ?? [sh.look[1], sh.look[1]];
  return {head: sh.look[0] + sh.turn * s, pitch: p[0] + (p[1] - p[0]) * c, fov: f[0] + (f[1] - f[0]) * c};
}
// the Sun's elevation at song time T (seconds) in visit v
export const sunElev = (v, T) => v.elev[0] + (v.elev[1] - v.elev[0]) * (T - v.bars[0] * BAR) / ((v.bars[1] - v.bars[0]) * BAR);
// ---------- pure: end ----------

// Jupiter: the place on it, which picks the bands the decks take their colours from (the edge of a cream zone and a tan belt)
const JUPITER_LATITUDE = 14;

// ---------- the giants' cloud decks: each world's own character ----------
// The module gives every giant the same three decks (deep, main, haze) in its own colours; here each gets its own field
// (seed), its own shapes and its own wind's heading, after what is seen of it:
// - Jupiter: the most turbulent. Belts and zones side by side (the module's bands, squeezed so that a cream zone and a
//   red-brown belt both lie in the picture), heaped cells with rifts down to the dark deck below, drawn out along the
//   jets (east and west: the bands run to the horizon under the Sun).
// - Saturn: the same ammonia clouds, colder and deeper under a thick haze: a soft, nearly closed deck in long smooth
//   streaks, more haze over it.
// - Uranus: the blandest of the giants: a closed, level deck under haze, with a few bright companions of methane ice
//   rising out of it (the discrete white clouds seen from Voyager 2 and from the ground).
// Sizes in metres; an extra deck's base, top and size in scale heights, `depth` its optical depth straight down.
const GIANT_LOOK = {
  jupiter: {seed: 7, direction: 75, giant: {squeeze: 50},
    decks: {main: {puff: 0.6, size: 14000, stretch: 6, rise: 1.1, floor: 0.15, weather: 0.45, fronts: 0.5, cover: 0.96}, haze: {cover: 0.3}}},
  saturn: {seed: 21, direction: 350,
    decks: {main: {puff: 0.2, size: 26000, stretch: 6, rise: 0.4, floor: 0.45, soft: 0.12, fray: 0.05, weather: 0.3, cover: 0.92}, haze: {cover: 0.6, stretch: 10}}},
  uranus: {seed: 33, direction: 350,
    decks: {main: {puff: 0.1, size: 40000, stretch: 3, rise: 0.2, floor: 0.8, soft: 0.2, fray: 0.02, weather: 0.2, cover: 1}},
    // The companions rise out of the main deck (their base inside it, their tops 10 km over its top at 0.8 scale
    // heights). The module draws an upper deck's shadow on a lower one as one copy of the cloud's outline, moved to where
    // the Sun's ray through the cloud's middle height lands: for a cloud floating 1 to 18 km over the deck (the first
    // look pass) that was a detached dark oval 130 to 210 km nearer the camera than its cloud, where a true shadow is a
    // streak joined to the cloud. A deck whose base lies under the lower deck's top casts no such copy.
    extra: [{type: "cumulus", name: "methane", base: 0.74, top: 1.0, size: 0.5, depth: 6, cover: 0.1, stretch: 2.5, fronts: 0, weather: 0.5, color: [0.97, 1.0, 0.99]}]},
};

let S = {};

// ---------- Saturn's rings, seen from inside its air (as in the Short) ----------
// Radii in Saturn radii (60,268 km) and normal optical depths, published values rounded (Voyager and Cassini
// occultations): C ring 1.239-1.527 (0.05-0.15, plateaus ~0.3), B ring 1.527-1.951 (1 to over 3), the Cassini
// Division 1.951-2.025 (~0.1), the A ring 2.025-2.267 (0.6 falling to 0.4) with the Encke gap at 2.214, the F ring at 2.326.
const RING_GLSL = /* glsl */`
float hash1(float x) { return fract(sin(x * 127.1) * 43758.5453); }
float vnoise(float x) { float i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f); return mix(hash1(i), hash1(i + 1.0), f); }
float ringTau(float r, float fw) {
  float t = 0.0;
  if (r > 1.239 && r < 1.527) t = 0.08 + 0.06 * smoothstep(1.45, 1.52, r) + 0.25 * step(0.6, vnoise(r * 90.0)) * step(1.35, r);
  else if (r >= 1.527 && r < 1.951) t = mix(1.1, 2.6, smoothstep(1.53, 1.66, r)) * (1.0 - 0.35 * smoothstep(1.88, 1.95, r)) + 0.8 * smoothstep(1.72, 1.76, r) * (1.0 - smoothstep(1.86, 1.9, r));
  else if (r >= 1.951 && r < 2.025) t = r < 1.96 ? 0.0 : 0.1 + 0.06 * vnoise(r * 400.0);
  else if (r >= 2.025 && r < 2.267) t = mix(0.65, 0.42, smoothstep(2.03, 2.26, r)) * smoothstep(0.0, 0.0027, abs(r - 2.214));
  else if (abs(r - 2.326) < 0.004) t = 0.3;
  t *= 1.0 + (1.0 - smoothstep(0.0002, 0.0012, fw)) * 0.45 * (vnoise(r * 2600.0) - 0.5);
  t *= 1.0 + (1.0 - smoothstep(0.002, 0.01, fw)) * 0.3 * (vnoise(r * 520.0) - 0.5);
  return max(t, 0.0);
}
vec3 ringAlbedo(float r) {
  vec3 bright = vec3(0.66, 0.55, 0.43), dark = vec3(0.32, 0.29, 0.26);
  float b = smoothstep(1.50, 1.56, r) * (1.0 - smoothstep(1.95, 1.965, r) * (1.0 - smoothstep(2.015, 2.03, r)));
  return mix(dark, bright, b);
}
`;
const RING_FRAG = /* glsl */`
${AIR_GLSL}
${RING_GLSL}
varying vec3 vD;
uniform vec3 uPos;        // the camera from the planet's middle, in Saturn radii
uniform vec3 uPole;       // the ring plane's normal (the planet's north)
uniform float uFlat;      // the polar radius over the equatorial
uniform float uRingGain;
float ball(vec3 p, vec3 d, vec3 n) {
  vec3 pp = p + n * dot(p, n) * (1.0 / uFlat - 1.0), dd = d + n * dot(d, n) * (1.0 / uFlat - 1.0);
  float a = dot(dd, dd), b = dot(pp, dd), c = dot(pp, pp) - 1.0, disc = b * b - a * c;
  if (disc < 0.0) return -1.0;
  float s = (-b - sqrt(disc)) / a;
  return s > 0.0 ? s : -1.0;
}
void main() {
  vec3 d = normalize(vD), s = normalize(uAirSun), n = uPole;
  float dn = dot(d, n), pn = dot(uPos, n);
  if (abs(dn) < 1e-6) discard;
  float t = -pn / dn;
  if (t <= 0.0) discard;
  float hit = ball(uPos, d, n);
  if (hit > 0.0 && hit < t) discard;
  vec3 X = uPos + t * d; float r = length(X);
  float fw = length(vec2(dFdx(r), dFdy(r)));
  float tau = ringTau(r, fw);
  if (tau <= 0.0) discard;
  float mu = max(abs(dn), 0.01), mu0 = max(abs(dot(s, n)), 0.01);
  float lit = ball(X, s, n) > 0.0 ? 0.0 : 1.0;
  float same = sign(pn) * sign(dot(s, n));
  float P = 1.3;
  float I = same > 0.0 ? 0.25 * P * mu0 / (mu0 + mu) * (1.0 - exp(-tau * (1.0 / mu + 1.0 / mu0)))
    : (abs(mu0 - mu) < 1e-3 ? 0.25 * P * tau / mu * exp(-tau / mu) : 0.25 * P * mu0 / (mu0 - mu) * (exp(-tau / mu0) - exp(-tau / mu)));
  float up = dot(d, normalize(uAirUp));
  if (asin(clamp(up, -1.0, 1.0)) < -uAirMap.x) discard;
  vec3 through = exp(-airTau(uAirGeo.y, up));
  gl_FragColor = vec4(ringAlbedo(r) * I * lit * uAirLight * through * uRingGain, 0.0);
}`;
function skyBox(frag, uniforms) {
  const mat = new THREE.ShaderMaterial({uniforms, vertexShader: "varying vec3 vD; void main() { vD = position; gl_Position = projectionMatrix * vec4(mat3(viewMatrix) * position, 1.0); gl_Position.z = 0.0; }",
    fragmentShader: frag, side: THREE.BackSide, depthTest: false, depthWrite: false, toneMapped: false, transparent: true,
    blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor, blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor});
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), mat);
  mesh.frustumCulled = false; mesh.renderOrder = -950;
  return mesh;
}
function makeRings(sky, lat) {
  const pole = new THREE.Vector3(0, Math.sin(lat * RAD), -Math.cos(lat * RAD));   // north is -z, up is +y
  const uniforms = {...sky.uniforms, uPos: {value: new THREE.Vector3()}, uPole: {value: pole}, uFlat: {value: 1 - 0.098}, uRingGain: {value: S.dbg.ringGain ?? 1}};
  return {mesh: skyBox(RING_FRAG, uniforms), uniforms};
}

// ---------- the Sun's disc over the Earth's sea (as in the Short) ----------
// The module's film look draws a low Sun's disc hardly brighter than the sky round it. Here it is drawn again at its
// true size (0.533 degrees across), in the colour the air on its ray leaves it, 5 to 28 whites bright, hidden under the
// horizon, with a lens's glare round it.
const SUN_FRAG = /* glsl */`
${AIR_GLSL}
varying vec3 vD;
uniform vec3 uDisc;       // the disc's angular radius, a pixel's angle (radians), its brightness (a factor)
void main() {
  vec3 d = normalize(vD), s = normalize(uAirSun);
  float up = dot(d, normalize(uAirUp)), ang = acos(clamp(dot(d, s), -1.0, 1.0));
  float disc = 1.0 - smoothstep(uDisc.x - 0.7 * uDisc.y, uDisc.x + 0.7 * uDisc.y, ang);
  float above = smoothstep(-uAirMap.x - 0.5 * uDisc.y, -uAirMap.x + 0.5 * uDisc.y, asin(clamp(up, -1.0, 1.0)));
  float off = max(ang - uDisc.x, 0.0) / uDisc.x, sunUp = asin(clamp(dot(s, normalize(uAirUp)), -1.0, 1.0)) + uAirMap.x;
  float shown = smoothstep(-uDisc.x, uDisc.x, sunUp), glare = shown * (1.0 - smoothstep(10.0, 26.0, off)) * (0.9 / (1.0 + 1.2 * off * off) + 0.22 / (1.0 + off));
  if (above * (disc + glare) <= 0.0) discard;
  vec3 through = exp(-airTau(uAirGeo.y, up)), atSun = exp(-airTau(uAirGeo.y, max(dot(s, normalize(uAirUp)), -sin(uAirMap.x))));
  float most = max(max(through.r, through.g), max(through.b, 1e-9)), mostS = max(max(atSun.r, atSun.g), max(atSun.b, 1e-9));
  float limb = 1.0 - 0.45 * (1.0 - sqrt(max(1.0 - pow(ang / uDisc.x, 2.0), 0.0)));
  vec3 col = through / most * mix(5.0, 28.0, sqrt(most)) * limb * disc + atSun / mostS * mix(0.9, 2.2, sqrt(mostS)) * glare * (1.0 - disc);
  gl_FragColor = vec4(col * above * uDisc.z, 0.0);
}`;
// ---------- the lens's glare round Mars's Sun ----------
// The module draws the disc and the dust's blue glow; what a lens adds when the first sliver of the photosphere clears
// the plain (a point thousands of times brighter than the sky round it) is drawn here: a soft halo a few discs wide, in
// the colour the dusty air leaves the Sun's light (a bluish white), nothing below the Sun's own height less a disc
// (the ground hides it). Its strength (uGlare.y) is set every frame: nothing before the limb clears, all of it 0.3 s after.
const MARS_GLARE_FRAG = /* glsl */`
${AIR_GLSL}
varying vec3 vD;
uniform vec4 uGlare;      // the disc's angular radius (radians), the strength, the visible horizon's elevation (radians), a pixel's angle
void main() {
  vec3 d = normalize(vD), s = normalize(uAirSun), upv = normalize(uAirUp);
  if (uGlare.y <= 0.0) discard;
  float ang = acos(clamp(dot(d, s), -1.0, 1.0)), off = ang / uGlare.x, el = asin(clamp(dot(d, upv), -1.0, 1.0));
  float above = smoothstep(uGlare.z - uGlare.w, uGlare.z + uGlare.w, el);
  float g = (1.5 / (1.0 + 0.7 * off * off) + 0.11 / (1.0 + 0.3 * off)) * (1.0 - smoothstep(16.0, 44.0, off));
  gl_FragColor = vec4(vec3(0.80, 0.90, 1.0) * g * uGlare.y * above, 0.0);
}`;
function makeMarsGlare(sky, radius, pixel) {
  const uniforms = {...sky.uniforms, uGlare: {value: new THREE.Vector4(radius * RAD, 0, 0, pixel)}};
  return {mesh: skyBox(MARS_GLARE_FRAG, uniforms), uniforms};
}
const makeSun = (sky, radius, pixel, gain) => skyBox(SUN_FRAG, {...sky.uniforms, uDisc: {value: new THREE.Vector3(radius * RAD, pixel, gain)}});

// ---------- building one world ----------
function build() {
  const R = S.R, scene = S.scene, sh = S.sh, v = S.visit, name = v.world, sun = SUN[name], D = S.dbg;
  const stars = spaceSky(R, {seed: 23, look: "natural", brightness: D.stars ?? v.stars ?? 0.9}); scene.add(stars.object);
  const common = {sun: sunDirection(v.elev[0], v.az), stars, scene, sunSize: sun.radius, light: sun.light, ev: Math.log2(1 / sun.light) + (v.ev ?? 0), exposure: "film", quality: "standard"};
  let what;
  if (name === "earth") what = "earth";
  else if (name === "mars") what = "mars";
  else if (name === "saturn" || name === "uranus" || name === "jupiter") what = giantAir(name);
  else what = AIRS_HERE[name];
  if (name === "venus") { common.disc = false; common.color = VENUS_LIGHT; common.ev = -0.5; common.shadows = false; }
  if (D.air && what.air) what = {...what, air: {...what.air, ...D.air}};
  Object.assign(common, D.common ?? {});
  const sky = S.sky = air(R, what, common); scene.add(sky.object);
  S.parts = []; S.ground = null;
  const q = "fast";
  if (name === "earth") {
    S.parts.push(sea(R, sky, {state: "breeze", seed: 3, quality: "standard", ...(D.sea ?? {})}));
    // altocumulus at 4.2 km under cirrus; the wind is the time-lapse's: the field drifts to the left (the camera faces east, the wind blows north)
    S.parts.push(clouds(R, sky, {decks: [{type: "stratus", name: "alto", base: 4200, top: 4700, cover: 0.5, size: 1500, density: 0.004, floor: 0.2, rise: 0.5, stretch: 1.3}, {type: "cirrus", cover: 0.5}],
      seed: 4, wind: 220, direction: 350, quality: "standard", ...(D.clouds ?? {})}));
  } else if (name === "venus") {
    S.ground = land(R, sky, {world: {type: "desert", seed: 41, craters: 0.1, caps: 0, canyons: 0, volcanoes: 0, palette: D.palette ?? [0x6e645a, 0x3c3632, 0x80746a, 0xa09a90]},
      at: [-30, -40], quality: "standard", craters: {density: 0.03}, mountains: {height: 2600, base: 0.8, length: 14000}, rough: {height: 150, length: 1200}, ...(D.land ?? {})}); S.parts.push(S.ground);
  } else if (name === "mars") {
    // "fine": the far plain's own shadows at grazing light are drawn in cells small enough not to show as blocks
    S.ground = land(R, sky, {preset: "mars", at: [-8, 40], quality: "fine", mountains: {height: 1500, base: 0.5}, ...(D.land ?? {})}); S.parts.push(S.ground);
  } else if (name === "titan") {
    S.parts.push(sea(R, sky, {state: "calm", water: "methane", gravity: 1.352, seed: 5, quality: "standard", ...(D.sea ?? {})}));
  } else {
    const look = GIANT_LOOK[name], H = sky.model.H;
    const g = giantSky(name, {scale: H, latitude: {saturn: 20, uranus: 30, jupiter: JUPITER_LATITUDE}[name], towers: 0, ...(look.giant ?? {}), ...(D.giant ?? {})});
    g.decks = g.decks.map((k) => ({...k, ...(look.decks[k.name] ?? {})}));
    if (look.extra && D.extra !== false) g.decks.push(...look.extra.map((k) => ({...k, base: k.base * H, top: k.top * H, size: k.size * H, density: k.depth / ((k.top - k.base) * H), depth: undefined, ...(D.extraDeck ?? {})})).map(({depth, ...k}) => k));
    if (D.log) throw new Error(`scale height ${sky.model.H.toFixed(0)} m; decks ${g.decks.map((k) => `${k.name} ${k.base.toFixed(0)}-${k.top.toFixed(0)}`).join(", ")}`);
    if (D.decks) g.decks = g.decks.map((k) => ({...k, ...(D.decks[k.name] ?? {})}));
    delete g.towers;
    // each giant its own field (seed) and its own wind's heading (GIANT_LOOK); the flight is 20 to 30 times the wind,
    // so the decks cross the picture to the left whichever way they are drawn out
    S.parts.push(clouds(R, sky, {...g, seed: look.seed, direction: look.direction, quality: "standard", ...(D.clouds ?? {})}));
  }
  // the flight's level over land: the mean height of the ground under the whole path (65 places along it), so the camera
  // glides at one height; never less than 300 m over the highest of them
  S.level = 0;
  if (S.ground) {
    const [h0, h1] = heights(sh), dir = [Math.sin(sh.move[0] * RAD), -Math.cos(sh.move[0] * RAD)], L = sh.move[1] * sh.dur;
    const hs = Array.from({length: 65}, (_, i) => S.ground.heightAt(dir[0] * L * i / 64, dir[1] * L * i / 64));
    S.level = Math.max(hs.reduce((a, b) => a + b, 0) / hs.length, Math.max(...hs) + 300 - Math.min(h0, h1));
    if (D.log) console.log(`level ${S.level.toFixed(1)} m; ground under the path ${Math.min(...hs).toFixed(1)} to ${Math.max(...hs).toFixed(1)} m`);
  }
  for (const p of S.parts) scene.add(p.object);
  if (name === "earth") scene.add(makeSun(sky, sun.radius, pair(sh.fov)[0] * RAD / S.H, D.sunGain ?? 1));
  if (name === "mars") { S.glare = makeMarsGlare(sky, sun.radius, pair(sh.fov)[0] * RAD / S.H); scene.add(S.glare.mesh); }
  if (name === "saturn") { S.rings = makeRings(sky, 20); scene.add(S.rings.mesh); }
}
const heights = (sh) => pair(sh.height);

// ---------- the camera and the Sun at song time T ----------
const visitTime = (T) => T - S.v0;                       // seconds since the visit began (the Sun's and the winds' clock)
const shotTime = (T) => Math.max(0, T - S.s0);           // seconds since the shot began (the camera's)
const elevAt = (T) => S.dbg.elev ?? sunElev(S.visit, T);
// the camera's own stops: Venus's light through its overcast grows as the sine of the Sun's height (the camera closes
// two stops of it as it grows: what is shown is a quarter of the real change); elsewhere `stop` closes over the visit
function gainAt(T) {
  const v = S.visit, s = visitTime(T) / S.vdur;
  if (v.lamp) return Math.sin(elevAt(T) * RAD) / Math.sin(v.elev[1] * RAD) * Math.pow(2, 2 * (1 - s));
  if (v.stop) return Math.pow(2, -v.stop * s);
  return 1;
}
function step(T) {
  const sh = S.sh, v = S.visit, u = shotTime(T), s = u / sh.dur, c = S.cam, d = S.dbg;
  const elev = elevAt(T);
  const sunDir = sunDirection(d.lamp ?? v.lamp ?? elev, v.az);
  const a = aim(sh, s), head = a.head * RAD, pitch = (d.pitch ?? a.pitch) * RAD;
  if (Math.abs(c.fov - a.fov) > 1e-6) { c.fov = a.fov; c.updateProjectionMatrix(); }
  const dir = [Math.sin(sh.move[0] * RAD), -Math.cos(sh.move[0] * RAD)];       // heading 0 north (-z), 90 east (+x)
  const x = dir[0] * sh.move[1] * u, z = dir[1] * sh.move[1] * u;
  const [h0, h1] = heights(sh);
  const y = h0 + (h1 - h0) * craneShare(sh, s) + S.level;   // a level glide (a crane eased in and out): never following the ground under it
  c.position.set(x, y, z);
  const f = [Math.sin(head) * Math.cos(pitch), Math.sin(pitch), -Math.cos(head) * Math.cos(pitch)];
  c.up.set(0, 1, 0); c.lookAt(x + f[0], y + f[1], z + f[2]);
  c.updateMatrixWorld();
  const vt = visitTime(T);
  S.sky.update(vt, {camera: c, sun: sunDir});
  for (const p of S.parts) p.update(vt, {camera: c});
  if (S.glare) {
    // the limb clears at `clears`: the glare comes in over 0.03 degrees of the climb (0.3 s), grows as the disc comes
    // up (0.35 degrees), with a burst on the hit that dies in a second
    const over = elev - v.clears, pop = smoothstep(0, 0.03, over), whole = smoothstep(0, 2 * SUN.mars.radius, over);
    const since = over / ((v.elev[1] - v.elev[0]) / S.vdur);                 // seconds since the limb cleared
    S.glare.uniforms.uGlare.value.y = (d.glare ?? 1) * pop * (0.35 + 0.4 * whole + 1.0 * Math.exp(-Math.max(0, since) / 0.9));
    S.glare.uniforms.uGlare.value.z = (v.clears + SUN.mars.radius) * RAD;
  }
  if (S.rings) { const H = 6.0268e7; S.rings.uniforms.uPos.value.set(x / H, (H + y) / H, z / H); }
}

// ---------- the words, placed for 16:9 ----------
// A visit's first shot carries the world's name, large, in wide capitals, over a short rule in the colour of its light,
// and one true line under it (its one word that matters in that colour): low on the left, in the lower third. The
// film's title stands in the middle of the opening shot; the end card (title, credit, link) over the last shot's end.
const TITLE_AT = [1.4, 8.0], NAME_AT = [1.2, 9.5], END_BEFORE = 9.0;  // seconds into the shot; the end card 9 s before the end
function makeText(ctx) {
  const div = document.createElement("div"), v = S.visit, k = ctx.height / 100;
  const shadow = `text-shadow:0 0 ${2.2 * k}px rgba(0,0,0,.45),0 ${0.2 * k}px ${0.8 * k}px rgba(0,0,0,.55);`;
  div.style.cssText = `position:fixed;inset:0;font-family:${ctx.theme.fonts.heading}, sans-serif;color:#fff8ee;${shadow}pointer-events:none;`;
  const big = `white-space:nowrap;font-weight:800;will-change:transform;`;
  const rule = (id, color, w = 14) => `<div id="${id}" style="height:${0.5 * k}px;width:${w * k}px;background:${color};margin:${1.6 * k}px 0 ${2.0 * k}px;transform-origin:left center;box-shadow:0 0 ${1.2 * k}px rgba(0,0,0,.35)"></div>`;
  let html = "";
  if (S.first) {
    html += `<div id="name" style="position:absolute;left:${6.5 * k}px;bottom:${12 * k}px;width:${150 * k}px;opacity:0">` +
      `<div style="${big}font-size:${11 * k}px;line-height:${11.5 * k}px">${v.name.toUpperCase()}</div>${rule("rule", v.accent)}` +
      `<div id="fact" style="font-family:${ctx.theme.fonts.body}, sans-serif;font-size:${4.1 * k}px;font-weight:500;line-height:1.3;letter-spacing:.01em">${v.fact.replace("<b>", `<b style="color:${v.accent};font-weight:700">`)}</div></div>`;
  }
  if (S.key === "mars") {
    html += `<div id="title" style="position:absolute;left:0;right:0;top:${34 * k}px;text-align:center;opacity:0">` +
      `<div style="${big}font-size:${9.5 * k}px;line-height:${10.5 * k}px;letter-spacing:.06em">SUNRISE ON EVERY WORLD</div>` +
      `<div style="font-family:${ctx.theme.fonts.body}, sans-serif;font-size:${3.6 * k}px;font-weight:500;letter-spacing:.32em;margin-top:${2.6 * k}px;color:#d9e4ff">SEVEN WORLDS, SEVEN SUNRISES</div></div>`;
  }
  if (S.key === "earth") {
    // a soft dark veil behind the card (the morning sky behind it is nearly white), the credit and the link in bold
    const veil = `position:absolute;left:50%;top:${29.5 * k}px;width:${150 * k}px;height:${56 * k}px;transform:translate(-50%,-50%);background:radial-gradient(ellipse closest-side,rgba(14,12,22,.62) 0%,rgba(14,12,22,.5) 45%,rgba(14,12,22,.22) 75%,rgba(14,12,22,0) 100%);`;
    const hard = `text-shadow:0 0 ${1.2 * k}px rgba(0,0,0,.8),0 ${0.25 * k}px ${0.7 * k}px rgba(0,0,0,.75),0 0 ${4 * k}px rgba(0,0,0,.5);`;
    html += `<div id="end" style="position:absolute;inset:0;opacity:0"><div style="${veil}"></div>` +
      `<div style="position:absolute;left:0;right:0;top:${14.5 * k}px;text-align:center">` +
      `<div style="${big}font-size:${9 * k}px;line-height:${10 * k}px;letter-spacing:.06em">SUNRISE ON EVERY WORLD</div>` +
      `<div style="height:${0.5 * k}px;width:${16 * k}px;background:${v.accent};margin:${2.4 * k}px auto"></div>` +
      `<div style="font-family:${ctx.theme.fonts.body}, sans-serif;font-size:${4.4 * k}px;font-weight:700;letter-spacing:.04em;color:#ffffff;${hard}">made with schu-video-generator</div>` +
      `<div style="font-family:${ctx.theme.fonts.body}, sans-serif;font-size:${3.7 * k}px;font-weight:700;letter-spacing:.02em;margin-top:${1.6 * k}px;color:#ffe9c4;${hard}">https://github.com/joaopauloschuler/schu-video-generator</div></div></div>`;
  }
  div.innerHTML = html;
  document.body.appendChild(div);
  S.text = {k, box: div}; for (const id of ["title", "name", "rule", "fact", "end"]) S.text[id] = div.querySelector("#" + id);
}
// each comes up in 0.6 s (rising a little, a name's letters closing up) and goes in 0.6 s
function textAt(T) {
  const x = S.text, k = x.k, u = shotTime(T), dur = S.sh.dur;
  const up = (v, len) => 1 - Math.pow(1 - Math.min(1, Math.max(0, v / len)), 3);
  const win = (a, b, fin = 0.6, fout = 0.6) => [up(u - a, fin), 1 - smoothstep(b - fout, b, u)];
  const set = (el, [i, o], rise = 1.6) => { el.style.opacity = (i * o).toFixed(3); el.style.transform = `translateY(${((1 - i) * rise * k).toFixed(2)}px)`; };
  if (x.title) set(x.title, win(...TITLE_AT, 1.2, 1.0), 1.0);
  if (x.name) {
    const at = S.key === "mars" ? [TITLE_AT[1] + 0.8, TITLE_AT[1] + 10.5] : NAME_AT;
    const w = win(...at); set(x.name, w, 1.4);
    x.rule.style.transform = `scaleX(${w[0].toFixed(4)})`;
    x.fact.style.opacity = up(u - at[0] - 0.45, 0.6).toFixed(3);
  }
  if (x.end) set(x.end, win(dur - END_BEFORE, dur + 1, 1.4), 0.6);
}

export async function load(ctx) {
  const W = ctx.width, H = ctx.height, d = ctx.data;
  const key = d.shot;
  if (!SHOTS[key]) throw new Error(`unknown shot ${key}`);
  S = {key, dbg: d.debug ?? {}, H};                       // debug: probes only, never in video.yaml
  S.sh = {...SHOTS[key], ...(S.dbg.shot ?? {})}; S.sh.dur = S.sh.bars * BAR;
  S.visit = {...VISITS[S.sh.visit], ...(S.dbg.visit ?? {})};
  S.v0 = S.visit.bars[0] * BAR; S.vdur = (S.visit.bars[1] - S.visit.bars[0]) * BAR; S.s0 = S.sh.bar * BAR;
  S.first = S.sh.bar === S.visit.bars[0];
  // when the Sun's limb clears the visible horizon (song time), where the visit says at what elevation
  if (S.visit.clears !== undefined) S.hit = S.v0 + (S.visit.clears - S.visit.elev[0]) / (S.visit.elev[1] - S.visit.elev[0]) * S.vdur;
  if (Number(d.bar) !== SHOTS[key].bar) throw new Error(`video.yaml starts ${key} on bar ${d.bar}; the page has ${SHOTS[key].bar}`);
  document.documentElement.style.background = "#000"; document.body.style.background = "#000"; document.body.style.margin = "0"; document.body.style.overflow = "hidden";
  S.R = new THREE.WebGLRenderer({canvas: ctx.canvas, antialias: false});
  S.R.setPixelRatio(1); S.R.setSize(W, H, false);
  S.scene = new THREE.Scene(); S.scene.background = new THREE.Color(0x000000);
  S.cam = new THREE.PerspectiveCamera(pair(S.sh.fov)[0], W / H, 1, 4e8);
  build();
  S.fin = new Finish(S.R, S.scene, S.cam, ctx, {update: (T) => step(T), toneMapping: "aces", antialias: "none", grain: 0.018,
    exposure: () => S.exposure ?? 1, bloom: S.dbg.bloom ?? S.visit.bloom ?? {strength: 0.32, radius: 0.55, threshold: 1.0, scale: 0.5}, vignette: {amount: 0.2, inner: 0.4, outer: 1.3},
    grade: {saturation: 1.05, contrast: 1.03}, dof: false});
  makeText(ctx);
  if (d.words === false) S.text.box.style.display = "none";      // the `clean` variant: thumbnails
}

// the scene's clock t plus where the scene starts in the song: the picture is a function of song time alone
export function frame(t) {
  const T = S.s0 + t;
  S.exposure = gainAt(T) * (S.dbg.gain ?? 1);
  // Mars: the picture lifts 8 % as the limb clears (the hit on bar 3) and settles in a second and a half
  if (S.key === "mars") { const since = T - S.hit; if (since >= 0) S.exposure *= 1 + 0.08 * Math.exp(-since / 0.8); }
  textAt(T);
  S.fin.render(T);
}
