// The Long Dawn: Morning Drive video for music draft F (G minor, 69.23 BPM, 52 bars).
// three.js script of the web scenes, one page per scene (ctx.data = {mode, t0}).
// Rules kept: rigid sky (far stars follow camera position), fixed FOV, zero yaw input (bank-coordinated
// turn only), quintic roll/pitch inputs, every object exists from frame 1, all geometry seeded and
// static (no per-frame randomness), no grain/noise/flash. Own linear HDR pass + ACES + static dither.
// r2 (REVIEW_r1): faster cruise + bigger banks, closer heroes, near 3D stars, wispy/elongated dust
// (no cotton balls), no lattice, lifted dark scenes, per-scene hero redesigns (03,04,06,07,08,09,10,11).
import * as THREE from "three";
import {setStage} from "vidgen/three-kit";
import {titleCard, endCard} from "vidgen/title-cards";
import {SYNC} from "./morningF_sync.js";   // per-frame music features (fps 30): lvl, low, bump, beat

const BAR = 240 / 69.2307692, D2R = Math.PI / 180, FOV = 50, HZ = 120;
const V0 = 9.5, BREATH = 0.08, KT = 0.1;   // cruise u/s; +-8% speed breath (4-bar period); turn deg/s per deg of bank
const TITLE = "The Long Dawn";

// Flight table, local bars: roll/pitch = [[startBar, durBars, deltaDeg]] quintic steps.
// Peak roll accel = 5.77*delta/dur^2 <= 1 deg/s^2; |bank| <= 18; |pitch| <= 7. ex = exposure.
const FL = {
  veil:       {bars: 6, bank0: 0,  pitch0: 0,   roll: [[0.5, 4, -10]], pitch: [[0, 5, 4]], ex: 1.5},
  hum:        {bars: 6, bank0: -2, pitch0: 0,   roll: [[0, 3, -14], [3, 3, 18]], pitch: [[0.5, 4, -4]], ex: 1.5},
  reflection: {bars: 4, bank0: 3,  pitch0: 0,   roll: [[0, 3, -15]], pitch: [[0, 3, 6]], ex: 1.05},
  jet:        {bars: 4, bank0: -3, pitch0: 0.5, roll: [[0, 3, 18]], pitch: [[0.5, 3, -3]], ex: 1.1},
  proplyds:   {bars: 4, bank0: 5,  pitch0: 1,   roll: [[0, 3, -17]], pitch: [[0, 3, -5]], ex: 1.0},
  front:      {bars: 4, bank0: 4,  pitch0: -1,  roll: [[0, 3, -18]], pitch: [[1, 3, 2]], ex: 1.0},
  abyss:      {bars: 4, bank0: -4, pitch0: 0,   roll: [[0, 4, 16]], pitch: [[0, 2, -3], [2, 2, 3]], ex: 1.45},
  outflow:    {bars: 4, bank0: 3,  pitch0: -1,  roll: [[0.5, 3, -12]], pitch: [[0, 3, 7]], ex: 1.0},
  cocoon:     {bars: 4, bank0: -1, pitch0: 0,   roll: [[0, 3, -17]], pitch: [[1, 3, 2]], ex: 1.05},
  breakout:   {bars: 4, bank0: -4, pitch0: 0,   roll: [[0, 3, 18]], pitch: [[0.5, 3, 5]], ex: 1.0},
  disk:       {bars: 4, bank0: 4,  pitch0: 1,   roll: [[0, 3, -10]], pitch: [[0, 3, -7]], ex: 1.0},
  firstlight: {bars: 4, bank0: -2, pitch0: 1,   roll: [[0, 3, 5]], pitch: [[0, 3, -2]], ex: 1.1, slow: true},
};

// ---------- small utils ----------
const q5 = (x) => x <= 0 ? 0 : x >= 1 ? 1 : x * x * x * (x * (x * 6 - 15) + 10);
const sstep = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const clamp01 = (x) => Math.min(1, Math.max(0, x));
function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
const gs = (r) => Math.sqrt(-2 * Math.log(1 - r() * 0.999999)) * Math.cos(2 * Math.PI * r());
const hsh = (x, y) => { const s = Math.sin(x * 127.1 + y * 311.7) * 43758.5453; return s - Math.floor(s); };
function vn(x, y) { const ix = Math.floor(x), iy = Math.floor(y), fx = x - ix, fy = y - iy, ux = fx * fx * (3 - 2 * fx), uy = fy * fy * (3 - 2 * fy);
  const a = hsh(ix, iy), b = hsh(ix + 1, iy), c = hsh(ix, iy + 1), d = hsh(ix + 1, iy + 1); return a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy; }
function fbm(x, y) { let s = 0, a = 0.5; for (let k = 0; k < 4; k++) { s += a * vn(x, y); x *= 2.03; y *= 2.03; a *= 0.5; } return s / 0.9375; }
function hue(hex) { const c = new THREE.Color(hex), m = Math.max(c.r, c.g, c.b) || 1; return [c.r / m, c.g / m, c.b / m]; }
const mix = (a, b, f) => [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f];
const sc = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
const V3 = (x, y, z) => new THREE.Vector3(x, y, z);
function rdir(r) { const u = 2 * r() - 1, th = 2 * Math.PI * r(), s = Math.sqrt(1 - u * u); return V3(s * Math.cos(th), u, s * Math.sin(th)); }

// Palette F: abyssal indigo/ultramarine -> slate/teal -> dusk violet/rose -> rose-amber -> warm gold/white-gold
const IND = hue(0x3a46c8), ULT = hue(0x2f55ff), SLATE = hue(0x7088b8), TEAL = hue(0x5ec8d4), VIO = hue(0x8a5ad8),
  LAV = hue(0xa898ff), ROSE = hue(0xe87a9c), EMBER = hue(0xff8a5a), RAMB = hue(0xff9a58), GOLD = hue(0xffc96a),
  WGOLD = hue(0xfff1d0), BWHITE = hue(0xd4e2ff), WHITE = [1, 1, 1];

// ---------- flight path (precomputed, deterministic) ----------
let PATH, PN;
const ang = (base, list, tb) => list.reduce((a, [s, d, deg]) => a + deg * q5((tb - s) / d), base);
function buildPath(fl, t0, T) {
  PN = Math.ceil((T + 12) * HZ) + 2; PATH = new Float32Array(PN * 6);
  let x = 0, y = 0, z = 0, h = 0; const dt = 1 / HZ;
  for (let i = 0; i < PN; i++) {
    const t = i * dt, tb = t / BAR, b = ang(fl.bank0, fl.roll, tb), p = ang(fl.pitch0, fl.pitch, tb);
    PATH.set([x, y, z, h, p, b], i * 6);
    const v = V0 * (1 + BREATH * Math.sin(2 * Math.PI * (t0 + t) / (4 * BAR))) * (fl.slow ? 1 - 0.55 * q5(t / (3 * BAR)) : 1);
    const hr = h * D2R, pr = p * D2R;
    x += -Math.sin(hr) * Math.cos(pr) * v * dt; y += Math.sin(pr) * v * dt; z += -Math.cos(hr) * Math.cos(pr) * v * dt;
    h += -KT * b * dt;   // coordinated turn from bank (right bank turns right); no yaw input
  }
}
function sample(t) {
  const f = Math.min(Math.max(t * HZ, 0), PN - 1.001), i = Math.floor(f), w = f - i, o = [];
  for (let k = 0; k < 6; k++) o.push(PATH[i * 6 + k] * (1 - w) + PATH[i * 6 + 6 + k] * w);
  return o;
}
function fr(t) {
  const [x, y, z, h, p] = sample(t), hr = h * D2R, pr = p * D2R;
  return {o: V3(x, y, z),
    F: V3(-Math.sin(hr) * Math.cos(pr), Math.sin(pr), -Math.cos(hr) * Math.cos(pr)),
    R: V3(Math.cos(hr), 0, -Math.sin(hr)),
    U: V3(Math.sin(hr) * Math.sin(pr), Math.cos(pr), Math.cos(hr) * Math.sin(pr))};
}
const pt = (f, x, y, z) => f.o.clone().addScaledVector(f.R, x).addScaledVector(f.U, y).addScaledVector(f.F, z);
const at = (t, x, y, z) => pt(fr(t), x, y, z);
const loc = (c, f) => ({o: c, R: f.R, U: f.U, F: f.F});
const vdir = (f, x, y, z) => new THREE.Vector3().addScaledVector(f.R, x).addScaledVector(f.U, y).addScaledVector(f.F, z).normalize();
function perp(v) { const a = Math.abs(v.y) < 0.9 ? V3(0, 1, 0) : V3(1, 0, 0);
  const e1 = new THREE.Vector3().crossVectors(v, a).normalize(); return [e1, new THREE.Vector3().crossVectors(v, e1).normalize()]; }

// ---------- render state ----------
let R, S, C, RT, POST, PCAM, PMAT, ATLAS, STARS, card = null, mode, t0, T, fl, HK = 1;
const GU = {uGlow: {value: 1}, uGain: {value: 1}, uTime: {value: 0}, uMain: {value: Array.from({length: 8}, () => new THREE.Vector4(1, 1, 1, 1))}};
let MT = 0, NMAIN = 0, SPK = null; const GA = [];   // GA: star() gains (core baseline per star)
GU.uRes = {value: new THREE.Vector2(1920, 1080)};   // MT: live main-star tag for puffs being added (idx*4 + class); NMAIN: star() count
let FOC = null, FWD = null, BACK, FRONT, SH;

// ---------- puff volumes: camera-facing quads (optionally stretched along a world axis), premultiplied
// emission + absorption, sorted back to front ----------
const VOL_VS = `
attribute vec3 iPos; attribute float iSize; attribute float iRot; attribute vec3 iEmit; attribute float iAbs; attribute float iTex; attribute vec4 iAx; attribute float iMain;
uniform float uGlow; uniform vec4 uMain[8]; varying vec2 vUv; varying vec3 vE; varying float vA;
void main() {
  vec4 mv = viewMatrix * vec4(iPos, 1.0);
  vec2 d0 = vec2(cos(iRot), sin(iRot)), ax = (viewMatrix * vec4(iAx.xyz, 0.0)).xy;
  float al = length(ax), el = 1.0, w = 0.0;
  if (iAx.w > 1.01 && al > 1e-4) { ax /= al; ax *= (dot(ax, d0) >= 0.0 ? 1.0 : -1.0); w = smoothstep(0.1, 0.45, al); el = mix(1.0, iAx.w, w); }
  vec2 d = normalize(mix(d0, ax, w)), n = vec2(-d.y, d.x);
  // live main-star gain (twinkle + music): iMain = idx*4 + class (1 core, 2 mid, 3 halo); 0 = static
  float mg = 1.0, ms = 1.0;
  if (iMain > 0.5) { vec4 g = uMain[int(floor(iMain / 4.0 + 1e-3))]; float mc = mod(iMain + 0.01, 4.0); mg = mc < 1.5 ? g.x : (mc < 2.5 ? g.y : g.z); ms = mc < 1.5 ? 1.0 : g.w; }
  mv.xy += (d * (position.x * el) + n * position.y) * iSize * ms;
  gl_Position = projectionMatrix * mv;
  float f = smoothstep(0.25 * iSize, 0.9 * iSize, -mv.z);
  vE = iEmit * f * (iTex < 0.5 ? uGlow : 1.0) * mg; vA = iAbs * f;
  vUv = vec2((position.x + 0.5 + mod(iTex, 4.0)) * 0.25, (position.y + 0.5 + floor(iTex / 4.0)) * 0.5);
}`;
const VOL_FS = `
uniform sampler2D uTex; varying vec2 vUv; varying vec3 vE; varying float vA;
void main() { float m = texture2D(uTex, vUv).r; gl_FragColor = vec4(vE * m, vA * m); }`;

class Vol {
  constructor(order) { this.d = []; this.order = order; }
  add(p, s, e, a, tex, rot, ax, el) { this.d.push([p.x, p.y, p.z, s, rot, e[0], e[1], e[2], Math.min(Math.max(a, 0), 0.95), tex, ax.x, ax.y, ax.z, el, MT]); }
  build() {
    const n = this.d.length; if (!n) return;
    const g = new THREE.InstancedBufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute([-0.5, -0.5, 0, 0.5, -0.5, 0, 0.5, 0.5, 0, -0.5, 0.5, 0], 3));
    g.setIndex([0, 1, 2, 0, 2, 3]);
    this.a = {};
    for (const [k, w] of [["iPos", 3], ["iSize", 1], ["iRot", 1], ["iEmit", 3], ["iAbs", 1], ["iTex", 1], ["iAx", 4], ["iMain", 1]]) {
      const ab = new THREE.InstancedBufferAttribute(new Float32Array(n * w), w); ab.setUsage(THREE.DynamicDrawUsage); g.setAttribute(k, ab); this.a[k] = ab;
    }
    g.instanceCount = n;
    const m = new THREE.Mesh(g, new THREE.ShaderMaterial({uniforms: {uTex: {value: ATLAS}, uGlow: GU.uGlow, uMain: GU.uMain}, vertexShader: VOL_VS, fragmentShader: VOL_FS,
      transparent: true, depthTest: false, depthWrite: false, blending: THREE.CustomBlending, blendEquation: THREE.AddEquation,
      blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor, blendSrcAlpha: THREE.OneFactor, blendDstAlpha: THREE.OneMinusSrcAlphaFactor}));
    m.frustumCulled = false; m.renderOrder = this.order; S.add(m);
    this.k = new Float32Array(n); this.ix = Array.from({length: n}, (_, i) => i);
  }
  update(c) {
    if (!this.a) return;
    const d = this.d, k = this.k;
    for (let i = 0; i < d.length; i++) { const dx = d[i][0] - c.x, dy = d[i][1] - c.y, dz = d[i][2] - c.z; k[i] = dx * dx + dy * dy + dz * dz; }
    this.ix.sort((i, j) => k[j] - k[i]);
    const P = this.a.iPos.array, Z = this.a.iSize.array, Q = this.a.iRot.array, E = this.a.iEmit.array, A = this.a.iAbs.array, X = this.a.iTex.array, W = this.a.iAx.array, M = this.a.iMain.array;
    this.ix.forEach((i, o) => { const r = d[i];
      P[o * 3] = r[0]; P[o * 3 + 1] = r[1]; P[o * 3 + 2] = r[2]; Z[o] = r[3]; Q[o] = r[4];
      E[o * 3] = r[5]; E[o * 3 + 1] = r[6]; E[o * 3 + 2] = r[7]; A[o] = r[8]; X[o] = r[9];
      W[o * 4] = r[10]; W[o * 4 + 1] = r[11]; W[o * 4 + 2] = r[12]; W[o * 4 + 3] = r[13]; M[o] = r[14]; });
    for (const ab of Object.values(this.a)) ab.needsUpdate = true;
  }
}
// route a puff: behind the focal object -> drawn before light shafts; in front -> after (occludes them).
// tex: 0 glow, 1 wispy dust, 2 soft billow, 3 streaky (08 cones), 4 soft wide lane (filaments; atlas 4x2)
const ZERO = V3(0, 0, 0);
function puff(p, s, e, a, tex = 1, ax = null, el = 1) {
  const rot = hsh(p.x * 0.37 + p.z * 0.11, p.y * 0.53 - p.z * 0.07) * 6.2832;
  (FOC && p.clone().sub(FOC).dot(FWD) > -1e-6 ? BACK : FRONT).add(p, s, e, a, tex, rot, ax || ZERO, ax ? Math.min(el, 2.4) : 1);   // r3: cap elongation (no hair-thin lines)
}

// ---------- light shafts: axis-aligned camera-facing wedges, static, gaussian profile ----------
const SH_VS = `
attribute vec3 aApex; attribute vec3 aDir; attribute float aLen; attribute float aW0; attribute float aW1; attribute vec3 aCol;
uniform float uGain; varying float vU; varying float vS; varying float vK; varying vec3 vC;
void main() {
  float u = position.x, s = position.y;
  vec3 P = aApex + aDir * (u * aLen);
  vec3 toC = cameraPosition - P; float dc = length(toC);
  vec3 sd = cross(aDir, toC); float sl = length(sd);
  sd = sl > 1e-5 ? sd / sl : vec3(1.0, 0.0, 0.0);
  float w = mix(aW0, aW1, u);
  gl_Position = projectionMatrix * viewMatrix * vec4(P + sd * (s * w), 1.0);
  vU = u; vS = s;
  vK = smoothstep(0.08, 0.4, sl / max(dc, 1e-3)) * smoothstep(0.15 * w, 0.8 * w + 4.0, dc);
  vC = aCol * uGain;
}`;
const SH_FS = `
varying float vU; varying float vS; varying float vK; varying vec3 vC;
void main() { float a = exp(-vS * vS * 4.5) * pow(1.0 - vU, 1.7) * smoothstep(0.0, 0.03, vU) * vK; gl_FragColor = vec4(vC * a, 1.0); }`;
class Shafts {
  constructor() { this.d = []; }
  add(apex, dv, len, w0, w1, e) { this.d.push([apex, dv.clone().normalize(), len, w0, w1, e]); }
  build() {
    const n = this.d.length; if (!n) return;
    const g = new THREE.InstancedBufferGeometry(), pos = [], idx = [], NU = 32;
    for (let i = 0; i <= NU; i++) { const u = i / NU; pos.push(u, -1, 0, u, 1, 0); if (i < NU) { const b = i * 2; idx.push(b, b + 1, b + 3, b, b + 3, b + 2); } }
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); g.setIndex(idx);
    const f = (w, fn) => { const a = new Float32Array(n * w); this.d.forEach((r, i) => a.set(fn(r), i * w)); return new THREE.InstancedBufferAttribute(a, w); };
    g.setAttribute("aApex", f(3, (r) => [r[0].x, r[0].y, r[0].z])); g.setAttribute("aDir", f(3, (r) => [r[1].x, r[1].y, r[1].z]));
    g.setAttribute("aLen", f(1, (r) => [r[2]])); g.setAttribute("aW0", f(1, (r) => [r[3]])); g.setAttribute("aW1", f(1, (r) => [r[4]]));
    g.setAttribute("aCol", f(3, (r) => r[5])); g.instanceCount = n;
    const m = new THREE.Mesh(g, new THREE.ShaderMaterial({uniforms: {uGain: GU.uGain}, vertexShader: SH_VS, fragmentShader: SH_FS, side: THREE.DoubleSide,
      transparent: true, depthTest: false, depthWrite: false, blending: THREE.CustomBlending, blendEquation: THREE.AddEquation,
      blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor}));
    m.frustumCulled = false; m.renderOrder = 3; S.add(m);
  }
}
const shaft = (apex, target, w0, w1, e, gain, over = 1.15) => { const dv = target.clone().sub(apex); SH.add(apex, dv, dv.length() * over, w0, w1, sc(e, gain)); };

// ---------- textures ----------
// 2x2 atlas: 0 smooth glow; 1 wispy domain-warped dust; 2 soft low-contrast billow; 3 streaks along x (filaments).
// All dust cells fade to exactly zero well inside the cell: no visible sprite edges.
function atlas() {
  const N = 128, cv = document.createElement("canvas"); cv.width = 4 * N; cv.height = 2 * N;
  const g = cv.getContext("2d"), im = g.createImageData(4 * N, 2 * N);
  for (let c = 0; c < 5; c++) for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
    const x = (i + 0.5) / (N / 2) - 1, y = (j + 0.5) / (N / 2) - 1, r = Math.hypot(x, y);
    let m;
    if (c === 0) m = Math.exp(-r * r * 3.2) * (1 - sstep(0.7, 1, r));
    else if (c === 4) m = Math.exp(-(x * x * 1.3 + y * y * 3.0)) * (1 - sstep(0.6, 0.98, r)) * (0.6 + 0.4 * fbm(x * 1.2 + 9, y * 2.5 + 4));   // r3: soft wide dust lane (blurred cross-section)
    else {
      const sx = c === 3 ? 0.7 : 1.6, sy = c === 3 ? 3.4 : 1.6, wx = x * sx + c * 5.1, wy = y * sy - c * 3.7;
      const qx = fbm(wx, wy), qy = fbm(wx + 5.2, wy + 1.3), n = fbm(wx + 1.7 * qx, wy + 1.7 * qy);
      const fall = Math.exp(-r * r * (c === 3 ? 2.0 : 2.8)) * (1 - sstep(0.55, 0.98, r));
      m = c === 2 ? fall * (0.35 + 0.65 * clamp01((n - 0.2) * 1.6)) : fall * Math.pow(clamp01((n - 0.3) * 2.1), 1.2);
    }
    const v = Math.max(0, Math.min(255, Math.round(m * 255))), o = ((j + (c >> 2) * N) * 4 * N + i + (c & 3) * N) * 4;
    im.data[o] = im.data[o + 1] = im.data[o + 2] = v; im.data[o + 3] = 255;
  }
  g.putImageData(im, 0, 0);
  const tx = new THREE.CanvasTexture(cv); tx.generateMipmaps = false; tx.minFilter = tx.magFilter = THREE.LinearFilter; tx.flipY = false;
  return tx;
}

// ---------- stars: far sphere (follows camera = rigid sky) + near 3D field along the path (parallax) ----------
// smooth stellar scintillation: aTw = (phase, angular rate 0.5-3 Hz, amplitude); two incommensurate sines
// aTw = (phase, angular rate 0.6-3.5 Hz, brightness amp, size amp); twk() sets tS (smooth scintillation -1..1)
const TWINKLE = `float tS; float twk(vec4 a) { tS = 0.62 * sin(uTime * a.y + a.x) + 0.38 * sin(uTime * a.y * 1.618 + a.x * 2.31); return max(1.0 + a.z * tS, 0.0); }`;
// ~37% (far) / ~43% (near) strong twinklers (amp 35-60%, mostly the brighter half), others 10-25%; size +-12% / +-5%
function twAttr(r2, u) { const strong = r2() < (u > 0.5 ? 0.6 : 0.2);
  return [2 * Math.PI * r2(), 2 * Math.PI * (0.6 + 2.9 * Math.pow(r2(), 1.4)), strong ? 0.35 + 0.25 * u : 0.10 + 0.15 * u, strong ? 0.12 : 0.05]; }
const STAR_TINTS = [WHITE, BWHITE, hue(0xffe2b8), hue(0xb8c8ff), hue(0xffc0c8), hue(0xfff0a0)];
function pointsMat(vs) {
  return new THREE.ShaderMaterial({uniforms: {uK: {value: HK}, uTime: GU.uTime}, vertexShader: vs,
    fragmentShader: `varying vec3 vC; void main() { vec2 q = gl_PointCoord * 2.0 - 1.0; gl_FragColor = vec4(vC * exp(-dot(q, q) * 4.0), 1.0); }`,
    transparent: true, depthTest: false, depthWrite: false, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor});
}
function stars(n, seed, gain) {
  const r = rng(seed), pos = new Float32Array(n * 3), sz = new Float32Array(n), col = new Float32Array(n * 3);
  const r2 = rng(seed + 9173), tw = new Float32Array(n * 4);   // twinkle attrs from a separate stream: positions unchanged
  const pole = V3(0.35, 0.8, -0.48).normalize(), [b1, b2] = perp(pole);
  for (let i = 0; i < n; i++) {
    let d = rdir(r);
    if (i % 3 === 0) { const th = 2 * Math.PI * r(); d = b1.clone().multiplyScalar(Math.cos(th)).addScaledVector(b2, Math.sin(th)).addScaledVector(pole, gs(r) * 0.12).normalize(); }  // faint galactic band
    const m = r(), b = (0.12 + 1.7 * Math.pow(m, 6)) * gain;
    pos.set([d.x * 4000, d.y * 4000, d.z * 4000], i * 3);
    tw.set(twAttr(r2, m), i * 4);
    sz[i] = 2.2 + 3.2 * Math.pow(m, 8); col.set(sc(STAR_TINTS[Math.floor(r() * STAR_TINTS.length)], b), i * 3);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3)); g.setAttribute("aSize", new THREE.BufferAttribute(sz, 1)); g.setAttribute("aCol", new THREE.BufferAttribute(col, 3)); g.setAttribute("aTw", new THREE.BufferAttribute(tw, 4));
  STARS = new THREE.Points(g, pointsMat(`attribute float aSize; attribute vec3 aCol; attribute vec4 aTw; uniform float uK; uniform float uTime; varying vec3 vC;
    ${TWINKLE}
    void main() { vC = aCol * twk(aTw); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); gl_PointSize = max(aSize * uK, 1.8) * (1.0 + aTw.w * tS); }`));
  STARS.frustumCulled = false; STARS.renderOrder = 0; S.add(STARS);
}
function stars3D(n, seed, gain) {
  const r = rng(seed), r2 = rng(seed + 9173), pos = new Float32Array(n * 3), col = new Float32Array(n * 3), tw = new Float32Array(n * 4);
  for (let i = 0; i < n; i++) {
    const rho = 5 + 420 * r() * r(), th = 2 * Math.PI * r(), p = at(r() * (T + 4), rho * Math.cos(th), rho * Math.sin(th), r() * 700);
    const tint = STAR_TINTS[Math.floor(r() * STAR_TINTS.length)], u = r(), bv = u * u * u;
    pos.set([p.x, p.y, p.z], i * 3); col.set(sc(tint, gain * (0.3 + 1.2 * bv)), i * 3);
    tw.set(twAttr(r2, u), i * 4);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3)); g.setAttribute("aCol", new THREE.BufferAttribute(col, 3)); g.setAttribute("aTw", new THREE.BufferAttribute(tw, 4));
  const m = new THREE.Points(g, pointsMat(`attribute vec3 aCol; attribute vec4 aTw; uniform float uK; uniform float uTime; varying vec3 vC;
    ${TWINKLE}
    void main() { vec4 mv = modelViewMatrix * vec4(position, 1.0); float d = max(-mv.z, 0.01); gl_Position = projectionMatrix * mv;
      vC = aCol * twk(aTw);
      gl_PointSize = clamp(700.0 / d, 2.2, 5.5) * uK * (1.0 + aTw.w * tS);
      vC *= 1.0 * smoothstep(3.0, 20.0, d) * clamp(300.0 / d, 0.45, 1.6); }`));
  m.frustumCulled = false; m.renderOrder = 0; S.add(m);
}

// ---------- disk mesh (scene 11): translucent, colour gradient, fine soft gaps, azimuthal texture ----------
function disk(c, n, rad, eIn, eOut, gain) {
  const m = new THREE.Mesh(new THREE.PlaneGeometry(2 * rad, 2 * rad), new THREE.ShaderMaterial({
    uniforms: {uIn: {value: V3(...sc(eIn, gain))}, uOut: {value: V3(...sc(eOut, gain))}, uGlow: GU.uGlow},
    vertexShader: `varying vec2 vP; void main() { vP = position.xy / ${rad.toFixed(1)}; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
    fragmentShader: `uniform vec3 uIn; uniform vec3 uOut; uniform float uGlow; varying vec2 vP;
      float gap(float r, float c, float w, float k) { float x = (r - c) / w; return 1.0 - k * exp(-x * x); }
      void main() { float r = length(vP), a = atan(vP.y, vP.x);
        float t = 0.78 + 0.22 * sin(a * 3.0 + r * 17.0) * sin(a * 5.0 - r * 11.0 + 1.3) + 0.06 * sin(r * 90.0 + a * 2.0);
        float b = smoothstep(0.04, 0.1, r) * (1.0 - smoothstep(0.62, 1.0, r)) * pow(max(1.0 - r, 0.0), 1.1) * t;
        b *= gap(r, 0.31, 0.012, 0.55) * gap(r, 0.52, 0.01, 0.45) * gap(r, 0.68, 0.014, 0.4);
        gl_FragColor = vec4(mix(uIn, uOut, smoothstep(0.1, 0.8, r)) * b * uGlow, 1.0); }`,
    side: THREE.DoubleSide, transparent: true, depthTest: false, depthWrite: false, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor}));
  m.position.copy(c); m.lookAt(c.clone().add(n)); m.renderOrder = 2; m.frustumCulled = false; S.add(m);
}

// ---------- placement helpers ----------
// star puffs stay in the baked volume (same look, sorting, no double draw) but are tagged so frame() can drive
// their gain/size live through GU.uMain (twinkle + music). First star() of a scene = the main star.
function star(p, e, gain, core, halo) {
  const k = Math.min(NMAIN++, 7) * 4; GA[k / 4] = gain; if (k === 0) spikes(p, e, gain, core);
  MT = k + 1; puff(p, core, sc(mix(e, WHITE, 0.6), gain * 5), 0, 0);
  MT = k + 2; puff(p, core * 4, sc(e, gain * 0.9), 0, 0);
  MT = k + 3; puff(p, halo, sc(e, gain * 0.12), 0, 0);
  MT = 0;
}
// irregular gaussian clump (shell = [kMin, kMax, rimOnly]) on frame f axes; big soft overlapping puffs
function cloud(c, f, rx, ry, rz, n, s0, s1, eA, eB, gain, abs, seed, shell = null) {
  const r = rng(seed);
  for (let i = 0, tries = 0; i < n && tries < n * 8; tries++) {
    let x, y, z;
    if (shell) { const d = rdir(r), k = shell[0] + (shell[1] - shell[0]) * r();
      x = d.x * k; y = d.y * k; z = d.z * k; if (shell[2] && Math.abs(z / k) > 0.45) continue; }
    else { x = gs(r) * 0.5; y = gs(r) * 0.5; z = gs(r) * 0.5; }
    puff(pt(loc(c, f), x * rx, y * ry, z * rz), s0 + (s1 - s0) * r(), sc(mix(eA, eB, r()), gain * (0.5 + r())), abs * (0.5 + 0.8 * r()), 1 + Math.floor(r() * 2));
    i++;
  }
}
// near dust passing the lens at random path times (no regular spacing): lateral radius r0..r1.
// r3: elongated dust is wide/soft (tex 4), lower opacity, aligned to two flow directions per scene (no crossings)
function dustTube(n, r0, r1, s0, s1, e, gain, abs, seed, el = 1) {
  const r = rng(seed), fm = fr(T / 2), FLW = [vdir(fm, 1, 0.18, 0.1), vdir(fm, 0.85, -0.3, 0.35)], L = el > 1;
  for (let i = 0; i < n; i++) {
    const t = 0.2 + r() * (T + 6), th = 2 * Math.PI * r(), rad = r0 + (r1 - r0) * Math.pow(r(), 0.7), x = Math.cos(th) * rad, y = Math.sin(th) * rad * 0.8;
    const s = Math.min((s0 + (s1 - s0) * r()) * (L ? 1.6 : 1), Math.hypot(x, y) / 0.6);
    const ax = L ? FLW[r() < 0.7 ? 0 : 1].clone().add(V3(gs(r), gs(r), gs(r)).multiplyScalar(0.08)).normalize() : null;
    puff(at(t, x, y, 0), s, sc(e, gain * (L ? 0.5 : 1) * (0.5 + r())), abs * (L ? 0.6 : 1) * (0.5 + 0.8 * r()), L ? 4 : 1 + Math.floor(r() * 2), ax, el * (0.7 + 0.6 * r()));
  }
}

// a filament along curve P(u): random u (no lattice), jittered, puffs stretched along the tangent
function strand(P, n, s0, s1, e, gain, abs, seed, jit, el = 3) {
  const r = rng(seed);
  for (let i = 0; i < n; i++) {
    const u = r(), p = P(u), tg = P(Math.min(u + 0.01, 1)).sub(P(Math.max(u - 0.01, 0))).normalize();
    p.add(V3(gs(r), gs(r), gs(r)).multiplyScalar(jit));
    puff(p, s0 + (s1 - s0) * r(), sc(e, gain * (0.5 + r())), abs * (0.5 + 0.8 * r()), 4, tg, el * (0.7 + 0.6 * r()));
  }
}
const bez = (a, m, b) => (u) => a.clone().multiplyScalar((1 - u) * (1 - u)).addScaledVector(m, 2 * u * (1 - u)).addScaledVector(b, u * u);
const focus = (p) => { FOC = p; };

// ---------- the 12 scenes (one solitary hero each) ----------
const BUILD = {
  veil() {          // 01 vast dark molecular cloud with rim-lit ragged edge, ember inside, faint indigo shaft; title left
    const f = fr(T / 2), r = rng(15), c = pt(f, 150, 25, 400); focus(pt(f, 160, 35, 420));
    cloud(pt(f, -150, 110, 1500), f, 1300, 520, 250, 220, 300, 520, ULT, VIO, 0.03, 0, 12);
    cloud(c, f, 420, 190, 150, 900, 45, 100, IND, ULT, 0.014, 0.5, 11);
    cloud(c, f, 420, 190, 150, 420, 28, 65, mix(ULT, TEAL, 0.5), BWHITE, 0.06, 0.06, 14, [0.85, 1.1, true]);
    for (let k = 0; k < 9; k++) { const a = 2 * Math.PI * r(), e0 = pt(loc(c, f), Math.cos(a) * 200, Math.sin(a) * 90, 0),
      e1 = pt(loc(c, f), Math.cos(a) * (330 + 120 * r()), Math.sin(a) * (150 + 60 * r()), (r() - 0.5) * 100);
      strand(bez(e0, e0.clone().lerp(e1, 0.5).addScaledVector(f.U, (r() - 0.5) * 60), e1), 40, 10, 24, mix(ULT, TEAL, 0.4), 0.05, 0.08, 140 + k, 6, 3.5); }
    star(FOC, EMBER, 0.9, 6, 90);
    shaft(FOC, pt(f, 30, -70, 40), 3, 45, mix(LAV, ULT, 0.5), 0.14);
    shaft(FOC, pt(f, 110, -110, 80), 2, 30, ULT, 0.08);
    dustTube(280, 4, 26, 3, 10, ULT, 0.06, 0.12, 13);
    stars(7000, 1, 1.3); stars3D(1500, 101, 0.9);
  },
  hum() {           // 02 inside the cloud: dark indigo masses with ultramarine rim-lit edges, asymmetric lit pocket, 3 soft shafts, soft near dust
    const f = fr(T / 2), r = rng(24); focus(pt(f, -90, 50, 430));
    dustTube(380, 2.5, 18, 3, 9, mix(IND, ULT, 0.3), 0.03, 0.35, 21);   // r4: round soft wisps only (no elongation) for parallax
    [[-170, 120, 900, 260], [260, 60, 1000, 300]].forEach(([x, y, z, s]) => puff(pt(f, x, y, z), s, sc(ULT, 0.02), 0, 0));   // far faint glow behind the masses
    [[-300, -120, 300, 130], [260, -140, 360, 150], [300, 150, 520, 140], [-60, -200, 230, 110], [-380, 170, 600, 170], [130, 60, 260, 90], [-250, 20, 750, 180]].forEach(([x, y, z, s], k) => {
      const c = pt(f, x, y, z), toS = FOC.clone().sub(c).normalize();
      for (let i = 0; i < 130; i++) { const d = rdir(r), k2 = Math.pow(r(), 0.4), p = c.clone().addScaledVector(d, s * 0.6 * k2 * (0.7 + 0.6 * fbm(d.x * 2 + k, d.y * 2 - d.z)));
        const rim = sstep(0.75, 1, k2) * clamp01(d.dot(toS) * 1.3);
        puff(p, s * (0.28 + 0.2 * r()), sc(mix(IND, ULT, rim), 0.004 + 0.1 * rim * rim), 0.6 * (1 - 0.6 * rim), 1 + Math.floor(r() * 2)); }
    });
    for (let i = 0; i < 320; i++) {   // asymmetric lit pocket around the hidden star, open toward lower right
      const d = rdir(r); if (0.7 * d.x - 0.6 * d.y - 0.3 * d.z > 0.35) continue;
      const k = 0.75 + 0.6 * fbm(d.x * 2 + 3, d.y * 2 + d.z * 1.5), lit = clamp01(1.3 - 0.8 * k);
      puff(pt(loc(FOC, f), d.x * 120 * k + 20, d.y * 80 * k, d.z * 60 * k), 16 + r() * 20, sc(mix(ULT, LAV, lit), 0.05 + 0.15 * lit), 0.25, 2);
      puff(pt(loc(FOC, f), d.x * 165 * k + 25, d.y * 110 * k, d.z * 80 * k), 26 + r() * 24, sc(IND, 0.005), 0.55, 1 + Math.floor(r() * 2));
    }
    puff(FOC, 150, sc(mix(LAV, ULT, 0.5), 0.05), 0, 0);
    cloud(FOC, f, 50, 40, 30, 70, 12, 26, IND, IND, 0.006, 0.5, 23);
    star(FOC, LAV, 0.9, 5, 110);
    shaft(FOC, pt(f, 30, -20, 20), 3, 40, mix(LAV, ULT, 0.4), 0.26, 1.1);
    shaft(FOC, pt(f, 90, -50, 70), 2, 30, ULT, 0.13);
    shaft(FOC, pt(f, -40, -80, 60), 2, 24, ULT, 0.09);
    stars(5000, 2, 0.9); stars3D(1200, 102, 0.7);
  },
  reflection() {    // 03 organic curved reflection wall, irregular lit rim + wisps, teal shafts fanning over it
    const f = fr(T / 2), r = rng(33), Z0 = 330;
    const top = (u) => 70 + 55 * fbm(u * 2.2 + 3.1, 0.7) + 35 * Math.sin(u * 2.4 + 0.6) - 170 * Math.pow(Math.max(0, Math.abs(u) - 0.55) / 0.45, 2);
    const zw = (u, y) => Z0 + 170 * u * u + 70 * (fbm(u * 3 + 1, y * 0.01 + 2) - 0.5);
    focus(pt(f, 60, 120, Z0 + 170));
    for (let i = 0, k = 0; i < 1500 && k < 6000; k++) {
      const u = 2 * r() - 1, tp = top(u), dy = Math.pow(r(), 0.7) * 280, y = tp - dy;
      if (r() > 1.05 - sstep(120, 280, dy)) continue;
      const lit = Math.exp(-dy / 30);
      puff(pt(f, u * 430, y, zw(u, y) + gs(r) * 14), 30 + r() * 34, sc(mix(mix(ULT, SLATE, 0.4), TEAL, lit), 0.03 + 0.3 * lit * (0.5 + r())), 0.3 * (1 - 0.6 * lit), 1 + Math.floor(r() * 2));
      i++;
    }
    for (let k = 0; k < 26; k++) { const u = 2 * r() - 1, tp = top(u), h = 40 + r() * 80, ln = (r() - 0.5) * 70;
      strand((s) => pt(f, u * 430 + ln * s, tp + s * h, zw(u, tp) - s * 25), 18, 6, 15, mix(TEAL, BWHITE, 0.3), 0.1, 0.04, 330 + k, 4, 3); }
    star(FOC, BWHITE, 1.3, 8, 170);
    for (let i = 0; i < 9; i++) { const x = -430 + i * 107 + (r() - 0.5) * 50, u = x / 430;
      shaft(FOC, pt(f, x, top(clamp01(Math.abs(u)) * Math.sign(u)) + 60 + r() * 130, Z0 - 160 - r() * 120), 5, 50 + r() * 20, mix(TEAL, BWHITE, 0.5), 0.09, 1.3); }
    cloud(pt(f, 0, 150, 1300), f, 1000, 500, 200, 130, 280, 480, ULT, TEAL, 0.014, 0, 32);
    dustTube(260, 6, 26, 3, 9, SLATE, 0.05, 0.12, 31);
    stars(6000, 3, 1.1); stars3D(1200, 103, 0.9);
  },
  jet() {           // 04 soft luminous HH jet from a dark globule: glowing core with width variation + gentle curve, soft bow knots, haze
    const f = fr(T / 2), r = rng(43), A = pt(f, 240, 110, 650), B = pt(f, -80, -45, 30), L = A.distanceTo(B), dir = B.clone().sub(A).normalize(), [e1, e2] = perp(dir); focus(A);
    const P = (s) => A.clone().addScaledVector(dir, s * L).addScaledVector(e1, 14 * Math.sin(Math.PI * s) + 3 * Math.sin(s * 11)).addScaledVector(e2, 6 * Math.sin(s * 7 + 1));
    for (let i = 0; i < 260; i++) { const s = r(), p = P(s), dd = p.distanceTo(f.o), wv = 0.7 + 0.6 * vn(s * 9, 2.3), tg = P(Math.min(s + 0.01, 1)).sub(P(Math.max(s - 0.01, 0))).normalize();
      puff(p, (3 + 0.012 * dd + 5 * s) * wv, sc(mix(mix(LAV, TEAL, s), WHITE, 0.3), 0.07 * (1.2 - 0.5 * s)), 0, 0, tg, 2);
      puff(p, (9 + 0.03 * dd + 14 * s) * wv, sc(mix(LAV, TEAL, s), 0.012), 0, 0, tg, 1.6); }
    [0.14, 0.29, 0.41, 0.56, 0.7, 0.83].forEach((s) => { const c = P(s), w = 5 + 10 * s, nn = dir.clone().cross(f.o.clone().sub(c)).normalize();
      puff(c, w * 0.9, sc(mix(TEAL, WHITE, 0.5), 0.22), 0, 0);   // r4: compact soft bright knot on the core
      puff(c, w * 2.0, sc(TEAL, 0.03), 0, 0);
      for (let j = 0; j <= 6; j++) { const v = j / 3 - 1;   // small faint swept-back bow
        puff(c.clone().addScaledVector(nn, 0.45 * w * v).addScaledVector(dir, -0.5 * w * v * v), w * 0.45, sc(mix(TEAL, WHITE, 0.3), 0.03 * (1 - 0.5 * Math.abs(v))), 0, 0); } });
    for (let i = 0; i < 380; i++) { const s = r(), w = 6 + 45 * s, p = A.clone().addScaledVector(dir, s * L).addScaledVector(e1, gs(r) * w * 0.5).addScaledVector(e2, gs(r) * w * 0.5);
      puff(p, w * 0.7 + 5, sc(mix(VIO, LAV, 0.5), 0.03), 0.05, 2, dir, 2.4); }
    star(A, LAV, 1.0, 8, 120);
    cloud(A.clone().addScaledVector(f.F, -25), f, 75, 65, 50, 280, 14, 34, VIO, IND, 0.006, 0.7, 44);
    cloud(A, f, 75, 65, 55, 140, 14, 30, LAV, VIO, 0.04, 0.05, 45, [0.9, 1.15, true]);
    cloud(pt(f, 60, 30, 300), f, 440, 230, 380, 520, 32, 85, SLATE, VIO, 0.026, 0.12, 42);
    dustTube(300, 3, 20, 3, 9, VIO, 0.05, 0.15, 41, 2.2);
    stars(4500, 4, 0.9); stars3D(1400, 104, 0.8);
  },
  proplyds() {      // 05 staggered tear-drop cocoons (all different sizes), slate ionised glow, soft elongated tails
    const f0 = fr(0), f = fr(T / 2), Sx = pt(f, 520, 300, 1000); focus(Sx);
    star(Sx, BWHITE, 1.0, 10, 200);
    cloud(pt(f, 100, 60, 900), f, 700, 350, 150, 220, 160, 340, SLATE, VIO, 0.022, 0, 51);
    [[-14, -6, 60, 3.5], [24, 9, 115, 6], [-60, 28, 190, 11], [70, -35, 260, 8], [-130, -50, 360, 18], [150, 60, 430, 14], [-25, 85, 520, 26], [230, -90, 640, 22], [-260, 40, 780, 30]]
      .forEach(([x, y, z, s], k) => { const c = pt(f0, x, y, z), d = Sx.clone().sub(c).normalize();
        puff(c, s * 2, sc(mix(VIO, ROSE, 0.5), 0.2), 0.25, 2);
        puff(c.clone().addScaledVector(d, s * 0.5), s * 1.3, sc(ROSE, 0.9), 0, 0);
        strand((u) => c.clone().addScaledVector(d, -s * (0.4 + 6 * u)), 14, s * 0.9, s * 1.6, VIO, 0.08, 0.15, 500 + k, s * 0.12, 2.5); });
    [[-200, -100, 300], [0, -150, 200], [-350, 50, 400], [100, -250, 500]].forEach(([x, y, z]) => shaft(Sx, pt(f, x, y, z), 10, 90, mix(VIO, ROSE, 0.4), 0.04));
    dustTube(280, 6, 26, 3, 8, VIO, 0.04, 0.1, 52);
    stars(6000, 5, 1.1); stars3D(1400, 105, 0.9);
  },
  front() {         // 06 ionisation front below: ragged sheet, bright rim, columns/fingers with lit tips, grazing shafts
    const r = rng(61), Te = T + 12, fe = fr(Te);
    const yS = (x, t) => -18 + 7 * Math.sin(x * 0.021 + t * 0.11) + 5 * Math.sin(x * 0.057 - t * 0.23 + 1.3);
    focus(pt(fe, -120, 70, 1000));
    for (let i = 0; i < 1200; i++) { const t = r() * Te, x = (2 * r() - 1) * 320;
      puff(at(t, x, yS(x, t) - 4 - r() * 28, 0), 14 + r() * 18, sc(mix(VIO, ROSE, 0.4 * r()), 0.035 + 0.03 * r()), 0.5, 1 + Math.floor(r() * 2)); }
    for (let i = 0; i < 520; i++) { const t = r() * Te, x = (2 * r() - 1) * 320;
      puff(at(t, x, yS(x, t) + 1, 0), 5 + r() * 8, sc(mix(ROSE, WGOLD, 0.3 * r()), 0.12 * (0.5 + r())), 0, 4, fr(t).R, 2.4); }
    for (let i = 0; i < 700; i++) { const x = (2 * r() - 1) * 460, z = r() * 1000;
      puff(pt(fe, x, yS(x, Te + z / 6) - z * 0.01, z), 22 + 0.05 * z + r() * 24, sc(mix(VIO, ROSE, r()), 0.045 + 0.05 * r()), 0.5, 1 + Math.floor(r() * 2)); }
    for (let k = 0; k < 24; k++) { const t = 0.2 * T + r() * (Te - 0.2 * T), x = (r() < 0.5 ? -1 : 1) * (25 + r() * 230), y0 = yS(x, t), h = 30 + r() * 110, ln = (r() - 0.5) * 0.4;
      strand((s) => at(t, x + ln * s * h, y0 + s * h, 0), 30, 5 + 0.05 * h, 9 + 0.09 * h, mix(VIO, ROSE, 0.3), 0.05, 0.5, 600 + k, 2 + 0.03 * h, 2.5);
      puff(at(t, x + ln * h, y0 + h, 0), 0.3 * h, sc(mix(ROSE, WGOLD, 0.4), 0.35), 0, 0); }
    star(FOC, mix(LAV, ROSE, 0.4), 1.4, 12, 260);
    cloud(FOC.clone().addScaledVector(fe.F, -80), fe, 120, 40, 40, 70, 20, 45, VIO, VIO, 0.004, 0.5, 63);
    [-260, -170, -80, 10, 100, 190, 270].forEach((x, i) => shaft(FOC, at(T * 0.6, x, -6 + (i % 2) * 8, 0), 6, 80, ROSE, 0.08, 1.3));
    stars(5000, 6, 1.0); stars3D(1300, 106, 0.8);
  },
  abyss() {         // 07 deep section: camera inside a vast cavity; soft-edged ultramarine/slate walls, lit inner rims, holes; aligned soft lanes
    const f = fr(T / 2), r = rng(71), c = pt(f, 0, 0, 90), G = pt(f, 35, -20, 230); focus(G);
    for (let i = 0; i < 2000; i++) { const d = rdir(r), n = fbm(d.x * 1.7 + d.z * 0.9 + 4, d.y * 1.7 - d.z * 0.6 + 2);
      if (n > 0.66) continue;   // holes: stars show through
      const rad = 250 * (0.8 + 0.45 * n), edge = sstep(0.48, 0.66, n);
      if (r() < 0.42) puff(c.clone().addScaledVector(d, rad - 15 - r() * 12), 30 + r() * 30, sc(mix(SLATE, LAV, 0.3 * r()), 0.05 + 0.12 * edge), 0.1, 2);
      else puff(c.clone().addScaledVector(d, rad + r() * 20), 46 + r() * 40, sc(mix(IND, ULT, r()), 0.02), 0.5, 2); }
    const ax0 = vdir(f, 0.25, 1, 0.1);   // lanes circle one common axis (latitude bands): no crossings
    for (let k = 0; k < 7; k++) { const a = ax0.clone().add(V3(gs(r), gs(r), gs(r)).multiplyScalar(0.06)).normalize(), [b1, b2] = perp(a), ph = r() * 6.28, sp = 0.9 + r() * 0.9, lat = (r() - 0.5) * 160, rr = Math.sqrt(235 * 235 - lat * lat);
      strand((u) => { const q = ph + u * sp; return c.clone().addScaledVector(a, lat).addScaledVector(b1, Math.cos(q) * rr).addScaledVector(b2, Math.sin(q) * rr); }, 45, 22, 40, mix(SLATE, BWHITE, 0.3), 0.025, 0.08, 700 + k, 8, 2.2); }
    star(G, mix(SLATE, BWHITE, 0.6), 0.55, 6, 170);
    [[-120, 60, -230], [90, -40, -230], [20, 110, -230], [-60, -90, -200]].forEach(([x, y, z]) => shaft(G, pt(loc(G, f), x, y, z), 10, 110, SLATE, 0.04, 1.0));
    dustTube(240, 4, 30, 3, 9, SLATE, 0.03, 0.12, 72, 2);
    stars(3500, 7, 0.9); stars3D(700, 107, 0.6);
  },
  outflow() {       // 08 bipolar outflow: hourglass of two lit cones, dark waist lane, bright waist star; pull-up
    const f = fr(T / 2), r = rng(81), W = pt(f, 25, 20, 330), ax = vdir(f, 0.3, 0.92, -0.25), [e1, e2] = perp(ax), Vc = f.o.clone().sub(W).normalize(); focus(W);
    for (const sg of [1, -1]) for (let i = 0; i < 900; i++) {
      const d = 8 + 270 * Math.pow(r(), 0.8), rho = (10 + d * 0.42) * (1 + 0.08 * gs(r)), ph = 2 * Math.PI * r();
      const nn = e1.clone().multiplyScalar(Math.cos(ph)).addScaledVector(e2, Math.sin(ph)), edge = 1 - Math.abs(nn.dot(Vc)), k = 1 - d / 280;
      puff(W.clone().addScaledVector(ax, sg * d).addScaledVector(nn, rho), 8 + 0.1 * rho + r() * 8, sc(mix(VIO, ROSE, k), 0.015 + 0.09 * edge * edge + 0.22 * k * k * k), 0.18, 3, ax, 2.2); }
    for (let i = 0; i < 320; i++) { const ph = 2 * Math.PI * r(), rho = 16 + r() * 32, nn = e1.clone().multiplyScalar(Math.cos(ph)).addScaledVector(e2, Math.sin(ph));
      puff(W.clone().addScaledVector(nn, rho).addScaledVector(ax, gs(r) * 4), 12 + r() * 10, sc(ROSE, 0.008), 0.65, 2); }
    for (let i = 0; i < 160; i++) { const ph = 2 * Math.PI * r(), rho = 46 + r() * 10, nn = e1.clone().multiplyScalar(Math.cos(ph)).addScaledVector(e2, Math.sin(ph));
      puff(W.clone().addScaledVector(nn, rho).addScaledVector(ax, gs(r) * 3), 8 + r() * 6, sc(mix(ROSE, WGOLD, 0.5), 0.12), 0, 3, nn.clone().cross(ax), 2.5); }
    star(W, mix(ROSE, WGOLD, 0.6), 1.6, 9, 120);
    for (const sg of [1, -1]) [[0.04, 0.02], [-0.08, 0.06], [0.1, -0.07]].forEach(([a, b]) =>
      SH.add(W, ax.clone().multiplyScalar(sg).addScaledVector(e1, a).addScaledVector(e2, b), 300, 4, 60, sc(ROSE, 0.07)));
    cloud(pt(f, 0, 0, 600), f, 800, 400, 200, 120, 200, 380, VIO, ROSE, 0.012, 0, 83);
    dustTube(380, 3, 22, 2, 7, VIO, 0.05, 0.15, 82, 2.5);
    stars(4000, 8, 0.9); stars3D(1300, 108, 0.8);
  },
  cocoon() {        // 09 dark dense ELONGATED cocoon seen side-on, rose rim light, glowing cracks with escaping shafts
    const f = fr(T / 2), r = rng(91), c = pt(f, -40, 5, 290), LA = vdir(f, 0.95, 0.18, 0.25), [b1, b2] = perp(LA), Vc = f.o.clone().sub(c).normalize(), a = 170, b = 58; focus(c);
    const cr = [[0.35, 0.3, -0.89], [-0.55, -0.25, -0.8], [0.75, -0.2, -0.63], [-0.2, 0.55, -0.81]].map(([x, y, z], k) => {
      const d = vdir(f, x, y, z), [p1, p2] = perp(d), q = k * 1.1; return [d, p1.multiplyScalar(Math.cos(q)).addScaledVector(p2, Math.sin(q))]; });
    for (let i = 0; i < 2600; i++) { const dv = rdir(r), j = 1 + 0.08 * gs(r);
      const p = c.clone().addScaledVector(LA, dv.x * a * j).addScaledVector(b1, dv.y * b * j).addScaledVector(b2, dv.z * b * j), w = p.clone().sub(c).normalize();
      let ce = 0, skip = false;
      for (const [d, nn] of cr) if (w.dot(d) > 0.88) { const q = Math.abs(w.dot(nn)); if (q < 0.06) skip = true; else ce = Math.max(ce, 1 - sstep(0.06, 0.15, q)); }
      if (skip) continue;
      const nr = LA.clone().multiplyScalar(dv.x / a).addScaledVector(b1, dv.y / b).addScaledVector(b2, dv.z / b).normalize(), rim = 1 - Math.abs(nr.dot(Vc));
      puff(p, 14 + r() * 13, mix(sc(ROSE, 0.008 + 0.08 * rim * rim * rim), sc(RAMB, 0.4), ce), 0.75 * (1 - 0.5 * ce), 1 + Math.floor(r() * 2)); }
    for (const sg of [1, -1]) for (let k = 0; k < 4; k++) { const o = c.clone().addScaledVector(LA, sg * a * 0.9), dd = LA.clone().multiplyScalar(sg).addScaledVector(b1, (r() - 0.5) * 0.6).addScaledVector(b2, (r() - 0.5) * 0.6);
      strand((u) => o.clone().addScaledVector(dd, u * 130), 24, 10, 20, ROSE, 0.035, 0.3, 900 + k + (sg > 0 ? 10 : 0), 6, 3); }
    for (let i = 0; i < 150; i++) puff(c.clone().addScaledVector(LA, gs(r) * a * 0.35).addScaledVector(b1, gs(r) * b * 0.35).addScaledVector(b2, gs(r) * b * 0.35), 20 + r() * 20, sc(RAMB, 0.08), 0, 0);
    star(c, RAMB, 2.0, 10, 70);
    cr.forEach(([d]) => { SH.add(c, d, 450, 4, 75, sc(mix(ROSE, RAMB, 0.5), 0.12)); SH.add(c, d.clone().add(V3(0.03, -0.02, 0.02)), 380, 3, 50, sc(RAMB, 0.06)); });
    cloud(pt(f, 0, 0, 1100), f, 900, 400, 200, 130, 240, 440, VIO, ROSE, 0.014, 0, 93);
    dustTube(280, 6, 26, 3, 9, ROSE, 0.04, 0.15, 92, 2);
    stars(5000, 9, 1.0); stars3D(1400, 109, 0.8);
  },
  breakout() {      // 10 inside torn dust: dark tatters, torn curtain with holes and dark lanes, star half revealed, broad smooth amber shafts
    const f = fr(T / 2), r = rng(101), Sx = pt(f, 40, 40, 480); focus(Sx);
    for (let i = 0, k = 0; i < 1500 && k < 8000; k++) {
      const x = (2 * r() - 1) * 480, y = (2 * r() - 1) * 290, hole = Math.exp(-((x - 62) ** 2 + (y - 8) ** 2) / (2 * 70 * 70));
      const h = fbm(x / 150 + 3.3, y / 150 + 1.1) + 0.55 * hole; if (h > 0.62) continue;
      const edge = sstep(0.45, 0.62, h), z = 230 + 60 * (fbm(x / 90, y / 90) - 0.5) + gs(r) * 12;
      puff(pt(f, x, y, z), 26 + r() * 28, sc(mix(sc(ROSE, 0.35), RAMB, edge), 0.008 + 0.3 * edge * edge * (0.5 + r())), 0.7 * (1 - 0.5 * edge), 1 + Math.floor(r() * 2));
      i++;
    }
    [-160, -70, 160].forEach((y0, k) => strand((u) => pt(f, -450 + 900 * u, y0 + 25 * Math.sin(u * 3 + k), 330 + 30 * Math.sin(u * 2)), 60, 30, 55, ROSE, 0.004, 0.55, 1100 + k, 10, 2.2));   // dark lanes for contrast
    dustTube(300, 3, 22, 4, 12, mix(RAMB, ROSE, 0.5), 0.025, 0.45, 103, 2.2);
    for (let k = 0; k < 10; k++) { const t = r() * (T + 4), side = r() < 0.5 ? -1 : 1, y = (r() - 0.5) * 30, x0 = side * (7 + r() * 20);
      strand((u) => at(t + (u - 0.5) * 3, x0 + side * u * 40, y + (u - 0.5) * 8, 0), 18, 10, 20, mix(RAMB, ROSE, 0.4), 0.02, 0.5, 1000 + k, 3, 2.2); }
    star(Sx, mix(RAMB, WGOLD, 0.6), 4, 14, 240);
    for (let i = 0; i < 9; i++) shaft(Sx, pt(f, (r() - 0.5) * 300, (r() - 0.5) * 220, -40), 10, 120 + r() * 50, mix(RAMB, GOLD, 0.5), 0.08, 1.3);
    cloud(pt(f, 60, 60, 900), f, 800, 400, 200, 120, 220, 420, RAMB, ROSE, 0.01, 0, 102);
    stars(2500, 10, 0.7); stars3D(900, 110, 0.6);
  },
  disk() {          // 11 translucent tilted protoplanetary disk: soft gradient, fine gaps, dusty flared edge; descent
    const f = fr(T / 2), r = rng(111), Sx = pt(f, 0, -35, 400); focus(Sx);
    const n = new THREE.Vector3().addScaledVector(f.U, 0.94).addScaledVector(f.F, -0.34).addScaledVector(f.R, 0.05).normalize(), [e1, e2] = perp(n);
    disk(Sx, n, 230, mix(WGOLD, GOLD, 0.3), mix(RAMB, ROSE, 0.4), 0.3);
    for (let i = 0; i < 700; i++) { const rad = 25 + Math.pow(r(), 0.7) * 215, th = 2 * Math.PI * r(), tg = e1.clone().multiplyScalar(-Math.sin(th)).addScaledVector(e2, Math.cos(th));
      const p = Sx.clone().addScaledVector(e1, Math.cos(th) * rad).addScaledVector(e2, Math.sin(th) * rad).addScaledVector(n, gs(r) * 0.04 * rad);
      puff(p, 7 + 0.06 * rad + r() * 5, sc(mix(mix(WGOLD, GOLD, 0.4), RAMB, rad / 240), 0.022 * (1.1 - rad / 240) + 0.005), 0.08, 1 + Math.floor(r() * 2), tg, 2.5); }
    for (let i = 0; i < 650; i++) { const rad = 150 + r() * 110, th = 2 * Math.PI * r(), tg = e1.clone().multiplyScalar(-Math.sin(th)).addScaledVector(e2, Math.cos(th));
      const p = Sx.clone().addScaledVector(e1, Math.cos(th) * rad).addScaledVector(e2, Math.sin(th) * rad).addScaledVector(n, (r() < 0.5 ? -1 : 1) * Math.pow(rad / 240, 2) * 30 * r() + gs(r) * 4);
      puff(p, 12 + r() * 14, sc(mix(RAMB, ROSE, 0.4), 0.02), 0.2, 1 + Math.floor(r() * 2), tg, 2.5); }
    for (let i = 0; i < 200; i++) { const rad = 50 + r() * 170, th = 2 * Math.PI * r();
      puff(Sx.clone().addScaledVector(e1, Math.cos(th) * rad).addScaledVector(e2, Math.sin(th) * rad).addScaledVector(n, gs(r) * 0.01 * rad), 6 + 0.05 * rad, [0, 0, 0], 0.4, 2); }
    star(Sx, WGOLD, 2.6, 10, 120);
    [[-260, 200, 150], [-120, 260, 100], [-330, 90, 200]].forEach(([x, y, z]) => shaft(Sx, pt(f, x, y, z), 6, 70, mix(GOLD, WGOLD, 0.5), 0.03));
    cloud(pt(f, 0, 0, 1100), f, 900, 400, 200, 120, 220, 420, RAMB, ROSE, 0.012, 0, 112);
    dustTube(260, 6, 24, 3, 8, mix(GOLD, RAMB, 0.5), 0.035, 0.08, 113);
    stars(6000, 11, 1.1); stars3D(1400, 111, 0.9);
  },
  firstlight() {    // 12 G-major close: the young star revealed, wide white-gold shafts slowly brighten (no flash); end card right
    const f = fr(T / 2), r = rng(121), Sx = pt(f, -80, 25, 560); focus(Sx);
    star(Sx, WGOLD, 3.2, 14, 260);
    cloud(Sx, f, 160, 160, 160, 700, 25, 55, GOLD, WGOLD, 0.03, 0.08, 123, [0.6, 1.4]);
    for (let k = 0; k < 12; k++) { const a = k * Math.PI / 6 + (r() - 0.5) * 0.35;
      SH.add(Sx, vdir(f, Math.cos(a), Math.sin(a), -0.35), 600 + r() * 200, 6, 110 + r() * 40, sc(mix(WGOLD, GOLD, r()), 0.05)); }
    dustTube(260, 8, 24, 2.5, 7, GOLD, 0.03, 0.05, 122);
    stars(6500, 12, 1.2); stars3D(1200, 112, 0.8);
  },
};

// ---------- post pass: exposure, ACES, gentle vignette, sRGB, static dither (no animated noise) ----------
const POST_FS = `
uniform sampler2D tSrc; uniform float uExp; uniform vec2 uRes; varying vec2 vUv;
void main() {
  vec3 c = texture2D(tSrc, vUv).rgb * uExp;
  c = clamp((c * (2.51 * c + 0.03)) / (c * (2.43 * c + 0.59) + 0.14), 0.0, 1.0);
  float r = length((vUv - 0.5) * vec2(uRes.x / uRes.y, 1.0));
  c *= mix(1.0, 0.78, smoothstep(0.45, 1.05, r));
  c = mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
  c += (fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715)))) - 0.5) / 255.0;
  gl_FragColor = vec4(c, 1.0);
}`;

export async function load(ctx) {
  mode = ctx.data.mode; t0 = ctx.data.t0; fl = FL[mode]; T = fl.bars * BAR;
  const W = ctx.width, H = ctx.height; HK = H / 1080; GU.uRes.value.set(W, H);
  document.body.style.background = "#000";
  R = new THREE.WebGLRenderer({canvas: ctx.canvas, antialias: false, powerPreference: "high-performance"});
  R.setPixelRatio(1); R.setSize(W, H, false); R.setClearColor(0x000000, 1);
  S = new THREE.Scene(); C = new THREE.PerspectiveCamera(FOV, W / H, 0.5, 9000);
  setStage({renderer: R, scene: S, camera: C, width: W, height: H});
  RT = new THREE.WebGLRenderTarget(W, H, {type: THREE.HalfFloatType, depthBuffer: false, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter});
  PMAT = new THREE.ShaderMaterial({uniforms: {tSrc: {value: RT.texture}, uExp: {value: 1}, uRes: {value: new THREE.Vector2(W, H)}},
    vertexShader: `varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`, fragmentShader: POST_FS, depthTest: false, depthWrite: false});
  POST = new THREE.Scene(); POST.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), PMAT)); PCAM = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

  buildPath(fl, t0, T); FWD = fr(0).F;
  ATLAS = atlas(); BACK = new Vol(1); FRONT = new Vol(4); SH = new Shafts();
  NMAIN = 0; SPK = null; BUILD[mode]();
  BACK.build(); FRONT.build(); SH.build();

  if (mode === "veil") {   // static title, text only fades (the sky never does)
    card = await titleCard(ctx, {title: TITLE, subtitle: " ", side: "left", settle: 0, size: 5.4, tracking: 0.18, subSize: 2.0, subTracking: 0.26,
      start: 0.5 * BAR, fadeIn: 0.75 * BAR, hold: 3.0 * BAR, fadeOut: 1.0 * BAR, shade: 0.7,
      color: "#eef0ff", subColor: "#c8d2ff", accent: "#8fa2ff", glow: "rgba(80,100,255,.35)"});
    const sub = document.querySelector('[data-vidgen-id="title-card"] .vg-card-sub');
    if (sub) { const d = sub.cloneNode(false); d.textContent = "G MINOR \u00b7 69 BPM"; d.style.color = "#d6dcff"; d.style.marginTop = "0.9em"; sub.after(d); }
  }
  if (mode === "firstlight") {   // end card on the right, from bar 50; no personal credit
    card = await endCard(ctx, {title: TITLE, subtitle: "Made with schu-video-generator", link: "https://github.com/joaopauloschuler/schu-video-generator",
      side: "right", size: 4.4, tracking: 0.2, lineSize: 2.1, start: 1.0 * BAR, settle: 0, shade: 1.0,
      color: "#fff6e6", accent: "#ffc96a", glow: "rgba(255,201,106,.35)", lineColor: "#ffe6b8"});
    const dark = "0 0 0.18em rgba(0,0,0,.95), 0 0 0.6em rgba(0,0,0,.85), 0 0 1.4em rgba(0,0,0,.6)";
    card.element.querySelectorAll(".vg-card-sub, .vg-card-link, .vg-card-line").forEach((d) => { d.style.textShadow = dark; });
    const ti = card.element.querySelector(".vg-card-title"); if (ti) ti.style.textShadow = dark + ", 0 0 1.6em rgba(255,201,106,.3)";
  }
}

// music features at absolute time ta, linearly interpolated between the 30 fps samples, index clamped
function music(ta) {
  const x = Math.min(SYNC.n - 1, Math.max(0, ta * SYNC.fps)), i = Math.floor(x), j = Math.min(SYNC.n - 1, i + 1), u = x - i;
  const at = (a) => a[i] + (a[j] - a[i]) * u;
  return {lvl: at(SYNC.lvl), low: at(SYNC.low), bump: at(SYNC.bump), beat: at(SYNC.beat)};
}
// main-star light (r2): baseline core lowered below clipping so the flicker reads; organic twinkle (incommensurate
// sines 0.8-2.7 Hz + value noise + small 4.7/5.9 Hz micro-scintillation), soft-capped at +-35% (never < 0.65 of mean),
// times a multiplicative music pulse (bump smoothed over 3 frames -> per-frame step < ~0.3 of the star's light).
const tws = (ta, k) => { const q = 1.7 * k + 0.37, T2 = 2 * Math.PI * ta;
  const raw = 0.11 * Math.sin(0.83 * T2 + q) + 0.08 * Math.sin(1.57 * T2 + 2.1 * q) + 0.05 * Math.sin(2.71 * T2 + 0.6 * q)
    + 0.22 * (vn(ta * 1.9, 11 * k + 3) - 0.5) + 0.035 * Math.sin(4.7 * T2 + 1.3 * q) + 0.025 * Math.sin(5.9 * T2 + 0.4 * q);
  return 0.35 * Math.tanh(raw / 0.35); };
const CORE0 = (gain) => 0.65 * Math.pow(Math.min(1, 1.4 / gain), 0.6);   // pulse-0 core gain: core sits ~70-80% of white
function mainStar(ta, m) {
  const early = ta < 34 ? 1.35 : 1;   // before the first real onsets the beat/loudness carry the breathing
  const bS = (m.bump + music(ta - 1 / 30).bump + music(ta - 2 / 30).bump) / 3;
  for (let k = 0; k < Math.min(NMAIN, 8); k++) {
    const tw = tws(ta, k), cb = CORE0(GA[k]), kb = Math.min(1.5, Math.log(1.25 / cb));
    const p = k === 0 ? 0.85 * bS + early * (0.22 * m.beat + 0.08 * m.lvl) : 0, bb = k === 0 ? bS : 0, bt = k === 0 ? m.beat : 0;
    GU.uMain.value[k].set(cb * (1 + tw) * Math.exp(kb * p), 0.9 * (1 + 0.8 * tw) * (1 + 0.45 * p), (1 + 0.3 * tw) * (1 + 0.2 * p),
      1 + 0.32 * tw + 0.10 * bb + 0.03 * bt);   // glow radius +-8% twinkle, +10% at bump 1
    if (k === 0 && SPK) { const tc = Math.min(1.3, Math.max(0.7, 1 + 1.2 * tw));
      SPK.uSpk.value.x = tc * (1 + 0.35 * bb + 0.08 * bt); SPK.uSpk.value.y = tc * (1 + 0.4 * bb + 0.15 * bt); }
  }
}
// soft 4-point diffraction cross on the main star (2 long + 2 short arms, fixed per-scene tilt 20-35 deg), screen-space,
// drawn after BACK/shafts and before FRONT (front dust still occludes it); length/brightness driven by mainStar()
const SPK_VS = `attribute vec2 aArm; uniform vec3 uPos; uniform vec4 uSpk; uniform vec2 uRes; varying vec2 vQ;
void main() {
  vec4 mv = viewMatrix * vec4(uPos, 1.0), cl = projectionMatrix * mv; float z = -mv.z, k = uRes.y / 1080.0;
  float px = uSpk.w * projectionMatrix[1][1] / max(z, 1e-3) * 0.5 * uRes.y;
  float L = clamp(5.0 * px, 40.0 * k, 300.0 * k) * uSpk.x * aArm.y, wd = (1.6 * k + 0.012 * L);
  float an = uSpk.z + aArm.x * 1.5707963; vec2 d = vec2(cos(an), sin(an)), n = vec2(-d.y, d.x);
  vQ = position.xy; gl_Position = z > 0.5 ? vec4(cl.xy + (d * position.x * L + n * position.y * wd) * 2.0 / uRes * cl.w, cl.z, cl.w) : vec4(0.0, 0.0, 2.0, 1.0);
}`;
const SPK_FS = `uniform vec3 uCol; uniform vec4 uSpk; varying vec2 vQ;
void main() { float y2 = vQ.y * vQ.y; gl_FragColor = vec4(uCol * uSpk.y * pow(1.0 - vQ.x, 1.8) * exp(-y2 * 3.0) * (1.0 - y2), 0.0); }`;
function spikes(p, e, gain, core) {
  const v = [], a = [];
  for (let k = 0; k < 4; k++) for (const [x, y] of [[0, -1], [1, -1], [1, 1], [0, -1], [1, 1], [0, 1]]) { v.push(x, y, 0); a.push(k, k % 2 ? 0.55 : 1); }
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(v, 3)); g.setAttribute("aArm", new THREE.Float32BufferAttribute(a, 2));
  const ang = (20 + 15 * hsh(Object.keys(FL).indexOf(mode) * 3.1, 7.7)) * D2R;
  SPK = {uPos: {value: p.clone()}, uSpk: {value: new THREE.Vector4(1, 1, ang, core)}, uRes: GU.uRes, uCol: {value: new THREE.Color(...sc(mix(e, WHITE, 0.55), 0.45 * Math.sqrt(Math.min(gain, 2.5))))}};
  const m = new THREE.Mesh(g, new THREE.ShaderMaterial({uniforms: SPK, vertexShader: SPK_VS, fragmentShader: SPK_FS, transparent: true,
    depthTest: false, depthWrite: false, blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor,
    blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor}));   // pure additive light, target alpha untouched
  m.frustumCulled = false; m.renderOrder = 3.5; S.add(m);
}
export function frame(t, ctx) {
  const [x, y, z, h, p, b] = sample(t);
  C.position.set(x, y, z); C.rotation.set(p * D2R, h * D2R, -b * D2R, "YXZ"); C.updateMatrixWorld();
  if (STARS) STARS.position.copy(C.position);   // far stars at infinity: rigid sky
  BACK.update(C.position); FRONT.update(C.position);
  const g = mode === "firstlight" ? q5(t / (2 * BAR)) : 0;   // G-major bloom: slow 2-bar brightening, no flash
  GU.uGlow.value = mode === "firstlight" ? 0.7 + 0.45 * g : 1;
  const ta = t0 + t, m = music(ta);
  GU.uTime.value = ta;   // background scintillation, absolute time -> continuous across cuts
  mainStar(ta, m);
  GU.uGain.value = (mode === "firstlight" ? 0.75 + 0.5 * g : 1) * (1 + 0.08 * m.bump);   // faint shaft swell on onsets
  PMAT.uniforms.uExp.value = fl.ex * (1 + 0.12 * g);
  R.setRenderTarget(RT); R.render(S, C); R.setRenderTarget(null); R.render(POST, PCAM);
  if (card) card.update(t);
}
