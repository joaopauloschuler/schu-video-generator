// TWIN DAWN: Morning Drive draft G (mdG). 13 web_cut scenes of 4 bars on assets/music/morning_G.yaml
// (G minor, 69.2307692 BPM, bar = 3.4666667 s). Space-only star formation, two protostars ("call" and "answer"),
// night -> G-major daybreak. Rigid sky (fixed FOV, no zoom/flicker/flash), zero-yaw flight: roll + pitch only,
// minimum-jerk inputs. Everything exists from frame 0 of a scene; light changes are slow ramps (>= 2 bars).
// Review 3: soft echo bubbles (03/08), proplyd contrast, wider pillars, smooth disk, thin soft rings + toned-down 13.
// Review 2: brighter, larger heroes (01,03,05-09,12,13 rebuilt; 02,04,10,11 untouched), milky band only in 02/04/11 (+faint 13).
// Review 1: noise-textured sprites (no discs), dark starry sky in every scene, visible steady shafts, per-scene far field.
import * as THREE from "three";
import {clamp, smoothstep, rng} from "vidgen/music-time";
import {setStage} from "vidgen/three-kit";
import {Finish} from "vidgen/three-finish";
import {spaceSky} from "vidgen/space-sky";
import {titleCard, endCard} from "vidgen/title-cards";

const BAR = 4 * 60 / 69.2307692, DUR = 4 * BAR, FOV = 50, HZ = 120, D2R = Math.PI / 180, TAU = 2 * Math.PI, NS = 4;

const PAL = {ink: 0x05060d, ink2: 0x0b1022, slate: 0x1a2238, slate2: 0x2c3550,
  A: 0x9fe3c4, A2: 0x4c9a82,           // voice A (men): silver-jade
  B: 0xe8b48a, B2: 0xa86f52,           // voice B (women): pale copper
  amber: 0xffb45e, amber2: 0xffd59a, pearl: 0xfff4e2, day: 0xf6f8ff, ember: 0xb2482a};

// ---------- FLIGHT (bars are scene bars 0..4; inputs [startBar, durBars, deltaDeg], 5th-order min-jerk) ----------
// Caps (Reely): roll accel <= 1.8 deg/s^2, pitch <= 1.2 deg/s^2; peak accel = 5.77*delta/T^2. Speed 5..12 u/s.
// sky: far field per scene {p: galactic pole, c: centre, mw: milky way, d: star density, n: nebulae, g: galaxies, b: brightness}
const SCN = {
  ink:       {v: 5,  bank0: -4, pitch0: 0,  roll: [[0.4, 2.6, 9]],                pitch: [[1, 3, 3]],                   exp: 1.15, sat: 0.92, temp: -0.04, bloom: 0.55, sky: {p: [0.9, 0.4, 0], c: [0, 0, -1], mw: 0, d: 0.6, n: 0, g: 0, b: 0.55}},
  embers:    {v: 6,  bank0: 5,  pitch0: -1, roll: [[0, 1.8, -10], [2.3, 1.7, 6]],  pitch: [[0.5, 3, -4]],                exp: 0.94, sat: 0.95, temp: -0.03, bloom: 0.55, sky: {p: [-0.6, 0.8, 0], c: [0, 0, -1], mw: 0.7, d: 0.8, n: 1, g: 0, b: 0.6}},
  firstecho: {v: 7,  bank0: -6, pitch0: 1,  roll: [[0, 2.2, 12], [2.4, 1.6, -5]],  pitch: [[0, 2, 2], [2, 2, -4]],       exp: 1.20, sat: 0.96, temp: -0.03, bloom: 0.60, sky: {p: [0, 0.15, 1], c: [1, 0, 0], mw: 0.15, d: 1.2, n: 0, g: 1, b: 0.65}},
  twinjets:  {v: 10, bank0: -2, pitch0: 0,  roll: [[0, 2, 14], [2.2, 1.8, -11]],   pitch: [[1, 2, 3]],                   exp: 0.96, sat: 0.98, temp: -0.02, bloom: 0.65, sky: {p: [1, 0.05, 0], c: [0, 0, -1], mw: 1.0, d: 1.0, n: 1, g: 0, b: 0.7}},
  mirror:    {v: 8,  bank0: 3,  pitch0: 3,  roll: [[0, 1.6, -8], [1.9, 2.1, 12]],  pitch: [[1, 2.5, -6]],                exp: 1.15, sat: 1.00, temp: -0.01, bloom: 0.65, sky: {p: [0, -0.2, 1], c: [0, 1, 0], mw: 0.1, d: 0.7, n: 2, g: 0, b: 0.6}},
  proplyds:  {v: 7,  bank0: -3, pitch0: -1, roll: [[0, 2.5, 10], [2.7, 1.3, -4]],  pitch: [[0, 4, 4]],                   exp: 1.00, sat: 1.00, temp: 0.00,  bloom: 0.65, sky: {p: [0.3, 0.2, 1], c: [0, 1, 0], mw: 0, d: 0.9, n: 1, g: 1, b: 0.7}},
  front:     {v: 10, bank0: 6,  pitch0: 0,  roll: [[0, 2.2, -15], [2.4, 1.6, 7]],  pitch: [[0, 4, 7]],                   exp: 1.10, sat: 1.02, temp: 0.01,  bloom: 0.70, sky: {p: [0, 0.3, 1], c: [1, 0, 0], mw: 0, d: 1.5, n: 0, g: 1, b: 0.85}},
  shells:    {v: 7,  bank0: -4, pitch0: 0,  roll: [[0, 2, 10], [2, 2, -8]],        pitch: [[1, 2, -4], [3, 1, 2]],       exp: 1.10, sat: 1.02, temp: 0.01,  bloom: 0.65, sky: {p: [0.7, -0.7, 0.15], c: [0, 0, -1], mw: 0, d: 1.0, n: 2, g: 0, b: 0.75}},
  braid:     {v: 9,  bank0: 5,  pitch0: 1,  roll: [[0, 2.3, -15], [2.3, 1.7, 9]], pitch: [[1, 2.3, 5], [3.3, 0.7, -1]], exp: 1.20, sat: 1.04, temp: 0.02,  bloom: 0.65, sky: {p: [0.1, 0.1, 1], c: [0, 1, 0], mw: 0, d: 1.6, n: 0, g: 3, b: 0.8}},
  cocoon:    {v: 8,  bank0: -3, pitch0: 0,  roll: [[0, 1.8, 8], [2, 2, -11]],      pitch: [[1, 2, -3], [3, 1, 1.5]],     exp: 1.00, sat: 1.05, temp: 0.03,  bloom: 0.70, sky: {p: [1, 1, 0.3], c: [0, 0, -1], mw: 0.4, d: 0.6, n: 0, g: 0, b: 0.6}},
  breakout:  {v: 11, bank0: 2,  pitch0: 1,  roll: [[0, 2, -14], [2.1, 1.9, 10]],   pitch: [[0, 4, 6]],                   exp: 1.00, sat: 1.06, temp: 0.04,  bloom: 0.75, sky: {p: [1, -0.3, 0.2], c: [0, 0, -1], mw: 0.8, d: 1.1, n: 1, g: 1, b: 0.95}},
  disk:      {v: 9,  bank0: 6,  pitch0: -6, roll: [[0, 3, -12]],                   pitch: [[0, 3, 4]],                   exp: 1.25, sat: 1.06, temp: 0.04,  bloom: 0.65, sky: {p: [0.4, 0.6, 0.7], c: [0, 0, -1], mw: 0, d: 1.3, n: 1, g: 2, b: 1.0}},
  daybreak:  {v: 6,  bank0: -4, pitch0: 2,  roll: [[0, 3, 4]],                     pitch: [[0, 3, -2]],                  exp: 0.95, sat: 1.08, temp: 0.05,  bloom: 0.75, sky: {p: [0.5, 0.85, 0.2], c: [0, 0, -1], mw: 0.2, d: 1.6, n: 1, g: 2, b: 1.15}},
};
const ORDER = Object.keys(SCN);

const mj = (u) => { u = clamp(u, 0, 1); return u * u * u * (10 - 15 * u + 6 * u * u); };
const ang = (list, base, bars) => list.reduce((a, [s, d, dv]) => a + dv * mj((bars - s) / d), base);

// ---------- state ----------
let R, S, C, fin, card = null, mode, t0, cfg, rnd, PUFF, SKY, path, NP, CAM0;
const SH = [], G = new Array(8).fill(1), FX = {exposure: 1, fade: 1};
let BACK = null, ramp = () => {};

// path: integrated once in fixed 1/120 s steps from scene start (stateless per frame)
function buildPath() {
  NP = Math.ceil(DUR * HZ) + 2; path = new Float32Array(NP * 3);
  let x = 0, y = 0, z = 0;
  for (let i = 0; i < NP; i++) {
    path[i * 3] = x; path[i * 3 + 1] = y; path[i * 3 + 2] = z;
    const th = ang(cfg.pitch, cfg.pitch0, (i + 0.5) / HZ / BAR) * D2R;
    y += cfg.v * Math.sin(th) / HZ; z -= cfg.v * Math.cos(th) / HZ;
  }
}
function pathAt(t) {   // linear extrapolation outside [0, DUR]
  const tc = clamp(t, 0, (NP - 1.001) / HZ), f = tc * HZ, i = Math.floor(f), u = f - i, out = [0, 0, 0];
  for (let k = 0; k < 3; k++) out[k] = path[i * 3 + k] * (1 - u) + path[i * 3 + 3 + k] * u;
  if (t !== tc) {
    const th = ang(cfg.pitch, cfg.pitch0, (t < 0 ? 0 : 4)) * D2R, e = t - tc;
    out[1] += cfg.v * Math.sin(th) * e; out[2] -= cfg.v * Math.cos(th) * e;
  }
  return out;
}

// ---------- colour + random + screen helpers ----------
const rgb = (hex, m = 1) => { const c = new THREE.Color(hex); return [c.r * m, c.g * m, c.b * m]; };
const mixc = (a, b, u) => [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u];
const scale = (a, m) => [a[0] * m, a[1] * m, a[2] * m];
const add3 = (a, b, m = 1) => [a[0] + b[0] * m, a[1] + b[1] * m, a[2] + b[2] * m];
const norm = (v) => { const l = Math.hypot(v[0], v[1], v[2]) || 1; return [v[0] / l, v[1] / l, v[2] / l]; };
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const gauss = () => (rnd() + rnd() + rnd() - 1.5) / 1.5;
const pick = (a, b) => a + (b - a) * rnd();
const unit = () => { const z = 2 * rnd() - 1, a = TAU * rnd(), r = Math.sqrt(1 - z * z); return [r * Math.cos(a), r * Math.sin(a), z]; };
const ss = (a, b, t) => smoothstep(a, b, t);
// screen angle of the segment a->b, seen from the mid-scene camera (zero roll): aligns elongated sprites with 3D structure
const scr = (p) => { const k = 1 / Math.max(CAM0[2] - p[2], 1); return [(p[0] - CAM0[0]) * k, (p[1] - CAM0[1]) * k]; };
const sang = (a, b) => { const p = scr(a), q = scr(b); return Math.atan2(q[1] - p[1], q[0] - p[0]); };
// mottled lighting: random facing biased toward the light source L
function lit(base, light, k, x, y, z, L) {
  const d = norm([L[0] - x, L[1] - y, L[2] - z]), n = unit();
  return mixc(base, light, k * Math.pow(0.5 + 0.5 * (n[0] * d[0] + n[1] * d[1] + n[2] * d[2]), 3));
}

// ---------- billboards: one depth-sorted set, premultiplied blend (occl 1 = dust that hides, 0 = pure additive glow) ----------
const VS = `
attribute vec3 iPos; attribute vec4 iCol; attribute vec4 iS; attribute vec2 iX;
uniform float uG[8]; uniform float uFar; uniform float uRoll;
varying vec2 vUv; varying vec3 vRgb; varying float vA; varying float vOcc;
void main(){
  vec4 mv = modelViewMatrix * vec4(iPos, 1.0);
  float d = -mv.z, sz = max(iS.x, iS.y), a = iS.z - uRoll, c = cos(a), s = sin(a);
  vec2 p = position.xy * iS.xy;
  mv.xy += vec2(c * p.x - s * p.y, s * p.x + c * p.y);
  gl_Position = projectionMatrix * mv;
  vUv = vec2((iX.x + position.x + 0.5) / ${NS}.0, position.y + 0.5);
  vA = iCol.a * uG[int(iX.y + 0.5)] * smoothstep(0.12, 0.8, d / sz) * (1.0 - smoothstep(uFar * 0.6, uFar, d));
  vRgb = iCol.rgb; vOcc = iS.w;
}`;
const FS = `
uniform sampler2D map; varying vec2 vUv; varying vec3 vRgb; varying float vA; varying float vOcc;
void main(){ float a = texture2D(map, vUv).a * vA; if (a < 0.002) discard; gl_FragColor = vec4(vRgb * a, a * vOcc); }`;

class Puffs {
  constructor() { this.p = []; this.c = []; this.s = []; this.x = []; this.n = 0; }
  add(x, y, z, sx, sy, rot, col, a, occl, slot = 0, group = 0) {
    this.p.push(x, y, z); this.c.push(col[0], col[1], col[2], a); this.s.push(sx, sy, rot, occl); this.x.push(slot, group); this.n++;
  }
  build(scene, tex) {
    const n = this.n, g = new THREE.InstancedBufferGeometry(), q = new THREE.PlaneGeometry(1, 1);
    g.index = q.index; g.setAttribute("position", q.getAttribute("position"));
    this.src = {iPos: [Float32Array.from(this.p), 3], iCol: [Float32Array.from(this.c), 4], iS: [Float32Array.from(this.s), 4], iX: [Float32Array.from(this.x), 2]};
    this.att = {};
    for (const [k, [arr, w]] of Object.entries(this.src)) {
      this.att[k] = new THREE.InstancedBufferAttribute(new Float32Array(arr.length), w).setUsage(THREE.DynamicDrawUsage);
      g.setAttribute(k, this.att[k]);
    }
    g.instanceCount = n;
    this.u = {map: {value: tex}, uG: {value: G.slice()}, uFar: {value: 2600}, uRoll: {value: 0}};
    const m = new THREE.ShaderMaterial({uniforms: this.u, vertexShader: VS, fragmentShader: FS, transparent: true, depthTest: false, depthWrite: false,
      blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor});
    this.mesh = new THREE.Mesh(g, m); this.mesh.frustumCulled = false; this.mesh.renderOrder = 0; scene.add(this.mesh);
    this.key = new Float32Array(n); this.idx = Array.from({length: n}, (_, i) => i);
  }
  sort(cam) {   // back to front along the view axis
    const f = new THREE.Vector3(); cam.getWorldDirection(f);
    const P = this.src.iPos[0], cx = cam.position.x, cy = cam.position.y, cz = cam.position.z, key = this.key;
    for (let i = 0; i < this.n; i++) key[i] = (P[i * 3] - cx) * f.x + (P[i * 3 + 1] - cy) * f.y + (P[i * 3 + 2] - cz) * f.z;
    this.idx.sort((a, b) => key[b] - key[a]);
    for (const k of Object.keys(this.src)) {
      const [arr, w] = this.src[k], dst = this.att[k].array;
      for (let j = 0; j < this.n; j++) { const s = this.idx[j] * w, d = j * w; for (let c = 0; c < w; c++) dst[d + c] = arr[s + c]; }
      this.att[k].needsUpdate = true;
    }
  }
}

// atlas of noise sprites (alpha only, zero at every edge: no circles):
// 0 = billowy domain-warped fbm cloud, 1 = ridged filament (streaks along x), 2 = soft star glow, 3 = tattered dust with holes
function atlas(seed) {
  const W = 256, cv = document.createElement("canvas"); cv.width = W * NS; cv.height = W;
  const g = cv.getContext("2d"), img = g.createImageData(W * NS, W), r = rng(seed), P = new Float32Array(1024);
  for (let i = 0; i < 1024; i++) P[i] = r();
  const h = (x, y) => P[((Math.imul(x, 73856093) ^ Math.imul(y, 19349663)) >>> 0) & 1023];
  const vn = (x, y) => { const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi, u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
    const a = h(xi, yi), b = h(xi + 1, yi), c = h(xi, yi + 1), d = h(xi + 1, yi + 1); return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v; };
  const fbm = (x, y) => { let s = 0, a = 0.5, f = 1; for (let i = 0; i < 5; i++) { s += a * vn(x * f, y * f); f *= 2.03; a *= 0.5; } return s / 0.97; };
  for (let k = 0; k < NS; k++) {
    for (let j = 0; j < W; j++) for (let i = 0; i < W; i++) {
      const x = (i + 0.5) / W * 2 - 1, y = (j + 0.5) / W * 2 - 1, r0 = Math.hypot(x, y), win = 1 - ss(0.78, 0.98, r0), o = 13.7 * k;
      const wx = x + 0.45 * (fbm(x * 1.8 + o, y * 1.8 + 3) - 0.5), wy = y + 0.45 * (fbm(x * 1.8 + 7, y * 1.8 + o) - 0.5), rr = Math.hypot(wx, wy);
      let a = 0;
      if (k === 0) a = (1 - ss(0.15, 0.85, rr)) * Math.pow(fbm(wx * 2.6 + o, wy * 2.6), 1.7) * 2.2;
      else if (k === 1) { const n = 1 - Math.abs(2 * fbm(wx * 1.2 + o, wy * 5.5) - 1); a = (1 - ss(0.2, 0.9, Math.hypot(wx, wy * 1.6))) * Math.pow(n, 3) * 1.8; }
      else if (k === 2) a = 0.85 * Math.exp(-r0 * r0 * 28) + 0.22 * Math.exp(-r0 * r0 * 5);
      else a = (1 - ss(0.2, 0.88, rr)) * ss(0.4, 0.68, fbm(wx * 3.4 + o, wy * 3.4 + 5)) * 1.1;
      const q = (j * W * NS + k * W + i) * 4;
      img.data[q] = img.data[q + 1] = img.data[q + 2] = 255; img.data[q + 3] = Math.round(255 * clamp(a * win, 0, 1));
    }
  }
  g.putImageData(img, 0, 0);
  return new THREE.CanvasTexture(cv);
}

// ---------- sprite helpers ----------
// absorbing dust (normal blend, dark tint), tattered/billowy noise, elongated
function dust(x, y, z, s, col, a, occl = 1, group = 0, rot = TAU * rnd(), asp = pick(1, 2.2)) {
  const k = Math.sqrt(asp); PUFF.add(x, y, z, s * k, s / k, rot, col, a, occl, rnd() < 0.5 ? 0 : 3, group);
}
// lit gas (additive), billowy or filamentary
function gas(x, y, z, s, col, a, group = 0, rot = TAU * rnd(), asp = pick(1, 2.4)) {
  const k = Math.sqrt(asp); PUFF.add(x, y, z, s * k, s / k, rot, col, a, 0, rnd() < 0.55 ? 0 : 1, group);
}
const fil = (x, y, z, len, w, rot, col, a, occl = 0, group = 0) => PUFF.add(x, y, z, len, w, rot, col, a, occl, 1, group);
const glow = (x, y, z, s, col, a, group = 0) => PUFF.add(x, y, z, s, s, 0, col, a, 0, 2, group);
function star(p, hex, size, k, group = 0) {   // small hot core, modest halo: no frame wash
  glow(p[0], p[1], p[2], size * 0.1, rgb(hex, 3 * k), 1, group);
  glow(p[0], p[1], p[2], size * 0.45, rgb(hex, 0.35 * k), 0.8, group);
  glow(p[0], p[1], p[2], size * 1.4, rgb(hex, 0.05 * k), 0.7, group);
}
function tube(n, r0, r1, ta, tb, fn) {   // volume around the flight path
  for (let i = 0; i < n; i++) {
    const t = ta + (tb - ta) * rnd(), p = pathAt(t), a = TAU * rnd(), r = r0 + (r1 - r0) * Math.sqrt(rnd());
    fn(p[0] + r * Math.cos(a), p[1] + r * Math.sin(a), p[2] + (rnd() - 0.5) * 6, t);
  }
}
// near parallax: tiny motes + a few thin dark wisps along the path
const motes = (n, r, col, a) => tube(n, 0.6, r, -1, DUR + 6, (x, y, z) => glow(x, y, z, pick(0.05, 0.16), scale(col, pick(0.6, 1.4)), a));
const wisps = (n, r0, r1, col, a, occl = 0.7) => tube(n, r0, r1, -1, DUR + 6, (x, y, z) => fil(x, y, z, pick(4, 12), pick(0.8, 2), TAU * rnd(), col, a, occl));
function blob(c, rad, n, fn) {
  for (let i = 0; i < n; i++) { const u = Math.cbrt(rnd()), d = unit(); fn(c[0] + d[0] * rad[0] * u, c[1] + d[1] * rad[1] * u, c[2] + d[2] * rad[2] * u, d, u); }
}
// soft gas only (billowy noise sprite, never the streak sprite)
function haze(x, y, z, s, col, a, group = 0, rot = TAU * rnd(), asp = pick(1, 1.5)) {
  const k = Math.sqrt(asp); PUFF.add(x, y, z, s * k, s / k, rot, col, a, 0, 0, group);
}
// a luminous echo bubble: many small soft noise puffs sampled uniformly over a thin sphere, random orientation
// (the projection makes it limb-brightened like a fresnel shell; no tangent streaks, no whirl)
function shell(c, r, th, n, col, a, group = 0) {
  for (let i = 0; i < n; i++) {
    const d = unit(), p = add3(c, d, r + gauss() * th);
    if (i % 6 === 0) glow(p[0], p[1], p[2], pick(0.25, 0.6), scale(col, 1.5), 0.4, group);
    else haze(p[0], p[1], p[2], pick(0.04, 0.08) * r, scale(col, pick(0.6, 1.0)), a, group);
  }
}

// ---------- volumetric light shafts: screen-aligned beam around a 3D axis, steady, additive, drawn before dust ----------
const SVS = `uniform vec3 uA, uB; uniform float uR0, uR1; varying vec2 vQ; varying vec3 vW; varying float vK;
void main(){ float v = position.y + 0.5; vec3 P = mix(uA, uB, v), ax = normalize(uB - uA), vw = normalize(cameraPosition - P);
  vec3 sd = cross(ax, vw); float k = length(sd); sd = k > 1e-4 ? sd / k : vec3(1.0, 0.0, 0.0);
  vW = P + sd * position.x * 2.0 * mix(uR0, uR1, v); vQ = vec2(position.x * 2.0, v); vK = smoothstep(0.05, 0.35, k);
  gl_Position = projectionMatrix * viewMatrix * vec4(vW, 1.0); }`;
const SFS = `uniform vec3 uCol; uniform float uGain, uSeed; varying vec2 vQ; varying vec3 vW; varying float vK;
void main(){ float u = vQ.x, v = vQ.y;
  float across = exp(-u * u * 3.2) * (1.0 - u * u);
  float streak = 0.7 + 0.18 * sin(u * 7.0 + uSeed) + 0.12 * sin(u * 19.0 + uSeed * 2.3);
  float along = smoothstep(0.0, 0.07, v) * (1.0 - smoothstep(0.55, 1.0, v)) * mix(1.0, 0.4, v);
  float near = smoothstep(4.0, 45.0, distance(cameraPosition, vW));
  gl_FragColor = vec4(uCol * across * streak * along * near * vK * uGain, 1.0); }`;
function shaft(a, b, r0, r1, col, group = 0) {
  const u = {uA: {value: new THREE.Vector3(...a)}, uB: {value: new THREE.Vector3(...b)}, uR0: {value: r0}, uR1: {value: r1},
    uCol: {value: new THREE.Vector3(...col)}, uGain: {value: 1}, uSeed: {value: TAU * rnd()}};
  const m = new THREE.ShaderMaterial({uniforms: u, vertexShader: SVS, fragmentShader: SFS, transparent: true, depthTest: false, depthWrite: false,
    side: THREE.DoubleSide, blending: THREE.AdditiveBlending});
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1, 1, 24), m);
  mesh.renderOrder = -5; mesh.frustumCulled = false; S.add(mesh); SH.push({u, group});
}
// faint emission wash on a camera-centred sphere (direction only, rigid); base is pure black: space stays space
function backdrop(glows) {
  const g = [...glows, [[0, 0, 0], [0, 0, -1], 1], [[0, 0, 0], [0, 0, -1], 1], [[0, 0, 0], [0, 0, -1], 1]].slice(0, 3);
  const u = {uC: {value: g.map((x) => new THREE.Vector3(...x[0]))}, uD: {value: g.map((x) => new THREE.Vector3(...norm(x[1])))}, uK: {value: g.map((x) => x[2])}};
  const m = new THREE.ShaderMaterial({uniforms: u, side: THREE.BackSide, transparent: true, depthTest: false, depthWrite: false, blending: THREE.AdditiveBlending,
    vertexShader: `varying vec3 vDir; void main(){ vDir = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
    fragmentShader: `uniform vec3 uC[3]; uniform vec3 uD[3]; uniform float uK[3]; varying vec3 vDir;
      void main(){ vec3 d = normalize(vDir), c = vec3(0.0); for (int i = 0; i < 3; i++) c += uC[i] * pow(max(dot(d, uD[i]), 0.0), uK[i]); gl_FragColor = vec4(c, 1.0); }`});
  BACK = new THREE.Mesh(new THREE.SphereGeometry(4000, 48, 24), m); BACK.renderOrder = -10; BACK.frustumCulled = false; S.add(BACK);
}

// ---------- the 13 scenes ----------
const B = {};
B.ink = () => {   // 1: a large dark globule ahead, silhouetted on faint jade/copper emission; twin glows peek at its rims, near wisps pass
  const Gc = [10, -6, -430], LA = [-150, 70, -560], LB = [150, -60, -580];
  blob([0, 0, -760], [700, 380, 120], 300, (x, y, z) => {   // emission backdrop: jade on the left, copper on the right
    const u = clamp(0.5 + x / 900, 0, 1);
    gas(x, y, z, pick(120, 260), scale(mixc(rgb(PAL.A), rgb(PAL.B), u), pick(0.07, 0.12)), 0.3);
  });
  blob(Gc, [170, 135, 90], 560, (x, y, z) => dust(x, y, z, pick(30, 70), rgb(0x020203), 0.6));   // the globule
  for (let i = 0; i < 260; i++) {   // lit rim just behind the silhouette: jade upper-left, copper lower-right
    const a = TAU * rnd(), dx = Math.cos(a), dy = Math.sin(a), u = clamp(0.5 + (dx - dy) / 2.8, 0, 1);
    const p = [Gc[0] + dx * 165 * pick(0.9, 1.05), Gc[1] + dy * 130 * pick(0.9, 1.05), Gc[2] - pick(30, 70)];
    gas(p[0], p[1], p[2], pick(20, 45), scale(mixc(rgb(PAL.A), rgb(PAL.B), u), pick(0.15, 0.3)), 0.35, 0, a + Math.PI / 2, 2.5);
  }
  for (const [c, h] of [[LA, PAL.A], [LB, PAL.B]]) {
    blob(c, [90, 70, 60], 80, (x, y, z) => gas(x, y, z, pick(30, 70), rgb(h, pick(0.15, 0.3)), 0.3));
    star(c, h, 40, 1.6);
  }
  tube(260, 4, 45, -3, DUR + 14, (x, y, z) => dust(x, y, z, pick(10, 26), lit(rgb(0x06070d), rgb(PAL.slate2, 0.8), 0.7, x, y, z, Gc), 0.22));
  wisps(240, 3, 26, mixc(rgb(PAL.slate2, 0.6), rgb(PAL.A2, 0.5), 0.5), 0.35, 0.5);
  motes(1800, 15, rgb(PAL.slate2, 0.6), 0.6);
  backdrop([[rgb(PAL.A2, 0.1), LA, 6], [rgb(PAL.B2, 0.1), LB, 6]]);
};
B.embers = () => {   // 2: exit the globule; a dark globule ahead silhouetted on a faint copper emission nebula, embers at its edge
  const tx = 2 * BAR, e = pathAt(tx), Gc = [10, 6, -580], A = [-48, 22, -520], Bq = [52, -14, -535];
  tube(420, 3, 46, -3, tx, (x, y, z) => dust(x, y, z, pick(10, 26), lit(rgb(0x07070c), rgb(PAL.slate2, 0.8), 0.8, x, y, z, [0, 40, -300]), 0.3));
  for (let i = 0; i < 170; i++) {   // the exit rim, lit cold by the far field
    const a = TAU * rnd(), r = pick(16, 46);
    dust(e[0] + Math.cos(a) * r, e[1] + Math.sin(a) * r, e[2] + (rnd() - 0.5) * 10, pick(10, 24), mixc(rgb(PAL.slate2, 0.4), rgb(0x8fa6c8, 0.7), 0.6 * rnd()), 0.3);
  }
  blob(Gc, [100, 82, 70], 420, (x, y, z) => dust(x, y, z, pick(22, 50), rgb(0x030304), 0.55));   // the globule
  for (let i = 0; i < 160; i++) {   // its rim, back-lit copper, sitting just behind the silhouette
    const d = unit(), p = add3(Gc, [d[0] * 96, d[1] * 80, -40 - 30 * rnd()]);
    gas(p[0], p[1], p[2], pick(18, 36), rgb(PAL.B2, pick(0.08, 0.16)), 0.35, 0, Math.atan2(d[1], d[0]) + Math.PI / 2, 2.5);
  }
  blob([60, 40, -1150], [650, 320, 150], 150, (x, y, z) => gas(x, y, z, pick(120, 280), mixc(rgb(PAL.ember, 0.06), rgb(PAL.B2, 0.06), rnd()), 0.3));
  blob([-380, 120, -1100], [200, 140, 100], 30, (x, y, z) => gas(x, y, z, pick(100, 200), rgb(PAL.A2, 0.04), 0.3));
  for (let i = 0; i < 120; i++) {   // vertical filament curtains with parallax
    const x = pick(-110, 110), y = pick(-50, 50), z = pick(-110, -430);
    fil(x, y, z, pick(30, 70), pick(3, 7), Math.PI / 2 + gauss() * 0.12, lit(rgb(0x0e0806), rgb(PAL.ember, 0.4), 0.7, x, y, z, Gc), 0.3, 0.9);
  }
  for (const [p, h] of [[A, PAL.ember], [Bq, 0xd2703c]]) { blob(p, [30, 26, 26], 30, (x, y, z) => gas(x, y, z, pick(14, 30), rgb(h, 0.12), 0.35)); star(p, h, 34, 0.6); }
  motes(2200, 16, rgb(0x6a3020, 0.4), 0.6);
  backdrop([[rgb(0x3a1208, 0.06), [0.06, 0.04, -1], 6]]);
};
B.firstecho = () => {   // 3: skim the cloud wall (right); star A (left) sends nested jade light echoes that light up the dust in turn
  const A = [-60, 15, -330];
  for (let i = 0; i < 900; i++) {
    const x = 10 + 150 * Math.pow(rnd(), 1.6), y = pick(-120, 120), z = pick(25, -360);
    dust(x, y, z, pick(16, 46), lit(rgb(0x0a0e16), rgb(PAL.A2, 0.9), 1, x, y, z, A), 0.32);
  }
  for (let i = 0; i < 240; i++) gas(pick(4, 20), pick(-120, 120), pick(25, -360), pick(14, 34), rgb(PAL.A, pick(0.08, 0.16)), 0.35, 0, Math.PI / 2 + gauss() * 0.3, 2.5);   // lit wall rim
  [60, 110, 170].forEach((r, k) => shell(A, r, 2.5, Math.round(r * r * 0.12), rgb(PAL.A, 0.18), 0.35, k + 1));
  blob(add3(A, [0, 0, -500]), [500, 300, 100], 140, (x, y, z) => gas(x, y, z, pick(100, 220), mixc(rgb(PAL.A2, 0.07), rgb(PAL.slate2, 0.1), rnd()), 0.3));
  star(A, PAL.A, 60, 1.8); star([140, -50, -900], PAL.B, 18, 0.5);
  motes(2200, 14, rgb(PAL.A2, 0.4), 0.6);
  backdrop([[rgb(PAL.A2, 0.07), A, 5]]);
  ramp = (t) => { G[1] = 0.3 + 0.7 * ss(0, 2 * BAR, t); G[2] = 0.3 + 0.7 * ss(0.5 * BAR, 2.5 * BAR, t); G[3] = 0.3 + 0.7 * ss(BAR, 3 * BAR, t); };
};
B.twinjets = () => {   // 4: fly the lane between two mirrored Herbig-Haro jets (fine beams, knots with bow shocks)
  const zs = -640;
  for (const [sg, h] of [[-1, PAL.A], [1, PAL.B]]) {
    const y0 = sg * -3, X = (z) => sg * (12 + (-z) * 0.012), Y = (z) => y0 * (-z / 640) + Math.sin(z * 0.03 + sg) * 1.5, src = [X(zs), Y(zs), zs];
    for (let z = zs + 4; z < 30; z += 0.7) {
      glow(X(z) + gauss() * 0.5, Y(z) + gauss() * 0.5, z, pick(0.25, 0.6), rgb(h, pick(0.6, 1.1)), 0.6);
      if (rnd() < 0.08) { const p = [X(z), Y(z), z], q = [X(z - 6), Y(z - 6), z - 6]; fil(p[0], p[1], p[2], pick(10, 20), pick(1.5, 3), sang(q, p), rgb(h, 0.08), 0.35); }
    }
    for (let z = zs + 30; z < 20; z += pick(38, 60)) {   // knots + bow shocks (arcs opening toward the source)
      glow(X(z), Y(z), z, 2.4, rgb(h, 2.2), 0.9);
      for (let k = 0; k < 40; k++) { const a = pick(-1.2, 1.2), r = 4; glow(X(z) + Math.sin(a) * r, Y(z) + Math.cos(a) * r * gauss(), z - (1 - Math.cos(a)) * 5, 0.5, rgb(h, 0.8), 0.6); }
      gas(X(z), Y(z), z - 3, 9, rgb(h, 0.12), 0.35);
    }
    shaft(src, [X(30), Y(30), 30], 0.4, 1.5, rgb(h, 0.35));
    star(src, h, 40, 1.2);
  }
  for (let i = 0; i < 160; i++) {
    const sg = rnd() < 0.5 ? -1 : 1, x = sg * pick(60, 260), y = pick(-150, 150), z = pick(-250, -800);
    dust(x, y, z, pick(40, 90), mixc(rgb(0x0b0d18), rgb(sg < 0 ? PAL.A2 : PAL.B2, 0.15), rnd()), 0.28, 0.8);
  }
  wisps(200, 6, 14, rgb(PAL.slate2, 0.3), 0.25);
  motes(2400, 11, rgb(PAL.slate2, 0.5), 0.6);
};
B.mirror = () => {   // 5: butterfly reflection nebula: two big soft lobes (jade above, copper below) pinched by a dark waist lane we dive into
  const yw = pathAt(3 * BAR)[1], Cn = [0, yw, -520];
  for (let i = 0; i < 600; i++) {   // the waist dust lane, edges lit pearl
    const x = pick(-320, 320), y = yw + gauss() * 9, z = pick(-60, -540);
    dust(x, y, z, pick(14, 36), lit(rgb(0x060509), rgb(PAL.pearl, 0.35), 0.5, x, y, z, Cn), 0.4, 1, gauss() * 0.12, 3);
  }
  for (const sg of [1, -1]) {
    const c = [0, yw + sg * 150, -540], h = sg > 0 ? PAL.A : PAL.B;
    blob(c, [240, 150, 140], 520, (x, y, z, d, u) => {   // soft luminous body, brighter at the core
      if (sg * d[1] < -0.6) return;
      gas(x, y, z, pick(40, 110), rgb(h, (0.16 - 0.08 * u) * pick(0.7, 1.1)), 0.33, 0, TAU * rnd(), pick(1, 1.7));
    });
    for (let i = 0; i < 160; i++) {   // filaments wrapping the lobe surface (tangent, not radial)
      const d = unit(); if (sg * d[1] < -0.4) continue;
      const p = [c[0] + d[0] * 230, c[1] + d[1] * 140, c[2] + d[2] * 130];
      fil(p[0], p[1], p[2], pick(40, 90), pick(3, 7), sang(c, p) + Math.PI / 2 + gauss() * 0.3, rgb(h, 0.16), 0.35);
    }
    blob(c, [210, 130, 120], 500, (x, y, z, d) => { if (sg * d[1] >= -0.6) glow(x, y, z, pick(0.4, 1), rgb(h, 0.5), 0.4); });
  }
  star(Cn, PAL.pearl, 50, 1.5);
  wisps(160, 8, 20, rgb(PAL.slate2, 0.35), 0.25);
  motes(2000, 13, rgb(PAL.slate2, 0.5), 0.6);
  backdrop([[rgb(PAL.A2, 0.05), [0, 0.35, -1], 4], [rgb(PAL.B2, 0.05), [0, -0.35, -1], 4]]);
};
B.proplyds = () => {   // 6: inside the copper-amber ionized veil (darker lanes, more contrast); ~36 large teardrop proplyds at many depths
  const L = [260, 200, -700], cE = pathAt(DUR);
  blob([0, 30, -660], [700, 420, 110], 380, (x, y, z) => {   // the veil, brighter toward L
    const k = 0.45 + 0.75 * clamp(1 - Math.hypot(x - L[0], y - L[1]) / 900, 0, 1);
    haze(x, y, z, pick(110, 230), scale(mixc(rgb(PAL.B), rgb(PAL.amber), rnd()), pick(0.045, 0.075) * k), 0.33);
  });
  for (let l = 0; l < 5; l++) {   // dark dust lanes across the veil
    const y0 = pick(-260, 260), sl = pick(-0.35, 0.35), ph = TAU * rnd(), zl = pick(-540, -600);
    for (let i = 0; i < 70; i++) {
      const x = pick(-750, 750), y = y0 + sl * x + 45 * Math.sin(x / 210 + ph);
      dust(x, y + gauss() * 18, zl + gauss() * 15, pick(50, 120), rgb(0x040203), 0.45, 1, 0, Math.atan(sl) + gauss() * 0.15, 3);
    }
  }
  tube(120, 12, 70, -3, DUR + 20, (x, y, z) => haze(x, y, z, pick(20, 50), scale(mixc(rgb(PAL.B), rgb(0xd07a7a), rnd()), 0.03), 0.3));
  for (let i = 0; i < 36; i++) {
    const d = 60 + 360 * Math.pow(i / 35, 1.3), hd = [cE[0] + pick(-0.8, 0.8) * 0.83 * d, cE[1] + pick(-0.75, 0.75) * 0.47 * d, cE[2] - d];
    const td = norm([hd[0] - L[0], hd[1] - L[1], hd[2] - L[2]]), len = pick(0.07, 0.12) * d, wd = len * pick(0.26, 0.34);
    const tc = add3(hd, td, len * 0.55), rot = sang(hd, add3(hd, td, 10)), rim = add3(hd, td, -0.15 * wd);
    PUFF.add(tc[0], tc[1], tc[2], len, wd, rot, rgb(0x100705), 0.6, 0.9, 0);                    // dark comet tail
    PUFF.add(tc[0], tc[1], tc[2], len * 1.15, wd * 1.4, rot, rgb(PAL.B, 0.1), 0.35, 0, 0);       // its soft lit sheath
    PUFF.add(rim[0], rim[1], rim[2], wd * 1.3, wd * 1.1, rot, rgb(PAL.amber2, 0.55), 0.5, 0, 0);  // bright head facing the light
    glow(hd[0], hd[1], hd[2], wd * 1.6, rgb(PAL.amber2, 0.9), 0.8);
  }
  star(L, PAL.amber2, 70, 1.6); star(add3(L, [-60, -30, 20]), PAL.pearl, 50, 1.2);
  motes(2000, 14, rgb(PAL.B, 0.35), 0.6);
  backdrop([[rgb(PAL.B2, 0.05), L, 3]]);
};
B.front = () => {   // 7: ionization front; three wide dark pillars clearly silhouetted on the amber glow, bright thin rims, shafts between
  const L = [40, 520, -1100], xs = [-250, -20, 220], base = -360;
  xs.forEach((x0) => {
    const z0 = pick(-430, -520), h = pick(420, 540), w = pick(100, 135), ph = TAU * rnd();
    let x = x0;
    for (let k = 0; k < 190; k++) {
      const u = k / 190, wd = w * (1 - 0.45 * u); x = x0 + Math.sin(u * 2.2 + ph) * w * 0.3;
      const py = base + u * h, pz = z0 + (rnd() - 0.5) * wd * 0.4;
      dust(x + (rnd() - 0.5) * wd * 0.35, py, pz, wd * pick(0.95, 1.3), rgb(0x030203), 0.8, 1, 0, Math.PI / 2 + gauss() * 0.3, pick(1.1, 1.6));
      if (k % 2 === 0) for (const sd of [-1, 1]) haze(x + sd * wd * 0.56, py, pz - wd * 0.3, pick(7, 13), rgb(u > 0.85 ? PAL.amber2 : PAL.amber, 0.6 + 0.5 * u), 0.5, 0, Math.PI / 2 + gauss() * 0.15, 3.5);
    }
    for (let k = 0; k < 16; k++) gas(x + gauss() * w * 0.25, base + h + pick(-10, 25), z0 - 20, pick(20, 45), rgb(PAL.amber2, 0.4), 0.4);   // lit crown
  });
  for (let i = 0; i < xs.length - 1; i++) {   // shafts in the gaps (as in scene 10)
    const xm = (xs[i] + xs[i + 1]) / 2;
    shaft([xm * 0.8, 320, -800], [xm * 0.9 + gauss() * 15, -450, 0], 14, 55, rgb(PAL.amber2, 0.28));
  }
  blob([0, 60, -1000], [950, 520, 120], 300, (x, y, z) => haze(x, y, z, pick(200, 400), mixc(rgb(PAL.amber, 0.09), rgb(PAL.B2, 0.11), rnd()), 0.3));   // glowing wall behind
  tube(160, 20, 60, -2, DUR + 10, (x, y, z) => { const p = pathAt(DUR / 2); dust(x, Math.min(y, p[1] - 22), z, pick(10, 24), rgb(0x060404), 0.3); });
  star(L, PAL.amber2, 80, 1.6);
  motes(2400, 14, rgb(PAL.amber, 0.4), 0.6);
  backdrop([[rgb(PAL.amber, 0.06), [0, 0.3, -1], 4]]);
};
B.shells = () => {   // 8: inside nested echo shells, jade around A and copper around B (B lights one bar later: canon), intersecting around the camera
  const A = [25, -12, -200], Bq = [-70, 30, -330];
  [70, 130, 200, 280].forEach((r, k) => shell(A, r, 3, Math.round(r * r * 0.06), rgb(PAL.A, 0.2), 0.35, 1 + k));
  [110, 190, 300].forEach((r, k) => shell(Bq, r, 3, Math.round(r * r * 0.06), rgb(PAL.B, 0.22), 0.35, 5 + k));
  tube(140, 4, 30, -2, DUR + 6, (x, y, z) => dust(x, y, z, pick(8, 20), rgb(0x060c18), 0.2));
  star(A, PAL.A, 50, 1.6); star(Bq, PAL.B, 46, 1.4);
  motes(2000, 14, rgb(0x7fc0b0, 0.4), 0.6);
  backdrop([[rgb(0x0a1a35, 0.08), [0, 0, -1], 1.5]]);
  ramp = (t) => { const a = 0.6 + 0.4 * ss(0, 2 * BAR, t), b = 0.6 + 0.4 * ss(BAR, 3 * BAR, t); G[1] = G[2] = G[3] = G[4] = a; G[5] = G[6] = G[7] = b; };
};
B.braid = () => {   // 9: fly inside the braid: jade and copper streams spiral around our path, wrap the frame and converge on the binary ahead
  const T1 = DUR + 75, rad = (t) => 24 - 17 * clamp(t / T1, 0, 1), th = (t, sg) => TAU * t * cfg.v / 140 + sg * Math.PI;
  const at = (t, sg, dr = 0, da = 0) => { const p = pathAt(t), r = rad(t) + dr, a = th(t, sg) + da; return [p[0] + r * Math.cos(a), p[1] + r * Math.sin(a), p[2]]; };
  for (const sg of [0, 1]) {
    const h = sg ? PAL.B : PAL.A;
    for (let i = 0; i < 2600; i++) { const p = at(pick(-2, T1), sg, gauss() * 2.5, gauss() * 0.05); glow(p[0], p[1], p[2], pick(0.2, 0.6), rgb(h, pick(0.5, 1)), 0.5); }
    for (let i = 0; i < 700; i++) {   // glowing gas ribbon along the stream
      const t = pick(-2, T1), p = at(t, sg, gauss() * 3), q = at(t + 0.4, sg);
      gas(p[0], p[1], p[2], pick(4, 10) * (0.5 + rad(t) / 24), rgb(h, pick(0.12, 0.22)), 0.35, 0, sang(p, q), 3);
    }
    for (let i = 0; i < 200; i++) { const t = pick(-2, T1), p = at(t, sg, gauss() * 6), q = at(t + 0.4, sg); fil(p[0], p[1], p[2], pick(12, 30), pick(2, 4), sang(p, q), rgb(h, 0.12), 0.35); }
  }
  for (let i = 0; i < 300; i++) {   // faint shared sheath of gas around the braid
    const p = pathAt(pick(-2, T1)), a = TAU * rnd(), r = pick(35, 90);
    gas(p[0] + r * Math.cos(a), p[1] + r * Math.sin(a), p[2], pick(30, 70), mixc(rgb(PAL.A2, 0.06), rgb(PAL.B2, 0.06), rnd()), 0.3);
  }
  const E = pathAt(T1); star(add3(E, [-8, 0, 0]), PAL.A, 50, 1.6); star(add3(E, [8, 0, 0]), PAL.B, 50, 1.6);
  motes(2000, 12, rgb(0x7fb0a8, 0.4), 0.6);
  backdrop([[scale(mixc(rgb(PAL.A2), rgb(PAL.B2), 0.5), 0.06), [0, 0, -1], 5]]);
};
B.cocoon = () => {   // 10: inside the thinning birth cocoon; the shell wall ahead is back-lit, shafts through its holes
  const Cn = [0, 6, -560], holes = [[0.25, 0.2, 1], [-0.3, 0.1, 1], [0.05, -0.28, 1], [-0.15, 0.32, 1], [0.35, -0.15, 1]].map(norm);
  tube(620, 3, 48, -3, DUR + 4, (x, y, z) => {
    if (rnd() > 1 - 0.55 * clamp(-z / 150, 0, 1)) return;   // thinner ahead
    dust(x, y, z, pick(10, 26), lit(rgb(0x0c0805), rgb(PAL.amber, 0.25), 0.9, x, y, z, Cn), 0.26);
  });
  for (let i = 0; i < 700; i++) {
    const d = unit(), p = add3(Cn, d, 180 + gauss() * 12), s = pick(18, 36);
    if (holes.some((h) => h[0] * d[0] + h[1] * d[1] + h[2] * d[2] > 0.985)) continue;
    if (rnd() < 0.4) gas(p[0] - d[0] * s * 0.4, p[1] - d[1] * s * 0.4, p[2] - d[2] * s * 0.4, s * 0.7, rgb(PAL.amber, 0.12), 0.4, 1);
    dust(p[0], p[1], p[2], s, rgb(0x0c0704), 0.5);
  }
  glow(Cn[0], Cn[1], Cn[2], 160, rgb(PAL.amber, 0.35), 0.8, 1); star(Cn, PAL.amber2, 50, 1.2, 1);
  for (const h of holes) shaft(add3(Cn, h, 150), add3(Cn, h, 520), 10, 40, rgb(PAL.amber2, 0.25), 1);
  motes(2200, 14, rgb(0x8a5a30, 0.35), 0.6);
  ramp = (t) => { G[1] = 0.35 + 0.65 * ss(0, 4 * BAR, t); };
};
B.breakout = () => {   // 11: just outside the torn cocoon; broad steady shafts fan from the twin stars (hero)
  const A = [-18, 12, -950], Bq = [18, 4, -960], M = [0, 8, -955];
  for (const sg of [-1, 1]) {
    for (let i = 0; i < 240; i++) {
      const x = sg * (14 + 56 * Math.pow(rnd(), 1.4)), y = pick(-70, 70), z = pick(20, -140), sx = pick(8, 14), sy = pick(30, 60);
      PUFF.add(x, y, z, sx, sy, gauss() * 0.3, rgb(0x080503), 0.5, 1, 3);
      if (rnd() < 0.5) gas(x - sg * sx * 0.5, y, z - 4, sx * 0.6, rgb(PAL.amber, 0.18), 0.35, 0, Math.PI / 2 + gauss() * 0.3, 3);
    }
  }
  for (let i = 0; i < 120; i++) { const a = TAU * rnd(), r = pick(40, 130); dust(r * Math.cos(a), r * Math.sin(a), pick(-150, -520), pick(20, 40), rgb(0x080503), 0.4); }
  for (let i = 0; i < 9; i++) shaft(add3(M, [gauss() * 8, gauss() * 8, 0]), [-260 + 520 * i / 8 + gauss() * 20, pick(-150, 150), 60], 6, pick(70, 110), rgb(PAL.amber, pick(0.18, 0.28)));
  blob(M, [150, 110, 90], 120, (x, y, z) => gas(x, y, z, pick(40, 90), rgb(PAL.amber, 0.04), 0.3));
  star(A, PAL.pearl, 70, 2.0); star(Bq, PAL.amber2, 66, 1.8);
  motes(2400, 14, rgb(PAL.amber2, 0.4), 0.6);
};
B.disk = () => {   // 12: above A's protoplanetary disk (~half the frame): smooth luminous gas + fine grains, bright rim lit by B, dark gap, pearl centre
  const Cn = [0, -25, -600], tl = 28 * D2R, n = [0, Math.cos(tl), Math.sin(tl)], w = [0, -Math.sin(tl), Math.cos(tl)], Bq = [380, 60, -860];
  const at = (r, th, hh) => add3(add3(add3(Cn, [1, 0, 0], r * Math.cos(th)), w, r * Math.sin(th)), n, hh);
  const q = [Bq[0] - Cn[0], Bq[1] - Cn[1], Bq[2] - Cn[2]], bd = norm([q[0], q[1] * w[1] + q[2] * w[2], 0]);
  const colAt = (r, th, rim) => { const f = clamp(0.5 + 0.5 * (Math.cos(th) * bd[0] + Math.sin(th) * bd[1]), 0, 1);
    return scale(mixc(rgb(PAL.pearl), rgb(PAL.B), 0.3 + 0.7 * f), rim ? 0.32 + 0.25 * f : 0.3 * Math.pow(80 / r, 0.6)); };
  const rad = (rim) => rim ? pick(270, 300) : 30 + 240 * Math.pow(rnd(), 0.8), gap = (r) => r > 112 && r < 155;
  for (let i = 0; i < 6500; i++) {   // soft gas: small, round-ish, random rotation, low alpha, heavy overlap
    const rim = i < 1300, r = rad(rim); if (!rim && gap(r)) continue;
    const th = TAU * rnd(), p = at(r, th, gauss() * r * 0.015);
    PUFF.add(p[0], p[1], p[2], pick(10, 20), pick(8, 14), TAU * rnd(), scale(colAt(r, th, rim), 0.7), 0.25, 0, 0);
  }
  for (let i = 0; i < 12000; i++) {   // fine grains
    const rim = i < 2400, r = rad(rim); if (!rim && gap(r)) continue;
    const th = TAU * rnd(), p = at(r, th, gauss() * r * 0.012);
    glow(p[0], p[1], p[2], pick(0.25, 0.6), scale(colAt(r, th, rim), 1.6), 0.5);
  }
  for (let i = 0; i < 220; i++) {   // broad smooth haze over each band (keeps the gap dark)
    const r = rnd() < 0.4 ? pick(40, 100) : pick(175, 290), th = TAU * rnd(), p = at(r, th, 0);
    haze(p[0], p[1], p[2], pick(40, 70), scale(colAt(r, th, false), 0.12), 0.25);
  }
  blob(Cn, [60, 22, 60], 80, (x, y, z) => haze(x, y, z, pick(20, 40), rgb(PAL.pearl, 0.25), 0.35));   // pearl centre
  star(Cn, PAL.pearl, 80, 2.2); star(Bq, PAL.B, 40, 1.1);
  motes(1800, 13, rgb(PAL.pearl, 0.35), 0.6);
};
B.daybreak = () => {   // 13: G major; the twin stars at full light (hero) inside thin, soft interlocking rings of fine pearl/gold grains
  const A = [-90, 10, -500], Bq = [-30, 0, -510], M = [-60, 5, -505];
  const ring = (c, rr, tx, ty, col) => {
    const cx = Math.cos(tx), sx = Math.sin(tx), cy = Math.cos(ty), sy = Math.sin(ty);
    const pt = (th, r, yy) => { const x0 = r * Math.cos(th), z0 = r * Math.sin(th), y1 = yy * cx - z0 * sx, z1 = yy * sx + z0 * cx; return [c[0] + x0 * cy + z1 * sy, c[1] + y1, c[2] - x0 * sy + z1 * cy]; };
    for (let i = 0; i < 4500; i++) { const p = pt(TAU * rnd(), rr + gauss() * 2.5, gauss() * 1.2); glow(p[0], p[1], p[2], pick(0.3, 0.8), scale(col, pick(0.35, 0.7)), 0.5); }
    for (let i = 0; i < 900; i++) { const th = TAU * rnd(), p = pt(th, rr + gauss() * 3, gauss()); haze(p[0], p[1], p[2], pick(6, 12), scale(col, 0.06), 0.3, 0, sang(p, pt(th + 0.02, rr, 0)), 2); }
    for (let i = 0; i < 160; i++) { const th = TAU * rnd(), p = pt(th, rr + gauss() * 6, 0); haze(p[0], p[1], p[2], pick(30, 50), scale(col, 0.02), 0.25); }   // faint radiance
  };
  ring(A, 170, 72 * D2R, 28 * D2R, mixc(rgb(PAL.pearl), rgb(PAL.A), 0.3));
  ring(Bq, 170, 62 * D2R, -32 * D2R, mixc(rgb(PAL.pearl), rgb(PAL.amber2), 0.5));
  blob(M, [220, 140, 100], 120, (x, y, z) => haze(x, y, z, pick(70, 140), scale(mixc(rgb(PAL.amber2), rgb(PAL.pearl), rnd()), 0.025), 0.3));
  star(A, PAL.pearl, 80, 2.2); star(Bq, PAL.amber2, 80, 2.0);
  motes(1600, 12, rgb(PAL.pearl, 0.3), 0.6);
  backdrop([[rgb(PAL.amber2, 0.04), M, 6]]);
};

// ---------- per frame ----------
function step(t) {
  const bars = t / BAR, p = pathAt(t), roll = ang(cfg.roll, cfg.bank0, bars) * D2R;
  C.position.set(p[0], p[1], p[2]);
  C.rotation.set(ang(cfg.pitch, cfg.pitch0, bars) * D2R, 0, roll, "YXZ");   // yaw is always 0
  C.updateMatrixWorld(true);
  if (BACK) BACK.position.copy(C.position);
  G.fill(1); ramp(t);
  PUFF.u.uG.value = G.slice(); PUFF.u.uRoll.value = roll; PUFF.sort(C);
  for (const s of SH) s.u.uGain.value = G[s.group];
  FX.fade = mode === "daybreak" ? 1 - ss(DUR - 0.75 * BAR, DUR, t) : 1;
}

export async function load(ctx) {
  mode = ctx.data.mode; t0 = ctx.data.t0 ?? 0; cfg = SCN[mode];
  if (!cfg) throw new Error(`morningG: unknown mode ${mode}`);
  const W = ctx.width, H = ctx.height, idx = ORDER.indexOf(mode);
  document.body.style.background = "#000";
  R = new THREE.WebGLRenderer({canvas: ctx.canvas, antialias: false, powerPreference: "high-performance"});
  R.setPixelRatio(1); R.setSize(W, H, false);
  S = new THREE.Scene(); C = new THREE.PerspectiveCamera(FOV, W / H, 0.5, 6000);
  setStage({renderer: R, scene: S, camera: C, width: W, height: H});
  rnd = rng(7919 * (idx + 1) + 11);
  buildPath(); CAM0 = pathAt(DUR / 2); PUFF = new Puffs();
  const k = cfg.sky, pole = norm(k.p), cd = k.c[0] * pole[0] + k.c[1] * pole[1] + k.c[2] * pole[2], centre = norm(add3(k.c, pole, -cd));
  SKY = spaceSky(R, {seed: 31 + idx, look: "natural", center: centre, pole, brightness: k.b, glare: 1.0, milkyWay: k.mw, density: k.d, nebulae: k.n, galaxies: k.g});
  S.add(SKY.object); SKY.object.traverse((o) => { o.renderOrder = -20; });
  B[mode]();
  PUFF.build(S, atlas(97 + idx));
  FX.exposure = cfg.exp;
  fin = new Finish(R, S, C, ctx, {update: (tt) => step(tt), toneMapping: "aces", antialias: "fxaa", grain: 0.02, fringe: 0,
    exposure: () => FX.exposure, fade: () => FX.fade,
    bloom: () => ({strength: cfg.bloom, radius: 0.6, threshold: 0.8, scale: 0.5}),
    flash: () => ({amount: 0, color: [1, 0.93, 0.95]}),
    grade: {saturation: cfg.sat, contrast: 1.1, temperature: cfg.temp},
    vignette: {amount: 0.35, inner: 0.35, outer: 1.25}, dof: false});
  if (mode === "ink" || mode === "embers") {   // one title card across scenes 1-2, driven by song time
    card = await titleCard(ctx, {title: "TWIN DAWN", subtitle: "a choral flight toward first light", side: "left", settle: 0,
      size: 5.4, tracking: 0.18, subSize: 2.0, subTracking: 0.26, start: 0.5 * BAR, fadeIn: 1 * BAR, hold: 4 * BAR, fadeOut: 1.5 * BAR,
      shade: 0.7, color: "#f6f1ea", subColor: "#d8e4e0", accent: "#9fe3c4", glow: "rgba(159,227,196,.40)"});
    const sub = document.querySelector('[data-vidgen-id="title-card"] .vg-card-sub');
    if (sub) { const d = sub.cloneNode(false); d.textContent = "G MINOR · 69 BPM"; d.style.color = "#e8b48a"; d.style.marginTop = ".9em"; sub.after(d); }
    card.tGlobal = true;
  } else if (mode === "daybreak") {
    card = await endCard(ctx, {title: "TWIN DAWN", subtitle: "Made with schu-video-generator", link: "https://github.com/joaopauloschuler/schu-video-generator",
      side: "right", size: 4.4, tracking: 0.2, lineSize: 2.1, start: 2.5 * BAR, settle: 0, shade: 1,
      color: "#fff4e2", accent: "#ffd59a", glow: "rgba(232,180,138,.40)", lineColor: "#f6f1ea"});
    document.querySelectorAll(".vg-card-sub,.vg-card-link,.vg-card-line,.vg-card-title").forEach((e) => { e.style.textShadow = "0 0 18px rgba(0,0,0,.55)"; });
  }
}

export function frame(t, ctx) {
  fin.render(t);
  if (card) card.update(card.tGlobal ? t0 + t : t);
}
