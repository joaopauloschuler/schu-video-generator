// Sunrise on Every World: one page per world, drawn from song time alone.
//
// Each scene of video.yaml opens this script with `data.world` (which world) and `data.bar` (the bar the scene starts
// on, from 0; a bar is 8/3 s). Song time is T = bar × 8/3 + t (+ `data.bars_offset` bars, the seam check's variant),
// wrapped to the 40 s loop. `data.words: false` (the `clean` variant) hides the words.
// Every shot is a sunrise seen from inside (or just over) that world's air: vidgen/space-air's scattering model with the
// world's own air (vidgen/space-bodies' AIRS, the module's Earth and Mars presets, or an air built here from published
// values; see AIRS_HERE and the README's science table), under it the world's sea (vidgen/space-sea), ground
// (vidgen/space-land) or cloud decks (vidgen/space-clouds), the stars behind (vidgen/space-sky), and for the Moon the
// Earth in its sky (vidgen/space-bodies), for Saturn its rings (drawn here: a ray traced to the ring plane, the rings'
// measured optical depths, single scattering on the lit or the unlit face, the planet's shadow).
//
// The sun rises during each shot as a time-lapse: its elevation is a straight line in the shot's own time. Its
// angular size and its light follow the world's distance from it (SUN below); the camera opens up by the same factor
// (a stated exposure: ev = log2 of 1 / flux), so the dimmer worlds are shown as a camera on them would show them.
//
// The loop: the film opens on Mars (its blue sunrise is the hook) and ends on Venus; every shot is a function of song
// time wrapped to 40 s, so the frame after the last is the first, and the seam is a cut like the six others. The Earth's
// three bars (the dawn bar and its two) are one shot. The grain's seed is the
// song time round the loop. The camera trucks right and yaws right a little in every shot: the ground, the sea, the
// clouds and the stars all move left on screen (near things faster): one parallax, one direction.
import * as THREE from "three";
import {air, sunDirection, AIR_GLSL} from "vidgen/space-air";
import {sea} from "vidgen/space-sea";
import {land, vacuum} from "vidgen/space-land";
import {clouds, giantSky, giantAir} from "vidgen/space-clouds";
import {planet} from "vidgen/space-bodies";
import {spaceSky} from "vidgen/space-sky";
import {Finish} from "vidgen/three-finish";
import {smoothstep, trackArrays, hitEnvelope} from "vidgen/music-time";

// ---------- the grid: 90 BPM, a bar of 80 frames (8/3 s), 15 bars = 40 s ----------
const LOOP = 40, BAR = 8 / 3, RAD = Math.PI / 180;
const wrap = (t) => ((t % LOOP) + LOOP) % LOOP;

// ---------- the sun seen from each world: distance (AU, mean), angular radius (degrees), light (Earth = 1) ----------
const SUN_RADIUS_AT_1AU = 0.2665;                     // degrees: the Sun's angular radius from 1 AU
export const DISTANCE = {earth: 1, moon: 1, venus: 0.723, mars: 1.524, titan: 9.537, saturn: 9.537, uranus: 19.19};
export const SUN = Object.fromEntries(Object.entries(DISTANCE).map(([k, d]) => [k, {radius: SUN_RADIUS_AT_1AU / d, light: 1 / (d * d)}]));

// ---------- airs built here (the others are the generator's): see the README's science table ----------
// zenith optical depths per colour (red, green, blue), the scale height as a share of the radius, the haze's forward
// throw (Henyey-Greenstein g). The generator's model sums single scattering exactly and the rest as an isotropic
// series, so a deep air is given an effective depth that keeps the measured colour of the light at the ground (Venus:
// the Venera landers; Titan: the Huygens probe) rather than its full measured depth.
const VENUS_LIGHT = [1.0, 0.45, 0.10];
const AIRS_HERE = {
  // Venus at the surface: CO2 at 92 bar (Rayleigh depth ~16 at 550 nm) and ~30 of sulphuric-acid cloud let through
  // a few per cent of the sunlight, almost none of it blue; scale height 15.9 km at the surface. Effective depths.
  venus: {air: {rayleigh: [0.5, 0.9, 2.0], haze: [0.3, 0.3, 0.3], absorb: [0, 0.02, 0.1], height: 15900 / 6.0518e6, forward: 0.5, twilight: 1.5, glow: [0, 0, 0]},
    radius: 6.0518e6, ground: [0.10, 0.07, 0.05]},
  // Titan: N2 at 1.5 bar; an organic haze (tholins) that absorbs blue; scale height ~40 km near the surface. Effective depths.
  titan: {air: {rayleigh: [0.03, 0.06, 0.15], haze: [1.1, 1.25, 1.4], absorb: [0.04, 0.28, 0.9], height: 40000 / 2.5747e6, forward: 0.65, twilight: 1.5, glow: [0, 0, 0]},
    radius: 2.5747e6, ground: [0.08, 0.05, 0.03]},
};

// ---------- the shots ----------
// start, dur: seconds of song time; elev: the sun's elevation at the shot's start and end (degrees); az: its azimuth
// (0 north, 90 east); look: the camera's heading at the start and its pitch (degrees); fov: vertical field (degrees);
// height: metres over the ground, the sea or the giant's level 0; truck: metres a second to the camera's right; yaw:
// degrees a second to the right; name and fact: the words on screen.
export const SHOTS = {
  // a mackerel sky lit from below before the Sun is up, the glitter path from 30 m over a breezy sea
  earth: {start: 8 * BAR, dur: 3 * BAR, elev: [-1.5, 3.5], az: 90, look: [82, 5.5], fov: 52, height: 30, truck: 14, yaw: 0.5, stop: 0.8,
    name: "Earth", fact: "The low Sun turns <b>gold</b>: air scatters the blue away", accent: "#ffc56b"},
  // from 4 km over a crater field at 20 N, 72 W: the light comes down the rims and across the plain; the camera is opened
  // 3.5 stops for the ground against the light (a few stars are left in; a camera would record none)
  moon: {start: 11 * BAR, dur: 2 * BAR, elev: [0.3, 4.0], az: 90, slant: 0.36, look: [85, -7], fov: 56, height: 4000, truck: 600, yaw: 0.5, stars: 0.3, ev: 3.2,
    name: "The Moon", fact: "No air, no twilight: the sky stays <b>black</b>", accent: "#e4e9f2"},
  // no Sun to see: the overcast is the lamp (lamp: where the model's light stands), the Sun's own height (elev) sets its strength
  venus: {start: 13 * BAR, dur: 2 * BAR, elev: [4, 14], lamp: 70, az: 270, look: [262, -6], fov: 60, height: 1100, truck: 90, yaw: 0.5,
    name: "Venus", fact: "Under the clouds, daylight is dim and <b>orange</b>", accent: "#ffb04a"},
  // stop: the camera closes 1.1 stops through the shot as the Sun climbs, so the glow stays blue
  mars: {start: 0, dur: 2 * BAR, elev: [0.9, 3.2], stop: 1.0, az: 90, look: [80, 2.5], fov: 58, height: 900, truck: 70, yaw: 0.45,
    name: "Mars", fact: "The sunset (and sunrise) on Mars is <b>blue</b>", accent: "#9cc6ff"},
  titan: {start: 2 * BAR, dur: 2 * BAR, elev: [4, 16], az: 90, look: [82, 5], fov: 60, height: 12, truck: 2, yaw: 0.4,
    name: "Titan", fact: "A sea of liquid <b>methane</b> under an orange haze", accent: "#ffbe63"},
  // looking east: the rings come up out of the dawn beside the Sun and climb over the frame
  saturn: {start: 4 * BAR, dur: 2 * BAR, elev: [-0.4, 4.5], az: 80, look: [102, 26], fov: 88, height: 95000, truck: 2500, yaw: 0.35,
    name: "Saturn", fact: "The <b>rings</b> arch across the sky", accent: "#f3dcae"},
  // from over the haze: the decks' relief below, the Sun a point 1.7 arc minutes across
  uranus: {start: 6 * BAR, dur: 2 * BAR, elev: [-0.5, 4], az: 90, look: [82, -9], fov: 60, height: 85000, truck: 2000, yaw: 0.7, bloom: {strength: 0.7, radius: 0.75, threshold: 1.0, scale: 0.5},
    name: "Uranus", fact: "Methane takes the red: a <b>blue-green</b> sky", accent: "#8ff2de"},
};

let S = {}, OFFSET = 0, HITS = null;

// ---------- the score: the kick lifts the picture's brightness a little (never the camera) ----------
function ringOf(track) {                               // the loop's hits at t - 40, t, t + 40
  const n = track.t.length, t = new Float32Array(3 * n), g = new Float32Array(3 * n);
  for (let r = 0; r < 3; r++) for (let i = 0; i < n; i++) { t[r * n + i] = track.t[i] + (r - 1) * LOOP; g[r * n + i] = track.g[i]; }
  return {t, g};
}
const kick = (T) => (HITS && HITS.kick ? Math.min(1, hitEnvelope(HITS.kick, T, 0.16)) : 0);

// ---------- Saturn's rings, seen from inside its air ----------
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
  // ringlets and waves finer than the main rings: faded where they are finer than a pixel
  t *= 1.0 + (1.0 - smoothstep(0.0002, 0.0012, fw)) * 0.45 * (vnoise(r * 2600.0) - 0.5);
  t *= 1.0 + (1.0 - smoothstep(0.002, 0.01, fw)) * 0.3 * (vnoise(r * 520.0) - 0.5);
  return max(t, 0.0);
}
vec3 ringAlbedo(float r) {                                  // single-scattering albedo: the C ring and the Cassini Division darker and greyer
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
// a ray against the oblate ball: the nearest crossing ahead, or -1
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
  if (hit > 0.0 && hit < t) discard;                       // the planet is in the way (under the horizon)
  vec3 X = uPos + t * d; float r = length(X);
  float fw = length(vec2(dFdx(r), dFdy(r)));
  float tau = ringTau(r, fw);
  if (tau <= 0.0) discard;
  float mu = max(abs(dn), 0.01), mu0 = max(abs(dot(s, n)), 0.01);
  float lit = ball(X, s, n) > 0.0 ? 0.0 : 1.0;             // the planet's shadow on the rings
  float same = sign(pn) * sign(dot(s, n));                 // 1: the camera sees the sunlit face
  float P = 1.3;                                           // a mildly backscattering phase, as icy grains
  float I = same > 0.0 ? 0.25 * P * mu0 / (mu0 + mu) * (1.0 - exp(-tau * (1.0 / mu + 1.0 / mu0)))
    : (abs(mu0 - mu) < 1e-3 ? 0.25 * P * tau / mu * exp(-tau / mu) : 0.25 * P * mu0 / (mu0 - mu) * (exp(-tau / mu0) - exp(-tau / mu)));
  // the air between the camera and space: the rings' light is dimmed by it and added to the sky's own (as the Moon in a day sky);
  // towards the horizon the path is long and they go out in the haze
  float up = dot(d, normalize(uAirUp));
  if (asin(clamp(up, -1.0, 1.0)) < -uAirMap.x) discard;
  vec3 through = exp(-airTau(uAirGeo.y, up));
  gl_FragColor = vec4(ringAlbedo(r) * I * lit * uAirLight * through * uRingGain, 0.0);
}`;
function makeRings(sky, lat) {
  const pole = new THREE.Vector3(0, Math.sin(lat * RAD), -Math.cos(lat * RAD));   // north is -z, up is +y
  const uniforms = {...sky.uniforms, uPos: {value: new THREE.Vector3()}, uPole: {value: pole}, uFlat: {value: 1 - 0.098}, uRingGain: {value: S.dbg.ringGain ?? 1}};
  const mat = new THREE.ShaderMaterial({uniforms, vertexShader: "varying vec3 vD; void main() { vD = position; gl_Position = projectionMatrix * vec4(mat3(viewMatrix) * position, 1.0); gl_Position.z = 0.0; }",
    fragmentShader: RING_FRAG, side: THREE.BackSide, depthTest: false, depthWrite: false, toneMapped: false, transparent: true,
    blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor, blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor});
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), mat);
  mesh.frustumCulled = false; mesh.renderOrder = -950;
  return {mesh, uniforms};
}

// ---------- the Sun's disc over the Earth's sea ----------
// The module's film look draws a low Sun's disc hardly brighter than the sky round it, and it is lost. The real disc is
// thousands of times brighter than the sky even on the horizon: here it is drawn again at its true size (0.533 degrees
// across), in the colour the air on its ray leaves it (red on the horizon, yellow a few degrees up), 5 to 28 whites
// bright, hidden under the horizon and behind the clouds, with a lens's glare round it (26 of its radii wide at most).
const SUN_FRAG = /* glsl */`
${AIR_GLSL}
varying vec3 vD;
uniform vec3 uDisc;       // the disc's angular radius, a pixel's angle (radians), its brightness (a factor)
void main() {
  vec3 d = normalize(vD), s = normalize(uAirSun);
  float up = dot(d, normalize(uAirUp)), ang = acos(clamp(dot(d, s), -1.0, 1.0));
  float disc = 1.0 - smoothstep(uDisc.x - 0.7 * uDisc.y, uDisc.x + 0.7 * uDisc.y, ang);
  float above = smoothstep(-uAirMap.x - 0.5 * uDisc.y, -uAirMap.x + 0.5 * uDisc.y, asin(clamp(up, -1.0, 1.0)));
  // the glare round it (a lens's): in the disc's own colour, as much of it as of the disc is over the horizon
  float off = max(ang - uDisc.x, 0.0) / uDisc.x, sunUp = asin(clamp(dot(s, normalize(uAirUp)), -1.0, 1.0)) + uAirMap.x;
  float shown = smoothstep(-uDisc.x, uDisc.x, sunUp), glare = shown * (1.0 - smoothstep(10.0, 26.0, off)) * (0.9 / (1.0 + 1.2 * off * off) + 0.22 / (1.0 + off));
  if (above * (disc + glare) <= 0.0) discard;
  vec3 through = exp(-airTau(uAirGeo.y, up)), atSun = exp(-airTau(uAirGeo.y, max(dot(s, normalize(uAirUp)), -sin(uAirMap.x))));
  float most = max(max(through.r, through.g), max(through.b, 1e-9)), mostS = max(max(atSun.r, atSun.g), max(atSun.b, 1e-9));
  float limb = 1.0 - 0.45 * (1.0 - sqrt(max(1.0 - pow(ang / uDisc.x, 2.0), 0.0)));
  vec3 col = through / most * mix(5.0, 28.0, sqrt(most)) * limb * disc + atSun / mostS * mix(0.9, 2.2, sqrt(mostS)) * glare * (1.0 - disc);
  gl_FragColor = vec4(col * above * uDisc.z, 0.0);
}`;
function makeSun(sky, radius, pixel, gain) {
  const uniforms = {...sky.uniforms, uDisc: {value: new THREE.Vector3(radius * RAD, pixel, gain)}};
  const mat = new THREE.ShaderMaterial({uniforms, vertexShader: "varying vec3 vD; void main() { vD = position; gl_Position = projectionMatrix * vec4(mat3(viewMatrix) * position, 1.0); gl_Position.z = 0.0; }",
    fragmentShader: SUN_FRAG, side: THREE.BackSide, depthTest: false, depthWrite: false, toneMapped: false, transparent: true,
    blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor, blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor});
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), mat);
  mesh.frustumCulled = false; mesh.renderOrder = -950;
  return mesh;
}

// ---------- the Earth in the Moon's sky ----------
// The Moon keeps one face to the Earth, so from a place on it the Earth stays where it is: straight over the middle of
// the near side (latitude 0, longitude 0; libration and parallax, a few degrees, left out). From latitude `lat` and
// longitude `lon` (degrees, east positive) it stands asin(cos lat cos lon) up, at the azimuth atan2(-sin lon, -sin lat cos lon).
const MOON_SITE = [20, -72];
const earthFrom = (lat, lon) => [Math.asin(Math.cos(lat * RAD) * Math.cos(lon * RAD)) / RAD, Math.atan2(-Math.sin(lon * RAD), -Math.sin(lat * RAD) * Math.cos(lon * RAD)) / RAD];

// ---------- building one world ----------
function build(name) {
  const R = S.R, scene = S.scene, sh = S.sh, sun = SUN[name];
  const D = S.dbg;
  const stars = spaceSky(R, {seed: 23, look: "natural", brightness: D.stars ?? sh.stars ?? 0.9}); scene.add(stars.object);
  // a camera on each world opens up by the light it lacks: ev = log2(1 / light) (on Venus it closes a little)
  const common = {sun: sunDirection(sh.elev[0], sh.az), stars, scene, sunSize: sun.radius, light: sun.light, ev: Math.log2(1 / sun.light) + (sh.ev ?? 0), exposure: "film", quality: "standard"};
  let what;
  if (name === "earth") what = "earth";
  else if (name === "moon") what = vacuum(1.7374e6);
  else if (name === "mars") what = "mars";
  else if (name === "saturn" || name === "uranus") what = giantAir(name);
  else what = AIRS_HERE[name];
  if (name === "venus") {
    // through ~30 optical depths of cloud no disc is seen; the light at the ground is a few per cent of the sunlight over
    // the clouds, so the camera meters it (exposure "auto": the brightness of the view sets the stops), and `ev` darkens it
    common.disc = false; common.color = VENUS_LIGHT; common.ev = -0.5;
    common.shadows = false;                             // under a closed deck the light is diffuse: no shadows in the air
  }
  if (D.air && what.air) what = {...what, air: {...what.air, ...D.air}};
  Object.assign(common, D.common ?? {});
  const sky = S.sky = air(R, what, common); scene.add(sky.object);
  S.parts = []; S.ground = null;
  const q = "fast";                                     // the decks, sea and ground at a third of the picture (the costs: README)
  if (name === "earth") {
    S.parts.push(sea(R, sky, {state: "breeze", seed: 3, quality: "standard", ...(D.sea ?? {})}));
    // altocumulus at 4.2 km (a mackerel sky: lit pink from below while the sea is still in the world's shadow) under cirrus;
    // the wind is the time-lapse's (the Sun's 5 degrees take 20 minutes): the field drifts to the left, as the camera's truck makes everything do
    S.parts.push(clouds(R, sky, {decks: [{type: "stratus", name: "alto", base: 4200, top: 4700, cover: 0.5, size: 1500, density: 0.004, floor: 0.2, rise: 0.5, stretch: 1.3}, {type: "cirrus", cover: 0.5}],
      seed: 4, wind: 220, direction: 350, quality: "standard", ...(D.clouds ?? {})}));
  } else if (name === "moon") {
    S.ground = land(R, sky, {preset: "airless", at: MOON_SITE, quality: "standard", ...(D.land ?? {})}); S.parts.push(S.ground);
    // the Earth over the eastern horizon: from a place 59 degrees west on the near side it stands 31 degrees up in the east;
    // lit by the same Sun (31 degrees from it in the sky), it shows a crescent about 7 % lit, its horns turned up
    const e = S.earth = planet(R, "earth", {spin: "locked"});
    const dist = 3.0e5, rad = dist * Math.tan(0.95 * RAD);                     // 1.9 degrees across (12,742 km at 384,400 km)
    S.earthDir = new THREE.Vector3(...sunDirection(...earthFrom(...(D.site ?? MOON_SITE)))).multiplyScalar(dist);
    e.object.scale.setScalar(rad);
    e.object.traverse((o) => { o.renderOrder = -950; o.frustumCulled = false; });
    scene.add(e.object);
  } else if (name === "venus") {
    // basalt plains with low ridges, few craters (Venus's surface is young), grey rock lit by orange light
    S.ground = land(R, sky, {world: {type: "desert", seed: 41, craters: 0.1, caps: 0, canyons: 0, volcanoes: 0, palette: D.palette ?? [0x6e645a, 0x3c3632, 0x80746a, 0xa09a90]},
      at: [-30, -40], quality: "standard", craters: {density: 0.03}, mountains: {height: 2600, base: 0.8, length: 14000}, rough: {height: 150, length: 1200}, ...(D.land ?? {})}); S.parts.push(S.ground);
  } else if (name === "mars") {
    S.ground = land(R, sky, {preset: "mars", at: [-8, 40], quality: "standard", mountains: {height: 1500, base: 0.5}, ...(D.land ?? {})}); S.parts.push(S.ground);
  } else if (name === "titan") {
    S.parts.push(sea(R, sky, {state: "calm", water: "methane", gravity: 1.352, seed: 5, quality: q}));
  } else if (name === "saturn" || name === "uranus") {
    const g = giantSky(name, {scale: sky.model.H, latitude: name === "saturn" ? 20 : 30, ...(D.giant ?? {})});
    if (D.decks) g.decks = g.decks.map((k) => ({...k, ...(D.decks[k.name] ?? {})}));
    S.parts.push(clouds(R, sky, {...g, quality: q, ...(D.clouds ?? {})}));
  }
  // the flight's level over land: the mean height of the ground under the whole path (65 places along it), so the camera
  // glides at one height (following the ground under it made it bob over every crater and rim); never less than 300 m
  // over the highest of them
  S.level = 0;
  if (S.ground) {
    const right = [Math.cos(sh.look[0] * RAD), Math.sin(sh.look[0] * RAD)], hs = Array.from({length: 65}, (_, i) => S.ground.heightAt(right[0] * sh.truck * sh.dur * i / 64, right[1] * sh.truck * sh.dur * i / 64));
    S.level = Math.max(hs.reduce((a, b) => a + b, 0) / hs.length, Math.max(...hs) + 300 - sh.height);
    if (D.log) console.log(`level ${S.level.toFixed(1)} m; ground under the path ${Math.min(...hs).toFixed(1)} to ${Math.max(...hs).toFixed(1)} m`);
  }
  for (const p of S.parts) scene.add(p.object);
  if (name === "earth") scene.add(makeSun(sky, sun.radius, sh.fov * RAD / S.H, D.sunGain ?? 1));
  if (name === "saturn") { S.rings = makeRings(sky, 20); scene.add(S.rings.mesh); }
}

// ---------- the camera and the sun at song time T ----------
// the shot's own time (a hair under 0 is 0, not 40: song times are sums of floats)
const localTime = (T) => { const v = wrap(T - SHOTS[S.name].start); return v > LOOP - 1e-6 ? v - LOOP : v; };
const elevAt = (T) => S.dbg.elev ?? S.sh.elev[0] + (S.sh.elev[1] - S.sh.elev[0]) * localTime(T) / S.sh.dur;
// the camera's own stops through the shot (a function of song time): Venus's light through its overcast grows as the
// sine of the Sun's height (the overcast lets through a share of what falls on it)
function gainAt(T) {
  const sh = S.sh;
  if (sh.lamp) return Math.sin(elevAt(T) * RAD) / Math.sin(sh.elev[1] * RAD);
  if (sh.stop) return Math.pow(2, -sh.stop * localTime(T) / sh.dur);
  return 1;
}
function step(T) {
  const sh = S.sh, u = localTime(T), c = S.cam, d = S.dbg;
  const elev = elevAt(T);
  // Venus: the lamp is the overcast, not the Sun (sh.lamp: where the model's light stands); the Sun's own height sets how much comes through
  const sunDir = sunDirection(d.lamp ?? sh.lamp ?? elev, sh.az + (sh.slant ?? 0) * (elev - sh.elev[0]));
  const head = (sh.look[0] + sh.yaw * u) * RAD, pitch = (d.pitch ?? sh.look[1]) * RAD;
  const right = [Math.cos(sh.look[0] * RAD), 0, Math.sin(sh.look[0] * RAD)];     // heading 0 north (-z), 90 east (+x): its right
  const x = right[0] * sh.truck * u, z = right[2] * sh.truck * u;
  const y = sh.height + S.level;                        // a level glide: the height never follows the ground under the camera
  c.position.set(x, y, z);
  const f = [Math.sin(head) * Math.cos(pitch), Math.sin(pitch), -Math.cos(head) * Math.cos(pitch)];
  c.up.set(0, 1, 0); c.lookAt(x + f[0], y + f[1], z + f[2]);
  c.updateMatrixWorld();
  S.sky.update(u, {camera: c, sun: sunDir});
  for (const p of S.parts) p.update(u, {camera: c});
  if (S.earth) { S.earth.update(u, {sun: sunDir}); S.earth.object.position.set(x, y, z).add(S.earthDir); }
  if (S.rings) { const H = 6.0268e7; S.rings.uniforms.uPos.value.set(x / H, (H + y) / H, z / H); }
}

// ---------- the words: top left, inside the Shorts' safe area ----------
// A world's name is set large in wide capitals over a short rule in the world's own colour (the accent: the colour of
// its light), one true line under it with its one word that matters in that colour. Mars opens the film, so its words
// are the hook: three large lines that stand on frame 0 (they say the name and the line at once), and after them the
// film's title for the rest of the shot.
const HOOK = ["Sunrise", "on Mars", "is blue"];           // true of the sunset as well: the glow round a low Sun
function makeText(ctx) {
  const div = document.createElement("div"), sh = SHOTS[S.name], k = ctx.width / 100;
  const shadow = `text-shadow:0 0 ${2.6 * k}px rgba(0,0,0,.42),0 ${0.25 * k}px ${0.9 * k}px rgba(0,0,0,.55);`;
  div.style.cssText = `position:fixed;left:${7.5 * k}px;top:${ctx.height * 0.098}px;width:${82 * k}px;font-family:${ctx.theme.fonts.heading}, sans-serif;color:#fff8ee;${shadow}pointer-events:none;`;
  const big = `white-space:nowrap;font-weight:800;will-change:transform;`;
  const rule = (id) => `<div id="${id}" style="height:${0.42 * k}px;width:${15 * k}px;background:${sh.accent};margin:${1.5 * k}px 0 ${2.1 * k}px;transform-origin:left center;box-shadow:0 0 ${1.2 * k}px rgba(0,0,0,.35)"></div>`;
  if (S.name === "mars") {
    div.innerHTML = `<div id="hook" style="position:absolute;left:0;top:0"><div style="${big}font-size:${14.4 * k}px;line-height:${15.2 * k}px;letter-spacing:.04em">` +
      `${HOOK[0].toUpperCase()}<br>${HOOK[1].toUpperCase()}<br><span style="color:${sh.accent}">${HOOK[2].toUpperCase()}</span></div>${rule("hookrule")}</div>` +
      `<div id="title" style="position:absolute;left:0;top:0;opacity:0"><div style="${big}font-size:${8.7 * k}px;line-height:${10.4 * k}px;letter-spacing:.05em">SUNRISE ON<br>EVERY WORLD</div>${rule("rule")}</div>`;
  } else {
    div.innerHTML = `<div id="name" style="${big}opacity:0;font-size:${10.6 * k}px;line-height:${12.5 * k}px">${sh.name.toUpperCase()}</div>${rule("rule")}` +
      `<div id="fact" style="font-family:${ctx.theme.fonts.body}, sans-serif;font-size:${4.35 * k}px;font-weight:500;line-height:1.3;letter-spacing:.01em;width:${72 * k}px;text-wrap:balance;opacity:0">${sh.fact.replace("<b>", `<b style="color:${sh.accent};font-weight:700">`)}</div>`;
  }
  document.body.appendChild(div);
  S.text = {k, box: div}; for (const id of ["hook", "title", "name", "rule", "fact"]) S.text[id] = div.querySelector("#" + id);
}
// the words at song time T: each comes up in 0.5 s (rising a little, a name's letters closing up) and goes 0.45 s before
// the cut. The hook alone does not come up: it stands on the film's first frame (the seam is a cut from Venus, whose
// words are gone by then).
function textAt(T) {
  const sh = SHOTS[S.name], x = S.text, k = x.k, u = localTime(T);
  const ease = (v) => 1 - Math.pow(1 - Math.min(1, Math.max(0, v)), 3);
  const win = (a, b, fin = 0.5, fout = 0.45) => [ease((u - a) / fin), 1 - smoothstep(b - fout, b, u)];
  const set = (el, [i, o], rise = 1.6, track = null) => {
    el.style.opacity = (i * o).toFixed(3); el.style.transform = `translateY(${((1 - i) * rise * k).toFixed(2)}px)`;
    if (track) el.style.letterSpacing = `${(track[0] + (track[1] - track[0]) * i).toFixed(4)}em`;
  };
  if (S.name === "mars") {
    x.hook.style.opacity = (1 - smoothstep(2.1, 2.5, u)).toFixed(3);
    const t = win(2.55, sh.dur, 0.6); set(x.title, t); x.rule.style.transform = `scaleX(${t[0].toFixed(4)})`;
    return;
  }
  const name = win(0.12, sh.dur), fact = win(0.55, sh.dur);
  set(x.name, name, 1.6, [0.24, 0.1]); set(x.fact, fact, 1.0);
  x.rule.style.opacity = (name[0] * name[1]).toFixed(3); x.rule.style.transform = `scaleX(${name[0].toFixed(4)})`;
}

export async function load(ctx) {
  const W = ctx.width, H = ctx.height, d = ctx.data;
  S = {name: d.world, dbg: d.debug ?? {}, H};               // debug: {elev, pitch, shot: {...}}: probes only, never in video.yaml
  S.sh = {...SHOTS[S.name], ...(S.dbg.shot ?? {})};
  OFFSET = (Number(d.bar ?? 0) + Number(d.bars_offset ?? 0)) * BAR;          // bars from the song's start: exact multiples of 8/3 s
  if (ctx.music) { const raw = trackArrays(ctx.music, {hits: {kick: ["kick"]}}); HITS = {}; for (const [k, v] of Object.entries(raw.hits)) HITS[k] = ringOf(v); }
  document.documentElement.style.background = "#000"; document.body.style.background = "#000"; document.body.style.margin = "0"; document.body.style.overflow = "hidden";
  S.R = new THREE.WebGLRenderer({canvas: ctx.canvas, antialias: false});
  S.R.setPixelRatio(1); S.R.setSize(W, H, false);
  S.scene = new THREE.Scene(); S.scene.background = new THREE.Color(0x000000);
  S.cam = new THREE.PerspectiveCamera(S.sh.fov, W / H, 1, 4e8);
  build(S.name);
  S.fin = new Finish(S.R, S.scene, S.cam, ctx, {update: (T) => step(T), toneMapping: "aces", antialias: "none", grain: 0.018,
    exposure: () => S.exposure ?? 1, bloom: S.dbg.bloom ?? S.sh.bloom ?? {strength: 0.32, radius: 0.55, threshold: 1.0, scale: 0.5}, vignette: {amount: 0.22, inner: 0.35, outer: 1.25},
    grade: {saturation: 1.05, contrast: 1.03}, dof: false});
  makeText(ctx);
  if (d.words === false) S.text.box.style.display = "none";      // the `clean` variant: thumbnails
}

// the scene's clock t plus where the scene starts in the song (and the seam check's offset); the grain follows song time round the loop
export function frame(t) {
  const T = wrap(t + OFFSET);
  S.exposure = (1 + 0.035 * kick(T)) * gainAt(T) * (S.dbg.gain ?? 1);
  textAt(T);
  S.fin.render(T);
}
