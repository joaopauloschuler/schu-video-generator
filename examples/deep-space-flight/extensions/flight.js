// Deep Space Flight: 13 distinct scenes of 8 bars (one web_cut scene each; data.mode picks the scene).
// Ailerons + elevator only, zero commanded yaw, 5th-order stick, cruise 25 u/s, through gas clouds.
// Title card "Deep Space Flight" on the first scene, the end card on the last.
import * as THREE from "three";
import {clamp, smoothstep, hash} from "vidgen/music-time";
import {setStage, color, mixColor, Glow, makeStarShell, makeFlare, setFlare, SkyDome} from "vidgen/three-kit";
import {Finish} from "vidgen/three-finish";
import {spaceSky, spiralGalaxy} from "vidgen/space-sky";
import {titleCard, endCard} from "vidgen/title-cards";


// FLIGHT-BEGIN  (the flight model: standalone, no imports)
// Draft 5.
// Diagnosis of draft 4: rates() set body yaw w[1] = G*r_y/V, i.e. a commanded coordinated-turn yaw
// (the same rotation a rudder would provide to keep sideslip at 0). At draft 4's ~20-24 deg banks
// that yaw is ~90% of the heading change, so the world swings about the camera's vertical axis.
// Camera orientation is otherwise the integrated quaternion (no look-at).
// camTurn runs with turn [0,0,0] (identity). The "no angular acceleration" feel is the 0.5 s
// raised-cosine edge + long constant-rate plateau of draft 4's pulses (accel is ~0 for most of each input).
// Fix: commanded body yaw is exactly 0. Aileron = roll rate about the forward axis; elevator = pitch
// rate about the wing axis. Heading changes only because a banked pull rotates the nose in a tilted
// plane (velocity follows the nose). Stick inputs are 5th-order smoothsteps of the integrated angle
// so rate and acceleration are 0 at onset and release (acceleration is continuous; no rate steps).
const BAR = 240 / 138.4615385, DUR = 8 * BAR;
const V0 = 25, G = 8.2, KV = 0.3, HZ = 1200, OUT = 120, D2R = Math.PI / 180;
// roll/pitch: [start s, duration s, integrated angle change deg] via a 5th-order smoothstep (off-grid)
const SCENES = {
  // v2: per-scene attitude (bank0/pitch0) and one or two stick moves with different shapes; roll accel <= ~3.3 deg/s^2, no commanded yaw.
  ring:     {y: 0, hdg: 0, bank0: 0,   pitch0: 1,   roll: [[0.60, 10.40, 18]],                    pitch: [[1.60, 10.00, 3]],
             clouds: [[7.5, 30, 14, -6]]},                                                          // gentle glide, thin wisp
  nova:     {y: 0, hdg: 0, bank0: 24,  pitch0: 3,   roll: [[0.50, 10.00, -52]],                    pitch: [[1.20, 10.60, 6]],
             clouds: [[4.0, 36, -10, 4], [10.5, 40, 12, -4]]},                                      // rolling reversal round the bubble
  corridor: {y: 0, hdg: 0, bank0: -28, pitch0: 0,   roll: [[0.50, 7.10, 26], [7.80, 5.50, -14]],   pitch: [[1.00, 10.00, -4]],
             clouds: [[2.5, 40, 0, 0], [6.0, 44, 6, -4], [9.5, 44, -8, 3], [12.8, 40, 4, 0]]},     // S-weave in a gas corridor
  above:    {y: 0, hdg: 0, bank0: 6,   pitch0: -16, roll: [[1.00, 9.00, 6]],                       pitch: [[0.80, 12.00, 16]],
             clouds: [[6.0, 30, 0, 18]]},                                                           // high glide: dive in, pull level
  globular: {y: 0, hdg: 0, bank0: 0,   pitch0: 0,   roll: [[1.00, 12.00, 5]],                      pitch: [[2.00, 10.00, 2]],
             clouds: []},                                                                           // long straight cruise, no gas
  pillars:  {y: 0, hdg: 0, bank0: 62,  pitch0: -8,  roll: [[3.00, 10.00, -44]],                   pitch: [[0.40, 11.00, 34]],
             clouds: [[2.0, 50, 20, 0], [8.5, 60, -25, 0]]},                                        // steep right bank + pull: a ~25 deg sweep, then rolls out
  pair:     {y: 0, hdg: 0, bank0: -46, pitch0: -6,  roll: [[0.40, 12.30, 84]],                    pitch: [[1.50, 10.00, 8]],
             clouds: [[5.0, 34, 10, 0], [11.0, 40, -12, 6]]},                                       // roll-through reversal (horizon swings across), under the tail
  pleiad:   {y: 0, hdg: 0, bank0: 40,  pitch0: 0,   roll: [[0.60, 8.60, -40]],                     pitch: [[1.50, 10.00, 5]],
             clouds: [[4.0, 36, 0, 0], [10.0, 40, 8, -4]]},                                         // unwinds to level, float
  globules: {y: 0, hdg: 0, bank0: 0,   pitch0: 0,   roll: [[0.60, 8.20, 34]],                      pitch: [[1.50, 10.60, 10]],
             clouds: [[3.0, 50, 0, 0], [9.0, 56, 0, 0]]},
  arm:      {y: 0, hdg: 0, bank0: -68, pitch0: -8,  roll: [[4.50, 9.00, 40]],                     pitch: [[0.40, 11.00, 34]],
             clouds: [[3.5, 44, 12, 6], [8.0, 44, -14, -4], [12.0, 40, 10, 2]]},                    // steep left bank + pull through the disk, rolls out
  cluster:  {y: 0, hdg: 0, bank0: 72,  pitch0: -12, roll: [[5.50, 7.40, -20]],                    pitch: [[0.40, 10.50, 38]],
             clouds: [[7.0, 34, 0, 0]]},                                                            // the peak: ~72 deg right bank, ~35 deg sweep
  dark:     {y: 0, hdg: 0, bank0: 26,  pitch0: 2,   roll: [[0.70, 7.60, -30]],                     pitch: [[1.20, 10.00, -6]],
             clouds: [[5.0, 60, 0, -6], [11.0, 60, 10, 4]]},
  edge:     {y: 0, hdg: 0, bank0: -4,  pitch0: 0,   roll: [[1.00, 10.00, 8]],                      pitch: [[1.50, 10.00, -3]],
             clouds: [[8.0, 30, 20, 0]]},
};
// 5th-order smoothstep s(u)=6u^5-15u^4+10u^3; rate = (deg/d)*s'(u), s'(0)=s'(1)=0, s''(0)=s''(1)=0
const pulse = (list, t) => { let r = 0; for (const [a, d, deg] of list) { const u = (t - a) / d;
  if (u > 0 && u < 1) r += (deg / d) * (30 * u * u * (1 - u) * (1 - u)); } return r; };
const qmul = (a, b) => [a[0] * b[0] - a[1] * b[1] - a[2] * b[2] - a[3] * b[3], a[0] * b[1] + a[1] * b[0] + a[2] * b[3] - a[3] * b[2],
  a[0] * b[2] - a[1] * b[3] + a[2] * b[0] + a[3] * b[1], a[0] * b[3] + a[1] * b[2] - a[2] * b[1] + a[3] * b[0]];
function qrot(q, v) { const r = qmul(qmul(q, [0, v[0], v[1], v[2]]), [q[0], -q[1], -q[2], -q[3]]); return [r[1], r[2], r[3]]; }
function rates(s, t, S) {   // body rates rad/s [pitch +X, yaw +Y, roll about -Z]; commanded yaw is always 0
  const q = [s[3], s[4], s[5], s[6]], f = qrot(q, [0, 0, -1]), u = qrot(q, [0, 1, 0]), V = s[7];
  const p = pulse(S.roll, t) * D2R, qv = pulse(S.pitch, t) * D2R;
  return {w: [qv, 0, p], n: u[1] + V * qv / G, f, pCmd: p, qCmd: qv, rCmd: 0};
}
function deriv(s, t, S) {   // state [px, py, pz, qw, qx, qy, qz, V]
  const {w, f} = rates(s, t, S), V = s[7], dq = qmul([s[3], s[4], s[5], s[6]], [0, w[0], w[1], -w[2]]);
  return [V * f[0], V * f[1], V * f[2], dq[0] / 2, dq[1] / 2, dq[2] / 2, dq[3] / 2, -G * f[1] - KV * (V - V0)];
}
function qinit(S) {   // heading, then pitch, then bank (same axes as rates(): +X pitch, -Z roll)
  const h = -(S.hdg || 0) * D2R / 2, p = (S.pitch0 || 0) * D2R / 2, r = (S.bank0 || 0) * D2R / 2;
  const qh = [Math.cos(h), 0, Math.sin(h), 0], qp = [Math.cos(p), Math.sin(p), 0, 0], qr = [Math.cos(r), 0, 0, -Math.sin(r)];
  const q = qmul(qmul(qh, qp), qr), l = Math.hypot(q[0], q[1], q[2], q[3]) || 1;
  return q.map((x) => x / l);
}
function simulate(S) {
  const dt = 1 / HZ, n = Math.ceil((DUR + 0.25) * HZ), out = [], q0 = qinit(S);
  let s = [0, S.y, 0, q0[0], q0[1], q0[2], q0[3], V0];
  const add = (a, b, k) => a.map((x, i) => x + b[i] * k);
  for (let i = 0; i <= n; i++) {
    if (i % (HZ / OUT) === 0) out.push(s.slice());
    const t = i * dt, k1 = deriv(s, t, S), k2 = deriv(add(s, k1, dt / 2), t + dt / 2, S), k3 = deriv(add(s, k2, dt / 2), t + dt / 2, S), k4 = deriv(add(s, k3, dt), t + dt, S);
    s = s.map((x, j) => x + dt / 6 * (k1[j] + 2 * k2[j] + 2 * k3[j] + k4[j]));
    const l = Math.hypot(s[3], s[4], s[5], s[6]); for (let j = 3; j < 7; j++) s[j] /= l;
  }
  return out;
}
function poseAt(sim, t) {   // {p, q, V}
  const u = Math.min(Math.max(t * OUT, 0), sim.length - 1.001), i = Math.floor(u), f = u - i, a = sim[i], b = sim[i + 1];
  const s = a.map((x, j) => x + (b[j] - x) * f), l = Math.hypot(s[3], s[4], s[5], s[6]);
  return {p: [s[0], s[1], s[2]], q: [s[3] / l, s[4] / l, s[5] / l, s[6] / l], V: s[7]};
}
// a crossed cloud [t, radius, x, y]: centred on the path at time t, offset x right / y up in the level frame
function cloudAt(sim, c) {
  const P = poseAt(sim, c[0]), f = qrot(P.q, [0, 0, -1]), l = Math.hypot(f[0], f[2]) || 1;
  return [P.p[0] - f[2] / l * c[2], P.p[1] + c[3], P.p[2] + f[0] / l * c[2]];
}
// FLIGHT-END

const TAU = Math.PI * 2, L8 = 8 * BAR;
let R, S, C, fin, mode, t0, card = null, W, H;
const O = {}, FX = {flash: 0, fade: 1, exposure: 1, bloom: 0.55};
const V3 = new THREE.Vector3();

// the Sunrise palette (sRGB hex): dawn colours, rose, apricot, gold, lavender, indigo and a pale morning blue
const ROSE = color(0xff5c93), APR = color(0xff9a5c), GLD = color(0xffc94a), LAV = color(0xb48cff), IND = color(0x5a4ad8),
  PEACH = color(0xffb48a), SKY = color(0x9cc8ff), PINK = color(0xff86c8), WHT = color(0xfff3e6), DEEP = color(0x7a3aa8);

// ---------- helpers for the 3D volumes ----------
const gauss = (i, s) => { const u = Math.max(1e-6, hash(i, s)), w = hash(i, s + 1); return Math.sqrt(-2 * Math.log(u)) * Math.cos(TAU * w); };
const lerp3 = (a, b, u) => [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u];
// still stars in a box (x, y spread grows with depth so the far ones fill the view too)
function starBox(n, seed, z0, z1, wx, wy, grow, tints, cx = 0, cy = 0) {
  const SL = [];
  for (let i = 0; i < n; i++) {
    const z = z0 + (z1 - z0) * hash(i, seed), d = Math.max(0, -z), sx = wx + grow * d, sy = wy + grow * 0.56 * d;
    SL.push({p: [cx + sx * (2 * hash(i, seed + 1) - 1), cy + sy * (2 * hash(i, seed + 2) - 1), z], c: tints[i % tints.length],
      m: 0.3 + 1.4 * Math.pow(hash(i, seed + 3), 2.6), w: 0.6 + 1.2 * Math.pow(hash(i, seed + 4), 3)});
  }
  const st = makeStars3D(SL); st.gl.mesh.renderOrder = 20; return st;
}
// a soft sun-like flare that stays fixed in space (its size is in world units, so it grows as we come nearer)
function fixedFlare(at, o = {}) { const f = makeFlare(1, {streak: o.streak ?? 0.3, rays: o.rays ?? 0.0}); f.position.set(...at); f.renderOrder = o.order ?? 14; return f; }
// the camera's field of view (no zoom: 50 degrees always)
const FOV = 50;

// ---------- the sky: photographic, one per scene, the band and nebulae placed ahead (-z) ----------
function makeSky(seed, o = {}) {
  O.sky = spaceSky(R, {seed, look: "rich", center: [0, 0, -1], pole: o.pole ?? [0, 1, 0.15], brightness: o.brightness ?? 0.85, glare: 1.2, milkyWay: o.milkyWay ?? 1.3,
    nebulae: o.nebulae ?? [], galaxies: o.galaxies ?? 2, ...(o.extra ?? {})});
  S.add(O.sky.object);
}

// ---------- v5: the moving sky, the haze and the near clouds ----------
// a soft cloud texture: many faint blobs inside a round falloff, so a sprite reads as a puff of gas, not a disc
let CLOUD_TEX = null;
function cloudTexture() {
  if (CLOUD_TEX) return CLOUD_TEX;
  const n = 256, c = document.createElement("canvas"); c.width = c.height = n; const g = c.getContext("2d");
  g.globalCompositeOperation = "lighter";
  for (let i = 0; i < 70; i++) {
    const a = hash(i, 3) * TAU, r = Math.pow(hash(i, 4), 0.7) * n * 0.3, x = n / 2 + Math.cos(a) * r, y = n / 2 + Math.sin(a) * r * 0.8, rr = n * (0.07 + 0.16 * hash(i, 5));
    const grd = g.createRadialGradient(x, y, 0, x, y, rr), al = 0.05 + 0.08 * hash(i, 6);
    grd.addColorStop(0, `rgba(255,255,255,${al})`); grd.addColorStop(1, "rgba(255,255,255,0)"); g.fillStyle = grd; g.fillRect(0, 0, n, n);
  }
  g.globalCompositeOperation = "destination-in";                      // a round edge, so no square ever shows
  const m = g.createRadialGradient(n / 2, n / 2, 0, n / 2, n / 2, n / 2); m.addColorStop(0, "rgba(0,0,0,1)"); m.addColorStop(0.55, "rgba(0,0,0,0.7)"); m.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = m; g.fillRect(0, 0, n, n);
  CLOUD_TEX = new THREE.CanvasTexture(c); CLOUD_TEX.colorSpace = THREE.SRGBColorSpace;
  return CLOUD_TEX;
}
// per scene: the sky's slow turn (radians a second: pitch, yaw, roll), the haze's seed, colours and turn rate, and
// the near clouds (palette, how many, ring radii, depth, the flight distance they stream by, their centre)
const ATM = {};
const sc = (c, m) => c.clone().multiplyScalar(m);
const HAZE = 0.5, PUFF = 0.6;   // the whole layer's strength, kept below the sky's own light so space stays dark between the gas
function atmosphere(a) {
  ATM.a = a;
  if (a.haze) {
    const h = new SkyDome(a.haze.seed);
    h.turn(0, 0);                                                     // v10b: the two layers fixed to each other and to the world
    h.mesh.scale.setScalar(1.5);                                      // a 3000-unit box: the camera can move inside it a little
    if (!a.skyTurn && a.puffs) {                                      // how far the haze comes nearer over the scene: <= 250 units
      let m = 1; const T0 = t0;
      for (let i = 0; i <= 40; i++) { const tt = i / 40 * L8, TT = T0 + tt, x = (a.anchor !== undefined ? TT - a.anchor : tt - L8 / 2);
        m = Math.max(m, Math.abs(a.puffs.flight(TT, tt) - a.puffs.flight(TT - x, tt - x))); }
      ATM.lag = Math.min(0.6, 250 / m);
    } else ATM.lag = 0;
    const m = h.mesh.material; m.transparent = true; m.blending = THREE.AdditiveBlending; m.depthTest = false;
    h.u.uStar.value = 0; h.u.uA.value.set(0, 0, 0); h.u.uDust.value = 0.5; h.u.uLo.value = a.haze.lo ?? 0.44; h.u.uHi.value = 0.8;
    h.mesh.renderOrder = a.haze.over ? 50 : -5;
    ATM.haze = h;
  }
  if (O.sky) O.sky.object.traverse((o) => { o.renderOrder = -20; });
  ATM.puffs = [];
  const P = a.puffs;
  if (P) for (let i = 0; i < P.n; i++) {
    const big = i % 3 === 0, mat = new THREE.SpriteMaterial({map: cloudTexture(), color: 0xffffff, blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity: 1, rotation: hash(i, 9) * TAU});
    const sp = new THREE.Sprite(mat); sp.renderOrder = -2;
    const base = {a: hash(i, 11) * TAU, r: P.rad[0] + (P.rad[1] - P.rad[0]) * Math.sqrt(hash(i, 12)), u: hash(i, 13), s: (big ? 2.2 : 1) * P.size * (0.7 + 0.6 * hash(i, 14)),
      c: P.pal[i % P.pal.length].clone().multiplyScalar(0.55 + 0.45 * hash(i, 15)), spin: (hash(i, 16) - 0.5) * 0.08};
    sp.scale.setScalar(base.s); S.add(sp); ATM.puffs.push({sp, base});
  }
}
const _cp = new THREE.Vector3();
// before the scene's frame: the sky's turn, centred on the scene's middle so v4's framing holds there
const turnX = (T, t) => (ATM.a.anchor !== undefined ? T - ATM.a.anchor : t - L8 / 2);
const _q = new THREE.Quaternion(), _eu = new THREE.Euler();
function skyDrift(T, t) {
  const a = ATM.a; if (!a || !O.sky) return;
  // v10b: only the wormhole scene (whose passage drives the camera) still turns its sky; there the haze turns with it
  const x = a.skyTurn ? turnX(T, t) : 0, [rp, ry, rr] = a.turn;
  O.sky.object.rotation.set(rp * x, ry * x, rr * x, "YXZ");
  O.sky.object.updateMatrixWorld(true);
}
// v10b: the scene's slow turn applied to the camera (the inverse of v10's sky turn), so stars, clouds, haze, sky and
// galaxies all turn together; depth only shows in how fast each streams outward with the flight
function camTurn(T, t) {
  const a = ATM.a; if (!a || a.skyTurn) return;
  const x = turnX(T, t), [rp, ry, rr] = a.turn;
  _q.setFromEuler(_eu.set(rp * x, ry * x, rr * x, "YXZ")).invert();
  C.quaternion.premultiply(_q); C.updateMatrixWorld(true);
}
// after it (the camera is placed): the haze follows the camera and turns, the clouds stream by
function atmosUpdate(T, t) {
  const a = ATM.a; if (!a) return;
  camTurn(T, t);
  if (ATM.haze) {
    const h = a.haze, fade = a.hazeGain ? a.hazeGain(t) : 1;
    ATM.haze.follow(C);
    if (a.skyTurn) { ATM.haze.mesh.rotation.copy(O.sky.object.rotation); }   // the wormhole scene: the haze turns with its sky, the same way
    else if (ATM.lag && a.puffs) {                                     // the flight brings the haze's far wall slowly nearer: it opens outward
      const x = turnX(T, t);
      ATM.haze.mesh.position.z += ATM.lag * (a.puffs.flight(T, t) - a.puffs.flight(T - x, t - x));
    }
    ATM.haze.colors(new THREE.Color(0, 0, 0), h.b, h.c, HAZE * h.gain * fade);
    ATM.haze.light(1, V3.set(...(h.l1 ?? [0, 0, -1])), h.l1c ?? h.c, h.l1m ?? 0.25, h.l1p ?? 5);
    ATM.haze.light(2, V3.set(...(h.l2 ?? [0.7, 0.5, -0.4])), h.l2c ?? h.b, h.l2m ?? 0.12, 3);
  }
  const P = a.puffs; if (!P) return;
  const fl = P.flight(T, t), [cx, cy, cz] = P.center ?? [0, 0, 0], g = PUFF * (P.gain ?? 0.1) * (a.hazeGain ? a.hazeGain(t) : 1);
  for (const {sp, base} of ATM.puffs) {
    const z = cz - P.depth + (((base.u * P.depth + fl) % P.depth) + P.depth) % P.depth;   // streams towards the camera with the flight
    const ang = base.a;                                           // v10b: no swirl, the clouds stream straight at us like the stars
    sp.position.set(cx + Math.cos(ang) * base.r, cy + Math.sin(ang) * base.r * (P.squash ?? 0.8), z);
    const d = _cp.copy(sp.position).distanceTo(C.position);
    const f = smoothstep(cz - P.depth, cz - P.depth + 0.25 * P.depth, z) * (1 - smoothstep(cz - 0.3 * P.depth, cz + 8, z)) * smoothstep(base.s * 0.55 + 14, base.s * 0.55 + 60, d);
    sp.material.color.copy(base.c).multiplyScalar(g * f);
    sp.material.rotation = base.spin * T + base.u * TAU;
    sp.visible = f > 0.002;
  }
}

const PUFF_TEX = [];
function puffTex(v) {                                                  // four soft puff textures (lumpy, round-edged)
  if (PUFF_TEX[v]) return PUFF_TEX[v];
  const n = 256, c = document.createElement("canvas"); c.width = c.height = n; const g = c.getContext("2d");
  g.globalCompositeOperation = "lighter";
  for (let i = 0; i < 40; i++) {
    const a = hash(i, 3 + v * 17) * TAU, r = Math.pow(hash(i, 4 + v * 17), 0.75) * n * 0.32, x = n / 2 + Math.cos(a) * r, y = n / 2 + Math.sin(a) * r * (0.7 + 0.2 * v / 3), rr = n * (0.12 + 0.2 * hash(i, 5 + v * 17));
    const grd = g.createRadialGradient(x, y, 0, x, y, rr), al = 0.05 + 0.06 * hash(i, 6 + v * 17);
    grd.addColorStop(0, `rgba(255,255,255,${al})`); grd.addColorStop(1, "rgba(255,255,255,0)"); g.fillStyle = grd; g.fillRect(0, 0, n, n);
  }
  g.globalCompositeOperation = "destination-in";
  const m = g.createRadialGradient(n / 2, n / 2, 0, n / 2, n / 2, n / 2); m.addColorStop(0, "rgba(0,0,0,1)"); m.addColorStop(0.5, "rgba(0,0,0,0.75)"); m.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = m; g.fillRect(0, 0, n, n);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.generateMipmaps = true; t.minFilter = THREE.LinearMipmapLinearFilter;
  return (PUFF_TEX[v] = t);
}
// a volume of still cloud sprites: list of {p: [x, y, z], s: size, c: Color, g: gain}
function makePuffVolume(list, order = 6) {
  const out = [];
  list.forEach((q, i) => {
    const mat = new THREE.SpriteMaterial({map: puffTex(i % 4), color: 0x000000, blending: THREE.AdditiveBlending, depthWrite: false, depthTest: false, transparent: true, rotation: hash(i, 77) * TAU});
    const sp = new THREE.Sprite(mat); sp.position.set(...q.p); sp.scale.setScalar(q.s); sp.renderOrder = order; sp.frustumCulled = false; S.add(sp);
    out.push({sp, q});
  });
  return out;
}
// each frame: a sprite's light by its distance from the camera: gone when the camera is within about its own size,
// full from about twice that, fading out again far away (so nothing pops in or out)
function updatePuffVolume(vol, gain, far) {
  for (const {sp, q} of vol) {
    const d = _cp.copy(sp.position).distanceTo(C.position);
    const f = smoothstep(0.45 * q.s + 10, 1.25 * q.s + 60, d) * smoothstep(far, 0.65 * far, d);
    sp.material.color.copy(q.c).multiplyScalar(q.g * gain * f);
    sp.visible = f > 0.001;
  }
}
// still stars at every depth (points of light, fixed), faded near the camera and far away; no twinkle
function makeStars3D(list) { const gl = new Glow(list.length, {px: 1.5, halo: 1.4, haloGain: 0.45, order: 4}); list.forEach((s, i) => gl.dot(i, ...s.p)); gl.flush(true, false); return {gl, list}; }
function updateStars3D(st, gain, far) {
  st.list.forEach((s, i) => {
    const d = _cp.set(...s.p).distanceTo(C.position);
    const f = smoothstep(6, 40, d) * smoothstep(far, 0.7 * far, d);
    st.gl.col(i, s.c, s.m * gain * f, s.w);
  });
  st.gl.flush(false, true);
}



// ---------- draft 3: the path-aware environment (everything placed relative to the simulated flight) ----------
const SAPH = color(0x3a6bff), ORCH = color(0xd65cff), EMB = color(0xff6a2a), ICE = color(0x8fd8ff), TEAL = color(0x2fd6c0), MAG = color(0xff3fa8);
let sim;
// the horizontal frame of the path at time t (extrapolated straight before 0 / after the end)
function frH(t) {
  const tc = Math.min(Math.max(t, 0), DUR), P = poseAt(sim, tc), f = qrot(P.q, [0, 0, -1]), l = Math.hypot(f[0], f[2]) || 1;
  const fh = [f[0] / l, 0, f[2] / l], k = (t - tc) * V0;
  return {p: [P.p[0] + fh[0] * k, P.p[1], P.p[2] + fh[2] * k], f: fh, r: [-fh[2], 0, fh[0]], u: [0, 1, 0]};
}
// a point d ahead of the camera's place at time t, x to the right, y up (level frame)
const along = (t, d, x = 0, y = 0) => { const F = frH(t); return [0, 1, 2].map((i) => F.p[i] + F.f[i] * d + F.r[i] * x + F.u[i] * y); };
const mixc = (a, b, k) => a.clone().lerp(b, k);
// a gas cloud: soft puffs in a ball of radius r (denser inside), two colours; the camera flies through it
function gasCloud(L, ctr, r, n, seed, cA, cB, g, sz) {   // review D3_2 pt2: a big lit cloud = bright core + 5 lumpy clumps + wisps
  const K = 5, cl = [];
  for (let k = 0; k < K; k++) cl.push([0, 1, 2].map((j) => ctr[j] + r * 0.5 * (2 * hash(k, seed + 11 + j) - 1) * (j === 1 ? 0.5 : 1)));
  for (let i = 0; i < n; i++) {
    const c = cl[i % K], a = hash(i, seed + 1) * TAU, z = 2 * hash(i, seed + 2) - 1, q = Math.sqrt(1 - z * z), rr = r * 0.65 * Math.pow(hash(i, seed), 0.6);
    L.push({p: [c[0] + rr * q * Math.cos(a), c[1] + rr * z * 0.6, c[2] + rr * q * Math.sin(a)], s: sz * (0.6 + 0.8 * hash(i, seed + 3)),
      c: mixc(cA, cB, hash(i, seed + 4)), g: g * (0.5 + hash(i, seed + 5))});
  }
  for (let i = 0; i < n / 3; i++) {   // the bright core
    const a = hash(i, seed + 31) * TAU, z = 2 * hash(i, seed + 32) - 1, q = Math.sqrt(1 - z * z), rr = r * 0.35 * Math.pow(hash(i, seed + 33), 0.7);
    L.push({p: [ctr[0] + rr * q * Math.cos(a), ctr[1] + rr * z * 0.6, ctr[2] + rr * q * Math.sin(a)], s: sz * (0.8 + 0.6 * hash(i, seed + 34)),
      c: mixc(cA, cB, hash(i, seed + 35)), g: g * 1.1});   // review D3_3 pt1: saturated core, capped gain (no white blob)
  }
  for (let i = 0; i < n / 2; i++) {   // wisps: small, visible until ~15 u from the lens, they stream past
    const a = hash(i, seed + 21) * TAU, z = 2 * hash(i, seed + 22) - 1, q = Math.sqrt(1 - z * z), rr = r * Math.pow(hash(i, seed + 23), 0.5);
    L.push({p: [ctr[0] + rr * q * Math.cos(a), ctr[1] + rr * z * 0.5, ctr[2] + rr * q * Math.sin(a)], s: 5 + 7 * hash(i, seed + 24),
      c: mixc(cB, WHT, 0.2), g: g * 1.2});
  }
}
// near stars in a tube around the path: they slide past the lens (parallax that reads the slow glide)
function tubeStars(n, seed, tints, r0, r1) {
  const SL = [];
  for (let i = 0; i < n; i++) {
    const F = frH(-3 + (DUR + 8) * hash(i, seed)), a = hash(i, seed + 1) * TAU, rr = r0 + (r1 - r0) * Math.pow(hash(i, seed + 2), 1.7);
    SL.push({p: [0, 1, 2].map((k) => F.p[k] + (F.r[k] * Math.cos(a) + F.u[k] * Math.sin(a) * 0.8) * rr), c: tints[i % tints.length],
      m: 0.3 + 1.5 * Math.pow(hash(i, seed + 3), 2.6), w: 0.6 + 1.3 * Math.pow(hash(i, seed + 4), 3)});
  }
  return makeStars3D(SL);
}

// ======================= v2: thirteen distinct hero scenes (techniques borrowed from the Sunrise Drive project) =======================
// tableau scenes place Sunrise-style coordinates (camera at the origin looking -z) scaled by K to our 25 u/s, turned to the mean heading;
// path scenes (corridor, pillars) place gas along the real flight path with along().
const XF = {K: 1, th: 0, oy: 0, B: [0, 0, 0]};
function setXF(K, mid = 0.5, oy = 0) {
  const f = qrot(poseAt(sim, DUR * mid).q, [0, 0, -1]);
  XF.K = K; XF.th = -Math.atan2(f[0], -f[2]); XF.oy = oy; XF.B = poseAt(sim, 0).p;
}
const xp = (p) => { const c = Math.cos(XF.th), s = Math.sin(XF.th), K = XF.K;
  return [(p[0] * c + p[2] * s) * K + XF.B[0], (p[1] - XF.oy) * K + XF.B[1], (-p[0] * s + p[2] * c) * K + XF.B[2]]; };
const pushL = (L, q) => L.push({p: xp(q.p), s: q.s * XF.K, c: q.c, g: q.g});
const ps = (SL) => SL.map((q) => ({p: xp(q.p), c: q.c, m: q.m, w: q.w}));
function OGroup() { const g = new THREE.Group(); g.position.set(...XF.B); g.rotation.y = XF.th; g.scale.setScalar(XF.K); S.add(g); return g; }
function rflare(raw, col, m, s, o = {}) { const f = fixedFlare(xp(raw), o); O.flares.push([f, col, m, s * XF.K]); return f; }
function addGal(grp, o, raw, rot, b) {
  const gal = spiralGalaxy(o); gal.object.position.set(raw[0], raw[1] - XF.oy, raw[2]); gal.object.rotation.set(...rot); grp.add(gal.object);
  (O.gl = O.gl || []).push({gal, b}); return gal;
}
function addVol(L, order, gain = 1, far = 4200) { (O.vols = O.vols || []).push({vol: makePuffVolume(L, order), gain, far}); }
function addStars(SL, order, gain = 1, far = 4000) { const st = makeStars3D(SL); st.gl.mesh.renderOrder = order; (O.sts = O.sts || []).push({st, gain, far}); return st; }
// soft dark silhouettes (normal blending, round-masked puffs: no hard edges)
function makeDarkPuffs(list, order = 13) {
  return list.map((q, i) => {
    const mat = new THREE.SpriteMaterial({map: puffTex(i % 4), color: q.c, blending: THREE.NormalBlending, depthWrite: false, depthTest: false, transparent: true, opacity: 0, rotation: hash(i, 79) * TAU});
    const sp = new THREE.Sprite(mat); sp.position.set(...q.p); sp.scale.setScalar(q.s); sp.renderOrder = order; sp.frustumCulled = false; S.add(sp);
    return {sp, q};
  });
}
function updateDarkPuffs(vol, gain, far) {
  for (const {sp, q} of vol) {
    const d = _cp.copy(sp.position).distanceTo(C.position);
    const f = smoothstep(0.45 * q.s + 10, 1.25 * q.s + 60, d) * smoothstep(far, 0.65 * far, d);
    sp.material.opacity = q.o * gain * f; sp.visible = f > 0.001;
  }
}
function addDark(list, order = 13, far = 4200) { (O.darks = O.darks || []).push({vol: makeDarkPuffs(list, order), far}); }
const rawDark = (list) => list.map((q) => ({p: xp(q.p), s: q.s * XF.K, c: q.c, o: q.o}));
const FLARE_VERT = `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;
const RING_FRAG = /* glsl */`
varying vec2 vUv; uniform vec3 uTeal, uAmber, uRed, uCore; uniform float uGain, uSeed;
float h2(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7)) + uSeed) * 43758.5453); }
float vn(vec2 p){ vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(h2(i), h2(i + vec2(1, 0)), f.x), mix(h2(i + vec2(0, 1)), h2(i + vec2(1, 1)), f.x), f.y); }
float fbm(vec2 p){ float s = 0.0, a = 0.5; for (int i = 0; i < 4; i++){ s += a * vn(p); p = p * 2.03 + 7.1; a *= 0.5; } return s; }
void main(){
  vec2 p = vUv * 2.0 - 1.0;
  float ca = cos(0.55), sa = sin(0.55); p = vec2(ca * p.x - sa * p.y, sa * p.x + ca * p.y);
  vec2 q = vec2(p.x, p.y / 0.8);
  float r = length(q), ang = atan(q.y, q.x);
  float n = fbm(q * 3.0 + 4.0), m = fbm(vec2(ang * 3.0, r * 9.0) + 11.0), f = fbm(q * 9.0 + 23.0);
  float w = 0.10 + 0.05 * n;
  float rr = r - 0.04 * (n - 0.5);
  float ring = exp(-pow((rr - 0.5) / w, 2.0)) * (0.3 + 1.1 * m * m + 0.35 * f);
  float inner = smoothstep(0.5, 0.0, r) * (0.10 + 0.16 * n + 0.08 * f);
  float halo = exp(-pow((r - 0.78) / 0.15, 2.0)) * 0.16 * pow(fbm(vec2(ang * 5.0, r * 4.0) + 2.0) * fbm(q * 6.0 + 9.0) * 2.2, 2.0);
  vec3 rc = mix(mix(uTeal, uCore, 0.35), uAmber, smoothstep(0.42, 0.62, rr));
  rc = mix(rc, uRed, smoothstep(0.6, 0.72, rr));
  vec3 c = uTeal * inner + rc * ring + uRed * halo;
  c *= smoothstep(1.0, 0.85, r);
  gl_FragColor = vec4(c * uGain, 1.0);
}`;
const CRIM = color(0xc8304a), EMB_W = color(0xffb08a), BLU = color(0xa8c8ff), IVORY = color(0xffe6c4);
const hz = (seed, b, c, gain, l1, l1c, l2, l2c, lo = 0.44) => ({seed, b, c, gain, lo, l1, l1c, l1m: 0.2, l1p: 5, l2, l2c, l2m: 0.1});

const MODES = {
  // 01 ring (intro): a planetary ring nebula, oval and tipped, in the right two thirds; the title holds still on the left
  ring: {
    sky: 311, tints: [WHT, SKY, LAV, SAPH, WHT], gain: 0.95,
    haze: hz(311, sc(SAPH, 0.035), sc(DEEP, 0.12), 0.45, [0.3, 0.15, -1], ORCH, [-0.6, 0.4, -0.3], SAPH),
    clouds: [[SAPH, ORCH, 0.026], [ORCH, LAV, 0.022]],
    objects(L) {
      setXF(0.36); const OG = OGroup(), C0 = [470, 40, -1650];
      const grp = new THREE.Group(); grp.position.set(...C0); grp.rotation.set(0.5, 0.3, 0); grp.updateMatrixWorld(true);
      const RC = Math.cos(0.55), RS = Math.sin(0.55), at = (x, y, z) => new THREE.Vector3(x, y, z).applyMatrix4(grp.matrixWorld).toArray();
      const TEALb = color(0x3f7dff), PALE = color(0xd6e4ff), AMB = color(0xc860f0).multiplyScalar(0.85), RED = color(0x9b3fa8);
      for (let i = 0; i < 900; i++) {
        const a = hash(i, 301) * TAU, rr = 1 + 0.11 * gauss(i, 302), R = 300, x0 = Math.cos(a) * R * rr, y0 = Math.sin(a) * R * 0.8 * rr, z = 45 * gauss(i, 304);
        const x = RC * x0 + RS * y0, y = -RS * x0 + RC * y0, u = clamp((rr - 0.86) / 0.28), knot = 0.4 + 1.2 * Math.pow(hash(i, 305), 3);
        pushL(L, {p: at(x, y, z), s: 60 + 70 * hash(i, 306), c: mixColor(mixColor(PALE, TEALb, 0.4), AMB, smoothstep(0.25, 0.75, u)), g: 0.035 * knot});
      }
      for (let i = 0; i < 220; i++) { const a = hash(i, 311) * TAU, r = 250 * Math.sqrt(hash(i, 312));
        pushL(L, {p: at(Math.cos(a) * r, Math.sin(a) * r * 0.8, 60 * gauss(i, 313)), s: 120 + 90 * hash(i, 314), c: TEALb.clone(), g: 0.012 + 0.012 * hash(i, 315)}); }
      for (let i = 0; i < 420; i++) { const zz = 2 * hash(i, 321) - 1, q = Math.sqrt(1 - zz * zz), a = hash(i, 322) * TAU, r = 420 + 700 * Math.pow(hash(i, 323), 1.4);
        pushL(L, {p: at(Math.cos(a) * q * r, Math.sin(a) * q * r * 0.85, zz * r), s: 90 + 140 * hash(i, 324), c: mixColor(RED, AMB, 0.3 * hash(i, 325)), g: (0.018 + 0.022 * hash(i, 326)) * (1 - 0.5 * clamp((r - 420) / 700))}); }
      const rmat = new THREE.ShaderMaterial({vertexShader: FLARE_VERT, fragmentShader: RING_FRAG, transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
        uniforms: {uTeal: {value: TEALb.clone().multiplyScalar(0.9)}, uAmber: {value: AMB.clone().multiplyScalar(0.95)}, uRed: {value: RED.clone().multiplyScalar(0.7)}, uCore: {value: color(0xeaf2ff)}, uGain: {value: 0.3}, uSeed: {value: 3.7}}});
      const plane = new THREE.Mesh(new THREE.PlaneGeometry(1200, 1200), rmat); plane.renderOrder = 10; plane.frustumCulled = false; grp.add(plane); OG.add(grp);
      rflare(C0, mixc(SKY, WHT, 0.5), 1.0, 60, {streak: 0.35});
      O.st2 = starBox(1800, 331, 30, -1700, 40, 25, 0.4, [WHT, ICE, SKY, LAV, WHT]);
    },
  },
  // 02 nova: a supernova remnant bubble of teal and lavender filaments, copper on the blast side, two pale jets
  nova: {
    sky: 421, tints: [WHT, TEAL, APR, ICE, WHT], gain: 1.0,
    haze: hz(421, sc(TEAL, 0.03), sc(DEEP, 0.12), 0.5, [0.17, 0.03, -1], EMB, [-0.6, 0.3, -0.5], TEAL),
    clouds: [[TEAL, ICE, 0.02], [EMB, APR, 0.014]],
    objects(L) {
      setXF(0.37); const NOVA = [330, 70, -1950], NR = 430;
      const B = new THREE.Vector3(0.55, -0.45, 0.7).normalize(), J = new THREE.Vector3(-0.35, 0.86, 0.36).normalize(), v = new THREE.Vector3(), ax = new THREE.Vector3(), q = new THREE.Vector3();
      const at = (d, r) => [NOVA[0] + d.x * r, NOVA[1] + d.y * r, NOVA[2] + d.z * r];
      for (let f = 0; f < 70; f++) {
        ax.set(gauss(f, 501), gauss(f, 503), gauss(f, 505)).normalize();
        const u = new THREE.Vector3(0, 1, 0).cross(ax).normalize(), w = ax.clone().cross(u), a0 = hash(f, 507) * TAU, span = 0.5 + 1.1 * hash(f, 508), rr = 1 + 0.07 * gauss(f, 509), n = 18 + Math.floor(20 * span);
        for (let j = 0; j < n; j++) {
          const a = a0 + span * j / n, wob = 0.05 * Math.sin(a * 7 + f) + 0.03 * gauss(f * 97 + j, 511);
          v.copy(u).multiplyScalar(Math.cos(a)).addScaledVector(w, Math.sin(a)).addScaledVector(ax, wob).normalize();
          const side = 0.5 + 0.5 * v.dot(B), r = NR * rr * (1 + 0.09 * side) * (1 + 0.03 * gauss(f * 131 + j, 513));
          const c = side > 0.62 ? mixColor(APR, GLD, (side - 0.62) / 0.38) : mixColor(LAV, TEAL, side / 0.62);
          pushL(L, {p: at(v, r), s: 34 + 50 * hash(f * 211 + j, 515), c, g: 0.05 * (0.6 + 0.8 * Math.pow(hash(f * 223 + j, 517), 2))});
        }
      }
      for (let i = 0; i < 700; i++) { v.set(gauss(i, 521), gauss(i, 523), gauss(i, 525)).normalize(); const side = 0.5 + 0.5 * v.dot(B), r = NR * (0.9 + 0.16 * hash(i, 527));
        pushL(L, {p: at(v, r), s: 90 + 90 * hash(i, 528), c: mixColor(mixColor(DEEP, TEAL, 0.6), APR, side * side), g: 0.014 + 0.012 * hash(i, 529)}); }
      for (let i = 0; i < 160; i++) { v.set(gauss(i, 531), gauss(i, 533), gauss(i, 535)).normalize();
        pushL(L, {p: at(v, NR * 0.75 * Math.cbrt(hash(i, 537))), s: 140 + 80 * hash(i, 538), c: mixColor(LAV, SKY, 0.3), g: 0.008}); }
      for (let s = -1; s <= 1; s += 2) for (let i = 0; i < 90; i++) { const x = hash(i, 541 + s), r = NR * (0.7 + 1.5 * x);
        q.copy(J).multiplyScalar(s).add(v.set(gauss(i, 543 + s), gauss(i, 545 + s), gauss(i, 547 + s)).multiplyScalar(0.06 + 0.1 * x)).normalize();
        pushL(L, {p: at(q, r), s: 40 + 60 * x, c: mixColor(PINK, SKY, x), g: 0.03 * (1 - 0.6 * x)}); }
      for (let i = 0; i < 380; i++) { v.set(gauss(i, 551), gauss(i, 553), gauss(i, 555)).normalize(); const r = NR * (1.3 + 2.4 * Math.pow(hash(i, 557), 1.3));
        pushL(L, {p: at(v, r), s: 100 + 150 * hash(i, 558), c: mixColor(TEAL, APR, hash(i, 559)), g: (0.012 + 0.016 * hash(i, 560)) * (1.2 - 0.25 * r / NR)}); }
      rflare([NOVA[0] - 30, NOVA[1] + 20, NOVA[2] + 10], mixc(SKY, WHT, 0.6), 1.2, 46, {streak: 0.25});
      O.st2 = starBox(1800, 601, 30, -1700, 50, 30, 0.45, [WHT, GLD, PINK, SKY, WHT]);
    },
  },
  // 03 corridor: a winding valley of gas, magenta in shadow on the left, teal-lit on the right, a young cluster far ahead (path scene)
  corridor: {
    sky: 517, tints: [WHT, TEAL, MAG, ORCH, WHT], gain: 1.0,
    haze: hz(517, sc(MAG, 0.03), sc(TEAL, 0.09), 0.5, [0.01, 0.04, -1], TEAL, [-0.6, 0.2, -0.5], MAG),
    clouds: [[MAG, ORCH, 0.018], [TEAL, ICE, 0.016]],
    objects(L) {
      const K = 0.28;
      // v2b: the walls are discrete billowing clumps with dark gaps between them (structure), lit rims, plus sparse floor/ceiling clumps
      for (let side = -1; side <= 1; side += 2) for (let k = 0; k < 46; k++) {
        const t = -1.5 + k * 1.15 + 0.6 * hash(k, 701 + side), d = t * V0, off = 62 + 20 * Math.sin(d * 0.02 + (side < 0 ? 0 : 1.7)) + 34 * Math.pow(hash(k, 702 + side), 1.4), yc = -26 + 52 * hash(k, 703 + side), rc = 13 + 12 * hash(k, 704 + side);
        const lit = clamp(0.35 + 0.65 * hash(k, 705 + side)) * (side < 0 ? 0.55 : 1);
        for (let i = 0; i < 30; i++) { const kk = k * 53 + i + (side > 0 ? 7000 : 0), rr = rc * Math.cbrt(hash(kk, 706)), rim = hash(kk, 707);
          const c = side < 0 ? mixc(mixc(DEEP, MAG, 0.55), mixc(PINK, WHT, 0.25), lit * rim) : mixc(mixc(TEAL, ICE, 0.45), mixc(SKY, WHT, 0.3), lit * rim);
          L.push({p: along(t + 0.4 * gauss(kk, 708) * rc / V0, 0, side * (off + 0.8 * rr * gauss(kk, 709)), yc + rr * 0.8 * gauss(kk, 710)), s: 11 + 20 * hash(kk, 711), c, g: 0.1 * (0.45 + 0.8 * rim) * (0.5 + 0.5 * lit)}); }
      }
      for (let k = 0; k < 30; k++) { const t = -1 + k * 1.7 + hash(k, 721), up = k % 2 ? 1 : -1, yc = up * (48 + 22 * hash(k, 722)), xc = 40 * (2 * hash(k, 723) - 1);
        for (let i = 0; i < 14; i++) { const kk = k * 31 + i; L.push({p: along(t, 0, xc + 16 * gauss(kk, 724), yc + 8 * gauss(kk, 725)), s: 18 + 22 * hash(kk, 726), c: mixc(DEEP, up > 0 ? ORCH : TEAL, 0.5 + 0.4 * hash(kk, 727)), g: 0.035}); } }
      for (let i = 0; i < 160; i++) { const t = -1 + 45 * hash(i, 711);
        L.push({p: along(t, 0, 70 * gauss(i, 712) * 0.5, 45 * gauss(i, 714) * 0.5 - 15), s: (160 + 160 * hash(i, 716)) * K, c: mixc(PEACH, LAV, hash(i, 717)), g: 0.011}); }
      const ce = along(52, 0, 18, 28);
      for (let i = 0; i < 140; i++) L.push({p: [ce[0] + 60 * gauss(i, 721), ce[1] + 40 * gauss(i, 723), ce[2] + 60 * gauss(i, 725)], s: (180 + 240 * hash(i, 727)) * K * 1.6, c: mixc(SKY, LAV, 0.3 * hash(i, 728)), g: 0.014});
      for (let i = 0; i < 28; i++) { const f = fixedFlare([ce[0] + 40 * gauss(i, 731), ce[1] + 26 * gauss(i, 733), ce[2] + 40 * gauss(i, 735)]);
        O.flares.push([f, i % 5 === 0 ? GLD : mixc(SKY, WHT, hash(i, 738)), 0.6 * (0.4 + 1.2 * Math.pow(hash(i, 737), 3)), 16]); }
      O.st2 = starBox(1800, 741, 30, -1500, 40, 30, 0.5, [WHT, PINK, GLD, SKY, WHT]);
    },
  },
  // 04 above (breakdown): high over a great spiral lying below, its core rising ahead; thin lavender veils drift by
  above: {
    sky: 181, tints: [WHT, LAV, SKY, PEACH, WHT], gain: 0.9,
    haze: hz(181, sc(IND, 0.04), sc(LAV, 0.1), 0.4, [0, -0.3, -1], PEACH, [0.5, 0.3, -0.5], LAV, 0.46),
    clouds: [[LAV, PEACH, 0.02]],
    objects(L) {
      setXF(0.43); const OG = OGroup(), G0 = [-80, -430, -1550];
      addGal(OG, {seed: 29, radius: 2300, arms: 2, wind: 2.4, brightness: 0.12, color: 2.0, bulge: 0.15, dust: 0.25, thickness: 1.8, stars: 260000, clouds: 2600}, G0, [0.06, 0.4, -0.05], 0.14);
      rflare([G0[0], G0[1] + 20, G0[2]], mixc(GLD, WHT, 0.4), 0.9, 140 * 1.0, {streak: 0.2});
      for (let i = 0; i < 300; i++) pushL(L, {p: [900 * (2 * hash(i, 902) - 1), -60 + 380 * hash(i, 903), 300 - 3000 * hash(i, 901)], s: 180 + 220 * hash(i, 904), c: mixc(LAV, mixc(ROSE, PEACH, 0.5), hash(i, 905) * 0.6), g: 0.012 + 0.008 * hash(i, 906)});
      for (let i = 0; i < 200; i++) { const a = hash(i, 911) * TAU, r = 300 + 1300 * Math.sqrt(hash(i, 912));
        pushL(L, {p: [G0[0] + Math.cos(a) * r, G0[1] + 30 + 40 * gauss(i, 913), G0[2] + Math.sin(a) * r], s: 150 + 150 * hash(i, 914), c: mixc(ROSE, LAV, hash(i, 915)), g: 0.01}); }
      O.st2 = starBox(1500, 921, 30, -1500, 40, 25, 0.4, [WHT, GLD, LAV, SKY]);
    },
  },
  // 05 globular (build): a dense ball of tens of thousands of stars grows ahead in a dark void; no gas; long straight cruise
  globular: {
    sky: 611, tints: [WHT, GLD, APR, SKY, WHT], band: 0, gain: 0.9,
    haze: hz(611, sc(IND, 0.012), sc(DEEP, 0.04), 0.18, [0.1, 0.1, -1], GLD, [-0.5, 0.2, -0.6], IND, 0.5),
    clouds: [],
    objects(L) {
      setXF(1); const C0 = [160, -40, -950], RCOR = 36, RMAX = 330, SL = [];
      for (let i = 0; i < 20000; i++) {
        const v = new THREE.Vector3(gauss(i, 801), gauss(i, 803), gauss(i, 805)).normalize(), u = hash(i, 807), r = RCOR * Math.tan(u * Math.atan(RMAX / RCOR)), inner = 1 - clamp(r / 200), b = Math.pow(hash(i, 809), 3.4);
        const c = hash(i, 811) < 0.04 ? APR : mixc(mixc(WHT, SKY, 0.3 * hash(i, 812)), GLD, 0.55 * inner * hash(i, 813));
        SL.push({p: [C0[0] + r * v.x, C0[1] + r * v.y * 0.92, C0[2] + r * v.z], c, m: 0.12 + 0.75 * b, w: 0.5 + 0.7 * b});
      }
      addStars(SL, 20, 1, 4000);
      for (let i = 0; i < 90; i++) { const v = new THREE.Vector3(gauss(i, 821), gauss(i, 823), gauss(i, 825)); const r = 90 * Math.pow(hash(i, 827), 1.2);
        L.push({p: [C0[0] + r * v.x * 0.5, C0[1] + r * v.y * 0.5, C0[2] + r * v.z * 0.5], s: 70 + 100 * hash(i, 828), c: mixc(GLD, WHT, 0.35 * hash(i, 829)), g: 0.03}); }
      for (let i = 0; i < 50; i++) { const v = new THREE.Vector3(gauss(i, 831), gauss(i, 833), gauss(i, 835)); const r = 200 * Math.pow(hash(i, 837), 0.8);
        L.push({p: [C0[0] + r * v.x, C0[1] + r * v.y, C0[2] + r * v.z], s: 200 + 160 * hash(i, 838), c: mixc(SKY, GLD, 0.4), g: 0.009}); }
      rflare(C0, mixc(GLD, WHT, 0.5), 0.8, 45, {streak: 0.1});
      O.st2 = starBox(2200, 841, 30, -2200, 40, 30, 0.45, [WHT, GLD, SKY, APR, WHT]);
    },
  },
  // 06 pillars (drop): tall columns of gas, indigo and rose, tips burning gold where young stars break out (path scene)
  pillars: {
    sky: 203, tints: [WHT, GLD, PINK, IND, WHT], gain: 1.1,
    haze: hz(203, sc(IND, 0.04), sc(ROSE, 0.08), 0.45, [0.1, 0.35, -1], GLD, [-0.5, -0.3, -0.6], IND, 0.42),
    clouds: [[IND, ROSE, 0.018], [ROSE, GLD, 0.016]],
    objects(L) {
      const NC = 11;
      for (let k = 0; k < NC; k++) {
        const t = 3.0 + k * 2.1 + 0.8 * hash(k, 1101), side = k % 2 ? 1 : -1, ox = side * (46 + 70 * hash(k, 1102)), top = 14 + 62 * hash(k, 1103), bottom = -150, w = 19 + 8 * hash(k, 1104), lean = 0.2 * (hash(k, 1105) - 0.5), h = top - bottom;
        for (let i = 0; i < 190; i++) {
          const kk = k * 977 + i, u = Math.pow(hash(kk, 1111), 0.75), y = bottom + h * u, wid = w * (1.25 - 0.55 * u) * (0.8 + 0.4 * hash(kk, 1117)), tip = smoothstep(0.84, 1.0, u), edge = hash(kk, 1118);
          L.push({p: along(t, wid * 0.9 * gauss(kk, 1114), ox + lean * (y - bottom) + wid * 0.9 * gauss(kk, 1112), y), s: (26 + 22 * hash(kk, 1116)) * (1.2 - 0.45 * u),
            c: mixc(mixc(IND, ROSE, 0.2 + 0.6 * u), GLD, tip), g: (0.045 + 0.05 * tip) * (0.6 + 0.6 * edge)});
        }
        const tp = along(t, 0, ox + lean * h, top + 4); const f = fixedFlare(tp); O.flares.push([f, mixc(GLD, WHT, 0.55), 1.1 * (0.6 + 0.6 * hash(k, 1127)), 24]);
      }
      for (let i = 0; i < 200; i++) { const t = -3 + 30 * hash(i, 1131);
        L.push({p: along(t, 0, 150 * (2 * hash(i, 1132) - 1), -83 + 133 * hash(i, 1133)), s: (180 + 180 * hash(i, 1134)) * 0.167, c: mixc(DEEP, ROSE, hash(i, 1135)), g: 0.006}); }
      O.st2 = starBox(1800, 1141, 30, -1500, 40, 30, 0.5, [WHT, GLD, PINK, SKY, WHT]);
    },
  },
  // 07 pair: two galaxies passing close, joined by a bridge, a tidal tail arcing out towards us
  pair: {
    sky: 211, tints: [WHT, SKY, GLD, LAV, WHT], gain: 1.05,
    haze: hz(211, sc(IND, 0.05), sc(LAV, 0.12), 0.5, [0.02, -0.02, -1], PEACH, [-0.5, 0.3, -0.5], IND),
    clouds: [[LAV, SKY, 0.026], [ROSE, PEACH, 0.022]],
    objects(L) {
      setXF(0.2); const OG = OGroup(), A = [-520, 160, -3300], Bq = [600, -220, -3800];
      addGal(OG, {seed: 37, radius: 850, arms: 2, wind: 2.4, brightness: 0.2, color: 1.8, bulge: 0.22, dust: 0.25, thickness: 1.5, stars: 160000, clouds: 2400}, A, [1.05, 0.3, 0.35], 0.22);
      addGal(OG, {seed: 43, radius: 620, arms: 2, wind: 2.9, brightness: 0.2, color: 1.8, bulge: 0.2, dust: 0.25, thickness: 1.4, stars: 110000, clouds: 1800}, Bq, [0.45, -0.6, -0.9], 0.22);
      rflare(A, mixc(GLD, WHT, 0.4), 0.8, 130, {streak: 0.2}); rflare(Bq, mixc(PEACH, WHT, 0.4), 0.7, 110, {streak: 0.2});
      const SL = [], bridge = (u) => { const p = lerp3(A, Bq, u); p[1] += 260 * Math.sin(Math.PI * u); p[2] += 300 * Math.sin(Math.PI * u); return p; };
      const tail = (u) => [A[0] - 300 * Math.sin(Math.PI * u * 0.8) + 500 * u, A[1] + 420 * u, A[2] + 2900 * u];
      for (let i = 0; i < 900; i++) { const isTail = i % 3 !== 0, u = hash(i, 1201), c = isTail ? tail(u) : bridge(u), w = isTail ? 60 + 160 * u : 70;
        SL.push({p: [c[0] + w * gauss(i, 1202), c[1] + w * 0.6 * gauss(i, 1204), c[2] + w * gauss(i, 1206)], c: [WHT, SKY, GLD, PINK][i % 4], m: 0.25 + 1.0 * Math.pow(hash(i, 1208), 2.4), w: 0.6 + 0.9 * Math.pow(hash(i, 1209), 3)});
        if (i % 2 === 0) pushL(L, {p: [c[0] + w * 1.2 * gauss(i, 1211), c[1] + w * 0.7 * gauss(i, 1213), c[2] + w * 1.2 * gauss(i, 1215)], s: 90 + 120 * hash(i, 1217) * (isTail ? 1 + u : 1), c: mixc(LAV, isTail ? PEACH : ROSE, hash(i, 1218)), g: 0.016 * (isTail ? 1.1 - 0.5 * u : 1)}); }
      addStars(ps(SL), 20, 1.2, 4600);
      for (let i = 0; i < 260; i++) pushL(L, {p: [1000 * (2 * hash(i, 1222) - 1), -450 + 800 * hash(i, 1223), 150 - 3000 * hash(i, 1221)], s: 160 + 160 * hash(i, 1224), c: mixc(DEEP, IND, hash(i, 1225)), g: 0.012});
      O.st2 = starBox(1800, 1231, 30, -1500, 40, 30, 0.5, [WHT, GLD, PINK, SKY]);
    },
  },
  // 08 pleiad (breakdown 2): inside a young open cluster, twelve bright blue-white stars with round halos at many depths
  pleiad: {
    sky: 317, tints: [WHT, SKY, ICE, LAV, WHT], gain: 0.95,
    haze: hz(317, sc(IND, 0.02), sc(SKY, 0.05), 0.3, [0.05, 0.02, -1], SKY, [-0.6, 0.4, -0.5], LAV),
    clouds: [[SKY, ICE, 0.026], [LAV, SKY, 0.02]],
    objects(L) {
      setXF(0.625); const PS = [[-120, 40, -260, 60], [170, -60, -420, 52], [-320, 140, -650, 66], [380, 110, -880, 70], [-90, -190, -1050, 58], [250, 230, -1300, 64], [-480, -80, -1550, 72], [60, 70, -1800, 76], [460, -210, -2050, 70], [-260, 260, -2300, 74], [300, 20, -2600, 80], [-600, 180, -2900, 78]];
      const BLU1 = color(0x8fb6ff), BLU2 = color(0xc8dcff), HALO = color(0xb8d2ff), H = [];
      PS.forEach((s, j) => {
        rflare(s.slice(0, 3), mixc(color(0xcfe0ff), WHT, 0.35), 1.9, s[3] * 1.3, {streak: 0, rays: 0});
        [[3, 0.05], [5.5, 0.024], [9, 0.011]].forEach(([k, g]) => { const q = {p: xp(s.slice(0, 3)), s: k * s[3] * XF.K, c: HALO, g}; H.push(q); });
        for (let i = 0; i < 60; i++) { const r = 50 + 170 * hash(i, 401 + j), q = (r - 50) / 170;
          pushL(L, {p: [s[0] + 1.2 * r * gauss(i, 403 + j), s[1] + 0.6 * r * gauss(i, 405 + j), s[2] + r * gauss(i, 407 + j)], s: 80 + 140 * hash(i, 409 + j), c: mixc(BLU2, BLU1, q), g: 0.012 * (1 - 0.75 * q)}); }
      });
      addVol(H, 13, 1, 4200);
      for (let i = 0; i < 300; i++) pushL(L, {p: [900 * (2 * hash(i, 421) - 1), 500 * (2 * hash(i, 422) - 1), 100 - 3000 * hash(i, 423)], s: 140 + 200 * hash(i, 424), c: mixc(BLU1, IND, 0.3 + 0.5 * hash(i, 425)), g: 0.004});
      for (let i = 0; i < 90; i++) pushL(L, {p: [2400 * (2 * hash(i, 431) - 1), 1300 * (2 * hash(i, 432) - 1), -2600 - 1200 * hash(i, 433)], s: 500 + 400 * hash(i, 434), c: LAV, g: 0.008});
      O.st2 = starBox(2200, 441, 30, -1700, 40, 30, 0.45, [WHT, SKY, color(0xcfe0ff), WHT, LAV]);
    },
  },
  // 09 globules (build 2): soft dark Bok globules at many depths against a crimson emission wall with a glowing ionisation front
  globules: {
    sky: 331, tints: [WHT, PEACH, GLD, EMB, WHT], band: 0, gain: 1.0,
    haze: hz(331, sc(DEEP, 0.05), sc(CRIM, 0.1), 0.55, [0.1, 0.05, -1], EMB, [-0.5, 0.2, -0.5], DEEP, 0.42),
    clouds: [[EMB, ROSE, 0.018], [APR, EMB, 0.014]],
    objects(L) {
      setXF(0.2); const DUSK = color(0x1a0a0e), SILH = color(0x140608), W = [], RIM = [], D = [];
      for (let i = 0; i < 760; i++) { const x = 2600 * (2 * hash(i, 501) - 1), y = 1500 * (2 * hash(i, 502) - 1), e = clamp(0.5 + (x / 2600 + y / 1500) * 0.35 + 0.25 * gauss(i, 503), 0, 1), ridge = Math.pow(0.5 + 0.5 * Math.sin(x / 430 + 2 * Math.sin(y / 380 + x / 1100)), 2);
        pushL(W, {p: [x, y, -3500 - 1000 * hash(i, 504)], s: 260 + 300 * hash(i, 505), c: mixColor(CRIM, EMB, clamp(e * e + 0.3 * ridge, 0, 1)), g: 0.012 + 0.022 * ridge}); }
      for (let i = 0; i < 320; i++) { const u = 2 * hash(i, 506) - 1, brk = Math.pow(0.5 + 0.5 * Math.sin(5.3 * u + 1.7 * Math.sin(2.1 * u)), 1.5);
        pushL(W, {p: [2600 * u, 200 - 300 * u + 220 * Math.sin(3 * u) + 230 * Math.abs(gauss(i, 507)) * (hash(i, 511) < 0.5 ? -0.5 : 1), -3400 - 300 * hash(i, 508)], s: 200 + 280 * hash(i, 509), c: mixColor(mixColor(EMB, PINK, 0.35), EMB_W, 0.5 * hash(i, 510)), g: 0.05 * (0.35 + 0.65 * brk)}); }
      for (let j = 0; j < 14; j++) {
        const side = j % 2 ? 1 : -1, sz = 240 + 300 * hash(j, 511), cx = side * (220 + 560 * Math.pow(hash(j, 512), 1.2)), near = hash(j, 530) < 0.5, cy = near ? 120 + 260 * (2 * hash(j, 513) - 1) : 380 * (2 * hash(j, 513) - 1), cz = -450 - 2700 * (j + 0.5 * hash(j, 514)) / 14;
        for (let i = 0; i < 16; i++) { const k = j * 31 + i, rr = hash(k, 519);
          D.push({p: [cx + 0.6 * sz * rr * gauss(k, 515), cy + 0.5 * sz * rr * gauss(k, 516), cz + 0.3 * sz * gauss(k, 517)], s: sz * (0.6 + 0.6 * hash(k, 518)), c: near ? mixColor(SILH, DUSK, 0.4 + 0.6 * rr) : mixColor(DUSK, sc(CRIM, 0.3), rr), o: near ? 0.7 * (1 - 0.5 * rr) : 0.55 * (1 - 0.5 * rr)}); }
        for (let i = 0; i < 6; i++) { const k = j * 31 + i, a = 0.8 + 1.2 * (hash(k, 521) - 0.5);
          pushL(RIM, {p: [cx + 0.55 * sz * Math.cos(a), cy + 0.55 * sz * Math.sin(a), cz - 10], s: 0.5 * sz * (0.8 + 0.4 * hash(k, 522)), c: mixColor(EMB, EMB_W, 0.4), g: near ? 0.026 : 0.016}); }
      }
      O.vols = O.vols || []; O.vols.push({vol: makePuffVolume(W, 11), gain: 1, far: 6500}); addVol(RIM, 14, 1, 3600); addDark(rawDark(D), 13, 3600);
      O.st2 = starBox(1800, 521, 30, -1500, 40, 30, 0.5, [WHT, PEACH, GLD, WHT]); O.st2.gl.mesh.renderOrder = 10;
      [[-500, 260, -3400], [620, -150, -3450]].forEach((p) => rflare(p, mixc(EMB_W, WHT, 0.5), 0.3, 160, {streak: 0, rays: 0}));
    },
  },
  // 10 arm (drop 3a): inside a spiral's disk, along an arm: a thick star volume all round, pink HII knots, blue cluster knots, brown dust lanes
  arm: {
    sky: 341, tints: [WHT, GLD, PEACH, ROSE, WHT], gain: 1.0,
    haze: hz(341, sc(IND, 0.05), sc(PEACH, 0.09), 0.5, [-0.25, -0.07, -1], GLD, [0.5, 0.3, -0.6], LAV),
    clouds: [[ROSE, PINK, 0.026], [LAV, SKY, 0.022]],
    objects(L) {
      setXF(0.14); const DUST = color(0x2a1810), Kn = [], G = [], D = [], SL = [], BULGE = [-2600, -700, -9500], zOf = (h) => 150 - 6200 * h;
      for (let j = 0; j < 90; j++) { const side = j % 2 ? 1 : -1, r = 70 + 110 * hash(j, 801), cx = side * (160 + 1100 * Math.pow(hash(j, 802), 1.3)), cy = 260 * gauss(j, 803), cz = zOf(hash(j, 804));
        for (let i = 0; i < 9; i++) { const k = j * 17 + i; pushL(Kn, {p: [cx + r * gauss(k, 805), cy + 0.7 * r * gauss(k, 806), cz + r * gauss(k, 807)], s: r * (0.7 + 0.8 * hash(k, 808)), c: mixColor(ROSE, PINK, hash(k, 809)), g: 0.024}); }
        for (let i = 0; i < 14; i++) { const k = j * 17 + i; SL.push({p: [cx + 1.3 * r * gauss(k, 811), cy + r * gauss(k, 812), cz + 1.3 * r * gauss(k, 813)], c: [BLU, WHT][i % 2], m: 0.6 + 0.8 * hash(k, 814), w: 0.9}); } }
      for (let j = 0; j < 70; j++) { const side = j % 2 ? -1 : 1, cx = side * (140 + 1300 * hash(j, 821)), cy = 280 * gauss(j, 822), cz = zOf(hash(j, 823));
        for (let i = 0; i < 26; i++) SL.push({p: [cx + 55 * gauss(j * 31 + i, 824), cy + 45 * gauss(j * 31 + i, 825), cz + 55 * gauss(j * 31 + i, 826)], c: [BLU, SKY, WHT][i % 3], m: 0.5 + 0.9 * hash(j * 31 + i, 827), w: 0.8});
        pushL(Kn, {p: [cx, cy, cz], s: 150, c: BLU, g: 0.016}); }
      for (let i = 0; i < 9000; i++) SL.push({p: [2400 * (2 * hash(i, 831) - 1), 300 * gauss(i, 832), zOf(hash(i, 833))], c: [WHT, GLD, PEACH, WHT, SKY][i % 5], m: 0.3 + 1.1 * Math.pow(hash(i, 834), 2.4), w: 0.6 + 1.0 * Math.pow(hash(i, 835), 3)});
      for (let i = 0; i < 700; i++) pushL(G, {p: [2600 * (2 * hash(i, 841) - 1), 220 * gauss(i, 842), zOf(hash(i, 843)) - 1500 * hash(i, 844)], s: 280 + 320 * hash(i, 845), c: mixColor(PEACH, GLD, hash(i, 846)), g: 0.011});
      for (let i = 0; i < 70; i++) pushL(G, {p: [BULGE[0] + 900 * gauss(i, 851), BULGE[1] + 500 * gauss(i, 852), BULGE[2] + 900 * gauss(i, 853)], s: 900 + 900 * hash(i, 854), c: mixColor(GLD, PEACH, hash(i, 855)), g: 0.016});
      for (let i = 0; i < 360; i++) { const up = i % 2 ? 1 : -1; D.push({p: [2600 * (2 * hash(i, 861) - 1), up * (320 + 90 * gauss(i, 862)), zOf(hash(i, 863))], s: 320 + 320 * hash(i, 864), c: mixColor(DUST, sc(PEACH, 0.2), hash(i, 865)), o: 0.32}); }
      addVol(Kn, 12, 1, 4800); addVol(G, 11, 1, 14000); addDark(rawDark(D), 13, 4800); addStars(ps(SL), 20, 1, 4600);
      rflare(BULGE, mixc(GLD, WHT, 0.3), 0.08, 600, {streak: 0, rays: 0});
      O.st2 = starBox(1200, 871, 30, -1500, 40, 30, 0.5, [WHT, GLD, PEACH]);
    },
  },
  // 11 cluster (drop 3b): the fullest frame: eighteen spirals of several sizes and tilts, six soft ellipticals, a dense star field
  cluster: {
    sky: 349, tints: [WHT, GLD, SKY, PEACH, WHT], gain: 1.0,
    haze: hz(349, sc(IND, 0.05), sc(LAV, 0.1), 0.5, [0.05, 0.05, -1], PEACH, [-0.5, 0.3, -0.5], IND),
    clouds: [[LAV, PEACH, 0.022]],
    objects(L) {
      setXF(1.8); const OG = OGroup(), SL = [], E = [], NS = 18;
      const GS = Array.from({length: NS}, (_, j) => { const near = j % 4 === 1, side = j % 2 ? 1 : -1, r = near ? 440 + 180 * hash(j, 901) : 160 + 200 * hash(j, 902), c = j === 5 ? 0.6 : j === 9 ? 0.35 : 1;
        return [0.5 * c * side * (r * 0.8 + 220 + 500 * hash(j, 903)), c * 480 * (2 * hash(j, 904) - 1), -700 - 440 * j - 150 * hash(j, 905), r, 51 + 2 * j, 0.3 + 1.1 * hash(j, 906), 1.2 * (hash(j, 907) - 0.5), 2 * (hash(j, 908) - 0.5), near]; });
      GS.forEach((g, j) => addGal(OG, {seed: g[4], radius: g[3], arms: 2, wind: 2.1 + 0.4 * (j % 3), brightness: g[8] ? 0.2 : 0.22, color: 1.7, bulge: 0.18, dust: 0.22, thickness: 1.4, stars: g[8] ? 70000 : 24000, clouds: g[8] ? 1200 : 450}, [g[0], g[1], g[2]], [g[5], g[6], g[7]], g[8] ? 0.2 : 0.22));
      const EL = [[-650, 380, -2300, 260], [900, -250, -3700, 320], [-1100, -420, -4900, 380], [500, -100, -6300, 340], [-200, 650, -7600, 420], [1300, 300, -8400, 460]];
      EL.forEach((e, j) => {
        [[0.7, 0.03], [1.2, 0.026], [1.8, 0.019], [2.6, 0.012], [3.6, 0.006]].forEach(([k, g], i) => pushL(E, {p: e.slice(0, 3), s: k * e[3], c: mixColor(IVORY, PEACH, 0.12 * i), g}));
        for (let i = 0; i < 24; i++) pushL(E, {p: [e[0] + 0.5 * e[3] * gauss(i, 711 + j), e[1] + 0.35 * e[3] * gauss(i, 713 + j), e[2] + 0.5 * e[3] * gauss(i, 715 + j)], s: e[3] * (0.8 + 0.5 * hash(i, 717 + j)), c: mixColor(IVORY, WHT, 0.3 * hash(i, 719 + j)), g: 0.006});
        for (let i = 0; i < 160; i++) { const r = e[3] * (0.3 + 1.2 * Math.pow(hash(i, 701 + j), 0.8)); SL.push({p: [e[0] + r * gauss(i, 703 + j), e[1] + 0.7 * r * gauss(i, 705 + j), e[2] + r * gauss(i, 707 + j)], c: [IVORY, WHT][i % 2], m: 0.08 + 0.12 * Math.pow(hash(i, 709 + j), 2), w: 0.6}); }
      });
      for (let i = 0; i < 320; i++) pushL(L, {p: [2800 * (2 * hash(i, 721) - 1), 1400 * (2 * hash(i, 722) - 1), 200 - 8800 * hash(i, 723)], s: 500 + 500 * hash(i, 724), c: mixc(LAV, PEACH, 0.6 * hash(i, 725)), g: 0.0117});
      addVol(E, 12, 1, 9500); addStars(ps(SL), 19, 1, 9500);
      O.st2 = starBox(2400, 731, 30, -1500, 40, 30, 0.55, [WHT, GLD, SKY, WHT, PEACH]);
    },
  },
  // 12 dark cloud: a huge dark nebula silhouetted against a glowing emission wall (a horsehead-like column with head and snout), dark wisps pass in front
  dark: {
    sky: 1011, tints: [WHT, ORCH, APR, MAG, WHT], band: 0, gain: 1.0,
    haze: hz(1011, sc(MAG, 0.03), sc(EMB, 0.07), 0.45, [0.2, -0.1, -1], APR, [-0.5, 0.3, -0.5], ORCH),
    clouds: [[ORCH, MAG, 0.016], [EMB, APR, 0.012]],
    objects(L) {
      setXF(1); const W = [], D = [], BLK = color(0x060208), HX = 250, HY = 60;
      for (let i = 0; i < 1100; i++) { const x = 1500 * (2 * hash(i, 1301) - 1) + HX, y = 800 * (2 * hash(i, 1302) - 1) + HY, r = Math.hypot((x - HX) / 1100, (y - HY) / 650), e = clamp(1 - r), n = 0.5 + 0.5 * Math.sin(x / 260 + 2 * Math.sin(y / 230));
        pushL(W, {p: [x, y, -1150 - 200 * hash(i, 1303)], s: 200 + 220 * hash(i, 1304), c: mixc(mixc(MAG, ORCH, 0.35), mixc(EMB, APR, 0.6), e * e + 0.2 * n), g: 0.004 + 0.085 * Math.pow(e, 2.2) + 0.008 * n}); }
      const vn = (x, y) => { const ix = Math.floor(x), iy = Math.floor(y), fx = x - ix, fy = y - iy, ux = fx * fx * (3 - 2 * fx), uy = fy * fy * (3 - 2 * fy), h = (a, b) => hash(a * 7919 + b * 104729 + 11, 1400);
        return (h(ix, iy) * (1 - ux) + h(ix + 1, iy) * ux) * (1 - uy) + (h(ix, iy + 1) * (1 - ux) + h(ix + 1, iy + 1) * ux) * uy; };
      for (let gx = -1000; gx <= 1100; gx += 45) for (let gy = -650; gy <= 560; gy += 45) {   // a dark cloud: thresholded noise along a diagonal ridge, soft puffs
        const x = gx + 30 * gauss(gx * 3 + gy, 1401), y = gy + 30 * gauss(gx + gy * 5, 1403), dperp = Math.abs(0.6 * x + y - 60) / 1.166;
        const n = 0.5 * vn(x / 420 + 5, y / 420 + 5) + 0.3 * vn(x / 190 + 9, y / 190 + 9) + 0.2 * vn(x / 85 + 2, y / 85 + 2) + 0.38 * Math.exp(-Math.pow(dperp / 230, 2));
        const o = 0.95 * smoothstep(0.6, 0.76, n); if (o < 0.04) continue;
        D.push({p: [x, y, -950 + 40 * gauss(gx + gy * 7, 1405)], s: 110 + 80 * hash(gx * 5 + gy, 1407), c: BLK, o});
      }
      for (let j = 0; j < 10; j++) for (let i = 0; i < 5; i++) { const k = j * 7 + i, sd = j % 2 ? 1 : -1;
        D.push({p: [sd * (300 + 500 * hash(j, 1350)) - 100 + 50 * gauss(k, 1351), 340 * (2 * hash(j, 1352) - 1) + 40 * gauss(k, 1353), -300 - 520 * (j + 0.4) / 10], s: 70 + 70 * hash(k, 1354), c: BLK, o: 0.3}); }
      O.vols = O.vols || []; O.vols.push({vol: makePuffVolume(W, 11), gain: 1, far: 5500}); addDark(rawDark(D), 13, 4800);
      O.st2 = starBox(1800, 1361, 30, -1500, 40, 30, 0.5, [WHT, ORCH, APR, MAG, WHT]); O.st2.gl.mesh.renderOrder = 10;
    },
  },
  // 13 edge (outro, end card right): a galaxy seen edge-on, a long band of light cut by its dust lane, bulge in the left third
  edge: {
    sky: 223, tints: [WHT, LAV, PEACH, SKY, WHT], gain: 0.9,
    haze: hz(223, sc(IND, 0.03), sc(LAV, 0.09), 0.38, [-0.3, 0, -1], PEACH, [0.4, 0.3, -0.6], LAV, 0.46),
    clouds: [[LAV, PEACH, 0.02]],
    objects(L) {
      setXF(0.5); const OG = OGroup(), EG = [-900, -40, -2900];
      addGal(OG, {seed: 53, radius: 1500, arms: 2, wind: 2.5, brightness: 0.16, color: 1.8, bulge: 0.22, dust: 0.3, thickness: 1.6, stars: 240000, clouds: 3400}, EG, [0.1, 0.55, 0.16], 0.2);
      rflare(EG, mixc(GLD, WHT, 0.4), 0.7, 160, {streak: 0.3});
      for (let i = 0; i < 380; i++) pushL(L, {p: [-200 + 1300 * (2 * hash(i, 1302) - 1), -400 + 800 * hash(i, 1303), 200 - 2800 * hash(i, 1301)], s: 170 + 200 * hash(i, 1304), c: mixc(LAV, mixc(ROSE, PEACH, 0.5), hash(i, 1305)), g: 0.011});
      O.st2 = starBox(1500, 1311, 30, -1700, 40, 30, 0.4, [WHT, GLD, PINK, SKY]);
    },
  },
};

const CLOUD = 0.85;
function sceneClouds(L, Md, Sc) {
  Sc.clouds.forEach((cl, k) => { const [cA, cB, g] = Md.clouds[k % Md.clouds.length];
    gasCloud(L, cloudAt(sim, cl), cl[1], 160, 700 + 37 * k + Md.sky, cA, cB, g * CLOUD, cl[1] * 0.9); });
}
function build() {
  const Md = MODES[mode], Sc = SCENES[mode]; O.flares = [];
  sim = simulate(Sc);
  makeSky(Md.sky, {brightness: 0.5, milkyWay: Md.band ?? 0, galaxies: 2, extra: {dust: 0}});
  C.far = 30000; C.updateProjectionMatrix();
  O.back = makeStarShell(1100, 12000, 16000, Md.sky, {tints: Md.tints});
  const L = [];
  sceneClouds(L, Md, Sc);
  Md.objects(L);
  O.puffs = makePuffVolume(L, 12);
  O.tube = tubeStars(1800, Md.sky + 5, Md.tints, 8, 170);
  S.traverse((o) => { o.frustumCulled = false; });
}
function frame3(T, t) {
  const P = poseAt(sim, Math.max(0, t)), g = MODES[mode].gain ?? 1;
  C.position.set(...P.p); C.quaternion.set(P.q[1], P.q[2], P.q[3], P.q[0]);
  updatePuffVolume(O.puffs, g * PUFF / 0.6, 4200);
  for (const v of O.vols || []) updatePuffVolume(v.vol, v.gain * g, v.far);
  for (const v of O.darks || []) updateDarkPuffs(v.vol, 1, v.far);
  for (const v of O.sts || []) updateStars3D(v.st, v.gain, v.far);
  updateStars3D(O.tube, 1, 4000); if (O.st2) updateStars3D(O.st2, 1.8, 4000);
  for (const [f, col, m, s] of O.flares) setFlare(f, col, m, 0, s);
  for (const e of O.gl || []) e.gal.set({brightness: e.b});
  FX.bloom = 0.55; FX.flash = 0; FX.fade = 1;
}

// ---------- load / frame (silent: no ctx.music; t0 from data) ----------
export async function load(ctx) {
  mode = ctx.data.mode; t0 = ctx.data.t0 ?? 0; W = ctx.width; H = ctx.height;
  document.documentElement.style.background = "#000"; document.body.style.background = "#000"; document.body.style.margin = "0"; document.body.style.overflow = "hidden";
  R = new THREE.WebGLRenderer({canvas: ctx.canvas, antialias: false, powerPreference: "high-performance"});
  R.setPixelRatio(1); R.setSize(W, H, false); R.setClearColor(0x000000, 1);
  S = new THREE.Scene();
  C = new THREE.PerspectiveCamera(FOV, W / H, 0.5, 6000);
  setStage({renderer: R, scene: S, camera: C, width: W, height: H});
  build();
  atmosphere({turn: [0, 0, 0], haze: MODES[mode].haze});
  fin = new Finish(R, S, C, ctx, {update: (tt) => { skyDrift(t0 + tt, tt); frame3(t0 + tt, tt); atmosUpdate(t0 + tt, tt); }, toneMapping: "aces", antialias: "none", grain: 0.022, fringe: 0.4,
    exposure: () => FX.exposure, fade: () => FX.fade,
    bloom: () => ({strength: FX.bloom, radius: 0.6, threshold: 0.9, scale: 0.5}),
    flash: () => ({amount: 0, color: [1, 0.93, 0.95]}),
    grade: {saturation: 1.18, contrast: 1.2, temperature: 0.04},   // review pt5: deeper blacks, brighter highlights
    vignette: {amount: 0.35, inner: 0.35, outer: 1.25},
    dof: false});
  if (mode === "ring") {   // static title (no motion); text exactly "Deep Space Flight"
    card = await titleCard(ctx, {title: "Deep Space Flight", subtitle: " ", side: "left", settle: 0, size: 5.4, tracking: 0.18, subSize: 2.0, subTracking: 0.26,
      start: 0.5 * BAR, fadeIn: 1.0 * BAR, hold: 4.0 * BAR, fadeOut: 1.5 * BAR, shade: 0.7,
      color: "#f3f1ff", subColor: "#c8d6ff", accent: "#c4a0ff", glow: "rgba(111,140,255,.45)"});
    const sub = document.querySelector('[data-vidgen-id="title-card"] .vg-card-sub');
    if (sub) { const d = sub.cloneNode(false); d.textContent = "G MINOR \u00b7 138 BPM"; d.style.color = "#e0d0ff"; d.style.marginTop = "0.9em"; sub.after(d); }
  }
  if (mode === "edge") {  // static end card, calmer field on the right; no personal credit
    card = await endCard(ctx, {title: "Deep Space Flight", subtitle: "Made with schu-video-generator", link: "https://github.com/joaopauloschuler/schu-video-generator",
      side: "right", size: 4.4, tracking: 0.2, lineSize: 2.1, start: 4.0 * BAR, settle: 0, shade: 1.0,
      color: "#fff3e6", accent: "#ff7ac0", glow: "rgba(255,63,168,.4)", lineColor: "#ffd2e2"});
    const dark = "0 0 0.18em rgba(0,0,0,.95), 0 0 0.6em rgba(0,0,0,.85), 0 0 1.4em rgba(0,0,0,.6)";
    card.element.querySelectorAll(".vg-card-sub, .vg-card-link, .vg-card-line").forEach((d) => { d.style.textShadow = dark; });
    const ti = card.element.querySelector(".vg-card-title"); if (ti) ti.style.textShadow = dark + ", 0 0 1.6em rgba(255,63,168,.35)";
  }
}

export function frame(t, ctx) { fin.render(t); if (card) card.update(t); }   // drive the static card fades
