// Morning Drive v2, draft E: "First Light" (choir). Scene code for the web scenes.
// 13 scenes x 4 bars at 69.2307692 BPM. Deterministic per frame; all objects exist from frame 0.
// Flight model, gas sprites and cards are adapted from examples/deep-space-flight/extensions/flight.js.
import * as THREE from "three";
import {clamp, smoothstep, smootherstep, hash, barClock, trackArrays, hitEnvelope, signalLevel} from "vidgen/music-time";
import {setStage, color, mixColor, Glow, makeStarShell, makeFlare, setFlare, aimCamera, SkyDome} from "vidgen/three-kit";
import {Finish} from "vidgen/three-finish";
import {spaceSky, spiralGalaxy} from "vidgen/space-sky";
import {titleCard, endCard} from "vidgen/title-cards";

// ===== FLIGHT (roll + pitch only, zero yaw, 5th-order inputs; peak roll accel = 5.774*deg/d^2 <= 2 deg/s^2)
const BAR = 240 / 69.2307692, DUR = 4 * BAR;
const V0 = 13, G = 8.2, KV = 0.3, HZ = 1200, OUT = 120, D2R = Math.PI / 180;
// roll/pitch: [start s, duration s, total deg]; clouds: [path time s, radius, x, y]
const SCENES = {
  hush:     {y: 0,   hdg: 3,    bank0: 0,   pitch0: 2,  roll: [[1.5, 10, 8]],                 pitch: [[2, 9, -2]],
             clouds: [[1.5, 34, 0, 0], [6.5, 36, -5, 2], [11.5, 34, 4, -1]]},
  cocoon:   {y: 30,  hdg: -24,  bank0: 6,   pitch0: -3, roll: [[0.8, 8, -20]],                pitch: [[1, 6, 1.5], [7.5, 5, 1.5]],
             clouds: [[2, 34, 3, 1], [9, 38, -4, -2]]},
  sixteen:  {y: -20, hdg: 40,   bank0: -14, pitch0: 0,  roll: [[1, 11, 36]],                  pitch: [[2, 8, 4]],
             clouds: [[1.5, 30, -3, 2], [8.5, 32, 5, 0]]},
  breath:   {y: 10,  hdg: 115,  bank0: 20,  pitch0: 0,  roll: [[0.4, 7, -14], [7.6, 6, 10]],  pitch: [[1, 7, -4]],
             clouds: [[2.5, 34, 0, -2], [9.5, 34, -4, 3]]},
  veil:     {y: -40, hdg: 170,  bank0: 6,   pitch0: 6,  roll: [[1, 10, -30]],                 pitch: [[0.5, 9, -6]],
             clouds: [[2, 32, 4, 0], [9, 32, -3, 2]]},
  shells:   {y: 20,  hdg: -150, bank0: -20, pitch0: 0,  roll: [[1.5, 10, 32]],                pitch: [[3, 7, -2]],
             clouds: [[3, 34, -2, 1]]},
  lanterns: {y: 0,   hdg: -95,  bank0: 10,  pitch0: 0,  roll: [[0.3, 8, -22], [8.5, 5.3, 8]], pitch: [[1.5, 7, 3]],
             clouds: [[2, 30, 2, -1], [10, 32, -4, 2]]},
  harp:     {y: 40,  hdg: -40,  bank0: -8,  pitch0: 0,  roll: [[2, 11, 26]],                  pitch: [[1, 10, -5]],
             clouds: [[1.5, 34, 0, 2], [6.5, 34, -3, -2], [11.5, 32, 3, 0]]},
  bloom:    {y: -10, hdg: 20,   bank0: 16,  pitch0: 0,  roll: [[0.3, 9.5, -30], [9.9, 3.9, 4]], pitch: [[1, 8, 8], [9.5, 4, -4]],
             clouds: [[1.5, 32, -4, 0], [10.5, 30, 3, 3]]},
  cradle:   {y: 25,  hdg: 75,   bank0: -10, pitch0: -6, roll: [[1, 11, 30]],                  pitch: [[1, 9, 5]],
             clouds: [[2, 34, 2, 2], [9, 34, -3, -1]]},
  dawn:     {y: 0,   hdg: 135,  bank0: 14,  pitch0: 0,  roll: [[1, 10, -20]],                 pitch: [[2, 8, 5]],
             clouds: [[0.5, 40, 0, 0], [5, 36, 3, -2]]},
  newborn:  {y: -15, hdg: -170, bank0: -6,  pitch0: -2, roll: [[1.5, 9, 18]],                 pitch: [[1, 6, 2]],
             clouds: [[3, 30, -4, 1]]},
  morning:  {y: 10,  hdg: -120, bank0: 6,   pitch0: 1,  roll: [[0.5, 9, -6]],                 pitch: [[0.5, 8, -1]],
             clouds: [[2, 30, 3, -2]]},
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

// ===== helpers copied from deep-space-flight flight.js (sprites, stars, haze, path frame, gas) =====

const TAU = Math.PI * 2, L8 = DUR;
let R, S, C, fin, M, AU, mode, t0, card = null, W, H;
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
// the camera, placed and aimed (no zoom: 50 degrees always)
const FOV = 50;
const look = (p, a, roll = 0) => aimCamera(p[0], p[1], p[2], a[0], a[1], a[2], roll, FOV);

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
// a glowing nebula shell: a bright rim of puffs on a sphere, a faint coloured interior, a small star at the centre
// a point at bearing brg / elevation el (deg) and distance D from the scene's start position
const atBrg = (brg, el, D) => { const s = poseAt(sim, 0).p, b = brg * D2R, e = el * D2R;
  return [s[0] + D * Math.cos(e) * Math.sin(b), s[1] + D * Math.sin(e), s[2] - D * Math.cos(e) * Math.cos(b)]; };
// a readable nebula shell (review pt3/pt4): a thin bright rim of small puffs (cRim), a faint inner glow (cIn) that leaves black
// between the gas, and a small core star. Rim brightest at the limb because many puffs overlap there.
function nebShell(L, ctr, R, n, seed, cIn, cRim, g) {
  // denser rim: more, slightly larger puffs so the limb reads as a glowing shell, not a dotted ring
  for (let i = 0; i < n; i++) {
    const a = hash(i, seed + 1) * TAU, z = 2 * hash(i, seed + 2) - 1, q = Math.sqrt(1 - z * z), rr = R * (0.94 + 0.08 * hash(i, seed + 3));
    L.push({p: [ctr[0] + rr * q * Math.cos(a), ctr[1] + rr * z, ctr[2] + rr * q * Math.sin(a)], s: R * (0.10 + 0.10 * hash(i, seed + 4)),
      c: mixc(cRim, WHT, 0.12 * hash(i, seed + 5)), g: g * (0.7 + 0.7 * hash(i, seed + 6))});
  }
  gasCloud(L, ctr, R * 0.55, Math.round(n / 4), seed + 50, cIn, mixc(cIn, SKY, 0.35), g * 0.38, R * 0.24);
  O.flares.push([fixedFlare(ctr, {streak: 0.12}), mixc(cIn, WHT, 0.6), 0.7, R * 0.07]);
}
// a warm gold bulge at the galaxy centre (fixes the whitish core), present from frame 1
function goldCore(L, extra = 0) {
  if (!O.gal) return;
  const gp = O.gal.object.position, gq = O.gal.object.quaternion;
  for (let i = 0; i < 90; i++) {
    const a = hash(i, 191 + extra) * TAU, rr = 200 * Math.pow(hash(i, 192 + extra), 0.85);
    const v = new THREE.Vector3(rr * Math.cos(a), (hash(i, 193 + extra) - 0.5) * 36, rr * Math.sin(a)).applyQuaternion(gq);
    L.push({p: [gp.x + v.x, gp.y + v.y, gp.z + v.z], s: 70 + 110 * hash(i, 194 + extra), c: mixc(GLD, APR, 0.3 + 0.5 * hash(i, 195 + extra)), g: 0.022 * (0.7 + hash(i, 196 + extra))});
  }
  O.flares.push([fixedFlare([gp.x, gp.y, gp.z], {streak: 0.06, rays: 0.12}), mixc(GLD, APR, 0.35), 0.95, 90]);
}
// a broad colour haze far away (Wormhole-style): big faint puffs in a flattened band
function backdrop(L, ctr, w, h, n, seed, cA, cB, g) {
  for (let i = 0; i < n; i++)
    L.push({p: [ctr[0] + w * (2 * hash(i, seed) - 1), ctr[1] + h * (2 * hash(i, seed + 1) - 1), ctr[2] + w * (2 * hash(i, seed + 2) - 1)],
      s: 180 + 320 * hash(i, seed + 3), c: mixc(cA, cB, hash(i, seed + 4)), g: g * (0.4 + hash(i, seed + 5))});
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
// a star cloud: a dense ellipsoid of stars (the camera crosses it)
function starCloud(ctr, r, n, seed, tints) {
  const SL = [];
  for (let i = 0; i < n; i++) {
    const a = hash(i, seed + 1) * TAU, z = 2 * hash(i, seed + 2) - 1, q = Math.sqrt(1 - z * z), rr = r * Math.pow(hash(i, seed), 0.6);
    SL.push({p: [ctr[0] + rr * q * Math.cos(a), ctr[1] + rr * z * 0.45, ctr[2] + rr * q * Math.sin(a)], c: tints[i % tints.length],
      m: 0.25 + 1.2 * Math.pow(hash(i, seed + 3), 3), w: 0.6 + Math.pow(hash(i, seed + 4), 3)});
  }
  return makeStars3D(SL);
}
// a spiral galaxy at bearing brg / elevation el (deg) and distance D from the scene start, its disc tilted `tilt` deg from edge-on
// toward the camera's place at time tv (the disc lies in the galaxy's local XZ plane, normal +Y). No dark dust sprites (dust: 0).
function galaxy(brg, el, D, o, tv, tilt) {
  const s = poseAt(sim, 0).p, b = brg * D2R, e = el * D2R;
  O.gal = spiralGalaxy(o); const g = O.gal.object;
  g.position.set(s[0] + D * Math.cos(e) * Math.sin(b), s[1] + D * Math.sin(e), s[2] - D * Math.cos(e) * Math.cos(b));
  const v = new THREE.Vector3(...poseAt(sim, tv).p).sub(g.position).normalize(), ax = new THREE.Vector3(0, 1, 0).cross(v).normalize();
  g.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), v.clone().applyAxisAngle(ax, (90 - tilt) * D2R)); S.add(g);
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
const hz = (seed, b, c, gain, l1, l1c, l2, l2c, lo = 0.44) => ({seed, b, c, gain, lo, l1, l1c, l1m: 0.2, l1p: 5, l2, l2c, l2m: 0.1});

// ===== E palette: "breath and candlelight" (warm rose, amber, soft violet, gold; no cold blue)
const PLUM = color(0x1b1030), VIOD = color(0x3a1f4f), EMBR = color(0x7a2e4a), ROSEE = color(0xd9708a), MAUVE = color(0xa8608f);
const AMB = color(0xe8a25a), AMB2 = color(0xf0b060), VIOS = color(0x9b7fc8), GOLDR = color(0xffd27a), GOLDH = color(0xffd98c);
const APRI = color(0xf7c49a), CREAM = color(0xfff1dc), WSTAR = color(0xfff0e0), PSTAR = color(0xffd2b0), DUSTV = color(0x2a1820);
const CLOUD = 1.25;

// ===== the choir clock (global time T = t0 + t, so it is continuous across cuts and deterministic per frame)
// phrase swell: one smooth raised cosine per 2-bar sigh, peak on the sigh's first note. Radius +-2 %, brightness +-4 %.
const swell = (T, ph = 0) => Math.cos(TAU * (T / (2 * BAR) - ph));
// harmony tint (<= 4 %), cross-faded over one bar
const CHORDS = "GGGGEEDD" + "GGEECCDD".repeat(2) + "EEBBCCDDCCEEBBDD" + "GGEECCDDGGGG";
const TINT = {G: [1, 1, 1], E: [1.03, 1.0, 0.96], B: [1.03, 1.01, 0.97], C: [0.98, 0.97, 1.04], D: [1.04, 1.03, 1.02]};
function chordTint(T) {
  const b = clamp(Math.floor(T / BAR), 0, 51), u = smootherstep(0, 1, T / BAR - b);
  const a = TINT[CHORDS[Math.max(0, b - 1)]], c = TINT[CHORDS[b]];
  return [0, 1, 2].map((i) => a[i] + (c[i] - a[i]) * u);
}

// ===== textures for halos (soft wide ring) and light shafts (soft beam)
let HALO_TEX = null, SHAFT_TEX = null;
function haloTex() {
  if (HALO_TEX) return HALO_TEX;
  const c = document.createElement("canvas"); c.width = c.height = 256; const x = c.getContext("2d");
  const g = x.createRadialGradient(128, 128, 0, 128, 128, 128);
  for (let i = 0; i <= 16; i++) { const s = i / 16; g.addColorStop(s, `rgba(255,255,255,${(Math.exp(-6 * s * s) - Math.exp(-6)) / (1 - Math.exp(-6))})`); }   // gaussian glow, no edge
  x.fillStyle = g; x.fillRect(0, 0, 256, 256);
  HALO_TEX = new THREE.CanvasTexture(c); HALO_TEX.colorSpace = THREE.SRGBColorSpace; return HALO_TEX;
}
function shaftTex() {
  if (SHAFT_TEX) return SHAFT_TEX;
  const c = document.createElement("canvas"); c.width = 64; c.height = 256; const x = c.getContext("2d");
  const gx = x.createLinearGradient(0, 0, 64, 0);
  for (let i = 0; i <= 16; i++) { const s = i / 16, u = (s - 0.5) * 2; gx.addColorStop(s, `rgba(255,255,255,${Math.max(0, Math.exp(-3 * u * u) - Math.exp(-3)) / (1 - Math.exp(-3))})`); }   // feathered beam
  x.fillStyle = gx; x.fillRect(0, 0, 64, 256);
  x.globalCompositeOperation = "destination-in";
  const gy = x.createLinearGradient(0, 0, 0, 256);
  [[0, 0], [0.2, 0.7], [0.45, 0.8], [0.75, 0.35], [1, 0]].forEach(([s, a]) => gy.addColorStop(s, `rgba(255,255,255,${a})`));   // bright near the source (top)
  x.fillStyle = gy; x.fillRect(0, 0, 64, 256);
  SHAFT_TEX = new THREE.CanvasTexture(c); SHAFT_TEX.colorSpace = THREE.SRGBColorSpace; return SHAFT_TEX;
}

// ===== steady light shafts: three crossed planes fixed in world space (they move only because the camera moves)
function addShaft(a, b, w, col, m) {
  const d = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], len = Math.hypot(...d);
  const grp = new THREE.Group(); grp.position.set((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2);
  grp.quaternion.setFromUnitVectors(new THREE.Vector3(0, -1, 0), new THREE.Vector3(d[0] / len, d[1] / len, d[2] / len));
  const mats = [];
  for (let k = 0; k < 3; k++) {
    const mat = new THREE.MeshBasicMaterial({map: shaftTex(), color: 0x000000, transparent: true, blending: THREE.AdditiveBlending,
      depthWrite: false, depthTest: false, side: THREE.DoubleSide});
    const pl = new THREE.Mesh(new THREE.PlaneGeometry(w, len), mat); pl.rotation.y = k * Math.PI / 3; pl.renderOrder = 11; grp.add(pl); mats.push(mat);
  }
  S.add(grp); (O.shafts ||= []).push({a, b, w, col, m, mats});
}
function segDist(p, a, b) {
  const ab = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], ap = [p.x - a[0], p.y - a[1], p.z - a[2]];
  const u = clamp((ab[0] * ap[0] + ab[1] * ap[1] + ab[2] * ap[2]) / (ab[0] ** 2 + ab[1] ** 2 + ab[2] ** 2), 0, 1);
  return Math.hypot(ap[0] - ab[0] * u, ap[1] - ab[1] * u, ap[2] - ab[2] * u);
}

// ===== concentric halos (billboard rings) that swell slowly with the sigh phrases
function addHalo(p, R, col, m, ph = 0) {
  const mat = new THREE.SpriteMaterial({map: haloTex(), color: 0x000000, blending: THREE.AdditiveBlending, depthWrite: false, depthTest: false, transparent: true});
  const sp = new THREE.Sprite(mat); sp.position.set(...p); sp.scale.setScalar(R); sp.renderOrder = 10; sp.frustumCulled = false; S.add(sp);
  (O.halos ||= []).push({sp, R, col, m, ph});
}
// a ring of concentric halos around a centre, outer ones lag by a fraction of the phrase (still one slow swell)
function haloSet(p, R0, n, col, m, step = 1.55) {
  for (let k = 0; k < n; k++) addHalo(p, R0 * Math.pow(step, k), col, m * Math.pow(0.62, k), 0.06 * k);
}
// a protostar: point flare + soft halo
function protostar(p, col, m, s, haloR, hm = 0.25) {
  const f = fixedFlare(p, {streak: 0.12}); if (!f.parent) S.add(f); O.flares.push([f, col, m, s]);
  if (haloR) addHalo(p, haloR, col, hm, hash(p[0] | 0, 5) * 0.1);
}
// update shafts and halos for global time T
function updateExtras(T) {
  const sw = swell(T), ct = chordTint(T), tc = (c, k) => [c.r * ct[0] * k, c.g * ct[1] * k, c.b * ct[2] * k];
  for (const h of O.halos || []) {
    const s = swell(T, h.ph), d = h.sp.position.distanceTo(C.position);
    const f = smoothstep(0.25 * h.R, 0.9 * h.R, d) * smoothstep(9000, 6000, d);
    h.sp.scale.setScalar(h.R * (1 + 0.02 * s));
    h.sp.material.color.setRGB(...tc(h.col, h.m * (1 + 0.04 * s) * f)); h.sp.visible = f > 0.001;
  }
  for (const s of O.shafts || []) {
    const d = segDist(C.position, s.a, s.b), f = smoothstep(0.5 * s.w, 2.5 * s.w, d);
    for (const mt of s.mats) mt.color.copy(s.col).multiplyScalar(s.m * f);   // steady: no swell, no tint
  }
}

// ===== scene geometry helpers (world space, placed relative to the flight path; deterministic)
const W3 = (F, c, x, y, z) => [0, 1, 2].map((i) => c[i] + F.r[i] * x + F.u[i] * y + F.f[i] * z);
function shellPuffs(L, ctr, R, n, seed, cA, cB, g, sz, thick = 0.1, sq = [1, 1, 1]) {
  for (let i = 0; i < n; i++) {
    const a = hash(i, seed + 1) * TAU, z = 2 * hash(i, seed + 2) - 1, q = Math.sqrt(1 - z * z), r = R * (1 + thick * (2 * hash(i, seed + 3) - 1));
    L.push({p: [ctr[0] + r * q * Math.cos(a) * sq[0], ctr[1] + r * z * sq[1], ctr[2] + r * q * Math.sin(a) * sq[2]],
      s: sz * (0.6 + 0.8 * hash(i, seed + 4)), c: mixc(cA, cB, hash(i, seed + 5)), g: g * (0.5 + hash(i, seed + 6))});
  }
}
function darkBall(D, ctr, r, n, seed, o, sz, sq = [1, 1, 1]) {
  for (let i = 0; i < n; i++) {
    const a = hash(i, seed + 1) * TAU, z = 2 * hash(i, seed + 2) - 1, q = Math.sqrt(1 - z * z), rr = r * Math.pow(hash(i, seed), 0.5);
    D.push({p: [ctr[0] + rr * q * Math.cos(a) * sq[0], ctr[1] + rr * z * sq[1], ctr[2] + rr * q * Math.sin(a) * sq[2]],
      s: sz * (0.7 + 0.6 * hash(i, seed + 3)), c: DUSTV, o: o * (0.6 + 0.4 * hash(i, seed + 4))});
  }
}
// puffs along a gently waving line a -> b
function strand(L, a, b, n, seed, wob, cA, cB, g, sz) {
  for (let i = 0; i < n; i++) {
    const u = (i + hash(i, seed)) / n, w = wob * Math.sin(TAU * (u * 1.3 + hash(seed, 3)));
    L.push({p: [0, 1, 2].map((j) => a[j] + (b[j] - a[j]) * u + (j === 1 ? w : w * 0.4 * (2 * hash(i, seed + j) - 1))),
      s: sz * (0.6 + 0.8 * hash(i, seed + 4)), c: mixc(cA, cB, hash(i, seed + 5)), g: g * (0.5 + hash(i, seed + 6))});
  }
}
// r2: an irregular partial dust shell (arc) around ctr, only the sector facing dir, density broken by noise
function arcPuffs(L, D, ctr, R, n, seed, dir, span, cA, cB, g, sz) {
  for (let i = 0; i < n; i++) {
    const a = hash(i, seed + 1) * TAU, z = 2 * hash(i, seed + 2) - 1, q = Math.sqrt(1 - z * z), v = [q * Math.cos(a), z * 0.7, q * Math.sin(a)];
    const dot = v[0] * dir[0] + v[1] * dir[1] + v[2] * dir[2], lump = 0.5 + 0.5 * Math.sin(5 * a + 3 * z + seed);
    if (dot < span || hash(i, seed + 3) > 0.35 + 0.65 * lump) continue;
    const r = R * (1 + 0.12 * (2 * hash(i, seed + 4) - 1) + 0.08 * Math.sin(3 * a + seed)), p = [0, 1, 2].map((j) => ctr[j] + r * v[j]);
    if (D && hash(i, seed + 5) < 0.12) D.push({p, s: sz * 1.3, c: DUSTV, o: 0.3});
    else L.push({p, s: sz * (0.6 + 0.9 * hash(i, seed + 6)), c: mixc(cA, cB, hash(i, seed + 7)), g: g * (0.4 + hash(i, seed + 8)) * (0.4 + 0.6 * lump)});
  }
}

const WT = [WSTAR, PSTAR, WSTAR, APRI, CREAM];

// ===== the 13 scenes. objects(L = glowing puffs, F = level frame at mid-scene, D = dark dust puffs)
const MODES = {
  hush: {sky: 1201, tints: WT, gain: 0.55, exp: 0.85,           // dark cloud, one hidden ember (the hummed "mm")
    haze: hz(1201, sc(PLUM, 0.05), sc(VIOD, 0.1), 0.35, [0.1, 0.05, -1], EMBR, [-0.5, 0.3, -0.5], VIOD, 0.46),
    clouds: [[VIOD, EMBR, 0.02], [PLUM, VIOD, 0.016]],
    objects(L, F, D) {
      const c = along(DUR, 330, 30, 10), e = W3(F, c, 20, 10, 90);
      darkBall(D, c, 150, 160, 11, 0.55, 110, [1.3, 0.7, 1]);
      gasCloud(L, e, 120, 140, 12, EMBR, ROSEE, 0.03, 90);
      protostar(e, EMBR, 0.45, 40, 120, 0.12);
      backdrop(L, W3(F, c, 0, 0, 900), 1500, 500, 70, 13, PLUM, VIOD, 0.02);
    }},
  cocoon: {sky: 1203, tints: WT, gain: 0.6, exp: 0.88,          // collapsing core: dark cocoon, rose rim lit from inside
    haze: hz(1203, sc(PLUM, 0.05), sc(EMBR, 0.08), 0.38, [0.2, 0.1, -1], ROSEE, [-0.5, 0.3, -0.5], VIOD, 0.45),
    clouds: [[VIOD, MAUVE, 0.02], [PLUM, EMBR, 0.018]],
    objects(L, F, D) {
      const c = along(DUR, 300, -40, 15);
      darkBall(D, c, 85, 120, 21, 0.7, 60, [1, 1.25, 1]);
      shellPuffs(L, c, 92, 260, 22, ROSEE, EMBR, 0.05, 30, 0.08, [1, 1.25, 1]);
      protostar(c, ROSEE, 0.5, 30, 0);
      addHalo(c, 420, ROSEE, 0.07);
      gasCloud(L, W3(F, c, 160, -40, 200), 140, 120, 23, VIOD, MAUVE, 0.025, 80);
    }},
  sixteen: {sky: 1205, tints: WT, gain: 0.8, exp: 1.0,          // 16 young stars in a loose oval ring (the 16 voices)
    haze: hz(1205, sc(MAUVE, 0.04), sc(ROSEE, 0.08), 0.45, [0.2, 0.1, -1], ROSEE, [-0.6, 0.3, -0.4], MAUVE, 0.44),
    clouds: [[ROSEE, MAUVE, 0.024], [MAUVE, VIOD, 0.02]],
    objects(L, F) {
      const c = along(DUR * 0.7, 340, 0, 10);
      for (let k = 0; k < 16; k++) {
        const a = TAU * (k + 0.3 * hash(k, 31)) / 16;
        const p = W3(F, c, 210 * Math.cos(a), 90 * Math.sin(a) + 20 * Math.cos(2 * a), 140 * Math.sin(a + 0.6) + 60 * (hash(k, 32) - 0.5));
        protostar(p, mixc(PSTAR, ROSEE, hash(k, 33) * 0.6), 0.55 + 0.35 * hash(k, 34), 22, 46 + 30 * hash(k, 35), 0.14);
        gasCloud(L, p, 45, 30, 300 + k, ROSEE, MAUVE, 0.03, 30);
      }
      gasCloud(L, c, 260, 300, 36, MAUVE, ROSEE, 0.018, 110);
    }},
  breath: {sky: 1207, tints: WT, gain: 0.8, exp: 1.0,           // one star exhaling a chain of round breath shells
    haze: hz(1207, sc(ROSEE, 0.035), sc(AMB, 0.06), 0.45, [0.3, 0.2, -1], AMB, [-0.5, 0.3, -0.5], ROSEE, 0.44),
    clouds: [[ROSEE, AMB, 0.022], [MAUVE, ROSEE, 0.02]],
    objects(L, F) {   // r2: big chain of round breath shells filling the left two thirds
      const s = along(DUR * 0.7, 230, 110, -40);
      protostar(s, AMB, 0.8, 34, 200, 0.12);
      for (let k = 0; k < 6; k++) {                                // older breaths: larger, fainter, further out
        const d = 90 + 150 * k * (1 + 0.1 * k), c = W3(F, s, -0.6 * d, 0.45 * d, -0.35 * d);
        arcPuffs(L, null, c, 45 * Math.pow(1.45, k), 240 + 120 * k, 40 + 7 * k, [0.6, -0.3, 0.3], -0.5, mixc(ROSEE, AMB, 0.5 - 0.08 * k), MAUVE,
          0.05 * Math.pow(0.8, k), 26 + 9 * k);
        gasCloud(L, c, 30 * Math.pow(1.45, k), 50, 60 + k, MAUVE, ROSEE, 0.015, 30 + 8 * k);
      }
    }},
  veil: {sky: 1209, tints: WT, gain: 0.85, exp: 1.02,           // draped curtain backlit amber, steady shafts through the folds
    haze: hz(1209, sc(VIOD, 0.05), sc(AMB, 0.07), 0.45, [0, 0.3, -1], AMB2, [-0.6, 0.2, -0.4], VIOS, 0.44),
    clouds: [[AMB, MAUVE, 0.02], [VIOS, ROSEE, 0.018]],
    objects(L, F, D) {
      const c = along(DUR * 0.6, 260, 160, 0), star = W3(F, c, 120, 420, 420);
      for (let k = 0; k < 22; k++) {
        const x = -700 + 1400 * (k + hash(k, 51) * 0.6) / 22, z = 80 * Math.sin(k * 1.7) + 40 * hash(k, 52);
        strand(L, W3(F, c, x, 360 + 60 * hash(k, 53), z), W3(F, c, x + 60 * (hash(k, 54) - 0.5), -320, z + 30), 130, 500 + k * 7, 40,
          mixc(AMB, ROSEE, hash(k, 55)), VIOS, 0.032, 58);
      }
      protostar(star, GOLDR, 0.9, 80, 260, 0.14);
      for (let k = 0; k < 3; k++) {   // r2: three broad soft beams, near-parallel (sources spread, not one point), broken by dust
        const a = W3(F, star, -260 + 240 * k + 60 * hash(k, 56), 40 * hash(k, 58), -80 * k), b = W3(F, a, -120, -820, -300 - 80 * hash(k, 57));
        addShaft(a, b, 230 + 90 * hash(k, 59), AMB2, 0.016);
        darkBall(D, W3(F, a, -60, -380 - 120 * hash(k, 60), -150), 110, 14, 560 + k, 0.35, 70, [1, 1.6, 1]);
      }
    }},
  shells: {sky: 1211, tints: WT, gain: 0.9, exp: 1.04,          // amber star in nested onion shells
    haze: hz(1211, sc(AMB, 0.035), sc(GOLDR, 0.05), 0.45, [0.2, 0, -1], GOLDR, [-0.5, 0.3, -0.5], AMB, 0.44),
    clouds: [[AMB, GOLDR, 0.02], [MAUVE, AMB, 0.018]],
    objects(L, F, D) {   // r2: off-centre irregular layered dust arcs we fly past (star off to the right, mostly outside frame)
      const c = along(DUR * 0.55, 260, 520, 60), dir = [0, 1, 2].map((i) => -F.r[i]);
      protostar(c, GOLDH, 0.9, 60, 520, 0.08);
      [300, 400, 490, 590, 700].forEach((R, k) => arcPuffs(L, D, c, R, 1100, 60 + 13 * k, dir, 0.25 + 0.05 * k,
        mixc(GOLDR, AMB, k / 4), mixc(AMB, MAUVE, k / 5), 0.045 * Math.pow(0.85, k), 34 + 6 * k));
    }},
  lanterns: {sky: 1213, tints: WT, gain: 0.95, exp: 1.06,       // evaporating gas globes, gold rims toward one off-screen star
    haze: hz(1213, sc(VIOS, 0.04), sc(AMB2, 0.06), 0.5, [0.7, 0.3, -0.6], GOLDR, [-0.6, 0.2, -0.4], VIOS, 0.44),
    clouds: [[VIOS, AMB2, 0.022], [MAUVE, VIOS, 0.02]],
    objects(L, F) {   // r2: fewer, much larger globes with gold rims and soft tails, near to far
      const ld = [0, 1, 2].map((i) => 0.75 * F.r[i] + 0.35 * F.u[i] + 0.55 * F.f[i]);
      for (let k = 0; k < 9; k++) {
        const c = along(DUR * (k + 0.5) / 9 + 1.5, 160 + 260 * hash(k, 74), (k % 2 ? 1 : -1) * (70 + 170 * hash(k, 72)), (hash(k, 73) - 0.5) * 140);
        const r = 45 + 70 * hash(k, 75);
        gasCloud(L, c, r, 120, 700 + k * 9, VIOD, VIOS, 0.03, r * 0.6);
        const tmp = []; shellPuffs(tmp, c, r, 260, 760 + k, GOLDR, AMB2, 0.05, r * 0.3, 0.1);
        for (const q of tmp) if ((q.p[0] - c[0]) * ld[0] + (q.p[1] - c[1]) * ld[1] + (q.p[2] - c[2]) * ld[2] > 0.2 * r) L.push(q);
        strand(L, c, [0, 1, 2].map((i) => c[i] - ld[i] * r * 4), 50, 800 + k, r * 0.35, VIOS, MAUVE, 0.018, r * 0.7);
      }
    }},
  harp: {sky: 1215, tints: WT, gain: 0.9, exp: 1.02,            // long parallel striations, violet and amber strings
    haze: hz(1215, sc(VIOD, 0.05), sc(AMB, 0.06), 0.45, [0.3, 0.1, -1], AMB2, [-0.5, 0.3, -0.5], VIOS, 0.44),
    clouds: [[VIOS, AMB, 0.02], [MAUVE, VIOS, 0.018]],
    objects(L, F) {
      const c = along(DUR * 0.5, 0, 0, 0);
      for (let k = 0; k < 16; k++) {
        const x = -300 + 600 * (k + 0.4 * hash(k, 81)) / 16, y = -60 + 0.25 * x + 20 * (hash(k, 82) - 0.5), col = k % 2 ? VIOS : AMB;
        strand(L, W3(F, c, x - 120, y, -500), W3(F, c, x + 120, y + 30, 1400), 210, 850 + k * 11, 16, col, mixc(col, ROSEE, 0.3), 0.03, 42);
      }
      protostar(along(DUR, 1600, 200, 200), AMB2, 0.7, 70, 300, 0.1);
    }},
  bloom: {sky: 1217, tints: WT, gain: 1.0, exp: 1.08,           // rose of layered gas petals around a hidden star
    haze: hz(1217, sc(ROSEE, 0.04), sc(VIOS, 0.07), 0.5, [0.1, 0.2, -1], ROSEE, [-0.6, 0.2, -0.4], GOLDR, 0.44),
    clouds: [[ROSEE, VIOS, 0.022], [GOLDR, ROSEE, 0.018]],
    objects(L, F) {
      const c = along(DUR * 0.55, 360, 30, 30);
      protostar(c, GOLDH, 0.7, 40, 160, 0.16);
      for (let ring = 0; ring < 3; ring++) for (let k = 0; k < 6 + ring; k++) {
        const a = TAU * (k + 0.5 * ring + 0.2 * hash(k, 91 + ring)) / (6 + ring), R = 70 + 80 * ring, R2 = R + 70 + 30 * ring;
        const pc = W3(F, c, R * Math.cos(a), R * Math.sin(a) * 0.85, -40 * ring + 30 * hash(k, 92));
        strand(L, W3(F, c, 0.3 * R * Math.cos(a), 0.3 * R * Math.sin(a) * 0.85, 0), W3(F, c, R2 * Math.cos(a), R2 * Math.sin(a) * 0.85, -60 * ring),
          40, 900 + ring * 20 + k, 12 + 8 * ring, mixc(GOLDR, ROSEE, 0.4 + 0.3 * ring), mixc(ROSEE, VIOS, 0.5 * ring), 0.05 * Math.pow(0.8, ring), 20 + 10 * ring);
        shellPuffs(L, pc, 28 + 14 * ring, 30, 950 + ring * 20 + k, ROSEE, mixc(VIOS, ROSEE, 0.5), 0.03, 16 + 6 * ring, 0.2, [1, 0.6, 1]);
      }
    }},
  cradle: {sky: 1219, tints: WT, gain: 0.9, exp: 1.06,          // tilted disk, dark lane, soft lobes, gold leaking out
    haze: hz(1219, sc(VIOD, 0.04), sc(GOLDR, 0.05), 0.45, [0.1, 0.1, -1], GOLDR, [-0.5, 0.3, -0.5], VIOS, 0.44),
    clouds: [[VIOS, GOLDR, 0.02], [MAUVE, VIOD, 0.018]],
    objects(L, F, D) {   // r2: big tilted flattened disk, dark lane, soft lobes; seen at a low angle, never a ring
      const c = along(DUR * 0.6, 420, -60, -20), tl = 0.16;
      for (let i = 0; i < 1400; i++) {
        const a = hash(i, 101) * TAU, r = 40 + 360 * Math.pow(hash(i, 102), 0.8), h = (hash(i, 103) - 0.5) * 18 * (0.4 + r / 200), z = r * Math.sin(a);
        L.push({p: W3(F, c, r * Math.cos(a), h + z * tl, z), s: 20 + 22 * hash(i, 104), c: mixc(GOLDR, mixc(AMB, ROSEE, 0.4), r / 400),
          g: 0.045 * (0.5 + hash(i, 105)) * (1 - 0.55 * r / 400) * (0.6 + 0.4 * Math.sin(3 * a + r / 60))});
      }
      for (let i = 0; i < 90; i++) { const a = TAU * (i + 0.5 * hash(i, 106)) / 90, r = 60 + 300 * Math.sqrt(hash(i, 107)), z = r * Math.sin(a);   // r3: soft continuous lane
        D.push({p: W3(F, c, r * Math.cos(a), z * tl + (hash(i, 109) - 0.5) * 4, z), s: 60 + 40 * hash(i, 108), c: DUSTV, o: 0.16 + 0.06 * hash(i, 110)}); }
      for (const sg of [1, -1]) gasCloud(L, W3(F, c, 30 * sg, sg * 150, 0), 150, 260, 110 + sg, VIOS, ROSEE, 0.03, 70);   // soft lobes
      protostar(c, GOLDH, 0.6, 40, 220, 0.07);
    }},
  dawn: {sky: 1221, tints: WT, gain: 1.0, exp: 1.12,           // r3: first daylight: bright gold-cream wall ahead, violet only near us
    haze: hz(1221, sc(GOLDH, 0.05), sc(CREAM, 0.09), 0.6, [0, 0.15, -1], CREAM, [-0.6, 0.3, -0.4], APRI, 0.42),
    clouds: [[VIOS, MAUVE, 0.022], [GOLDH, APRI, 0.02]],          // path clouds: the one at 0.5 s is the violet we emerge from
    lush: [[GOLDH, APRI], [CREAM, GOLDH]],                         // shared field gold/cream, not violet
    objects(L, F, D) {
      for (let i = 0; i < 160; i++) {                              // violet near foreground, first ~4 s only, close to the camera
        const t = 4.5 * hash(i, 120), sgn = hash(i, 131) < 0.5 ? -1 : 1;
        L.push({p: along(t, 10 + 90 * hash(i, 132), sgn * (8 + 90 * hash(i, 133)), (hash(i, 134) - 0.5) * 90), s: 30 + 50 * hash(i, 135),
          c: mixc(VIOS, MAUVE, hash(i, 136)), g: 0.026 * (0.4 + hash(i, 137))});
      }
      const c = along(DUR, 700, 0, 40);
      for (let i = 0; i < 1100; i++) {                             // the wall: wide, bright, lumpy, brightest in the middle
        const x = (hash(i, 121) - 0.5) * 2000, y = (hash(i, 122) - 0.5) * 900, z = 70 * Math.sin(x / 170) + 60 * hash(i, 123);
        const k = Math.exp(-((x / 900) ** 2) - ((y / 420) ** 2));
        L.push({p: W3(F, c, x, y, z), s: 90 + 100 * hash(i, 124), c: mixc(GOLDH, CREAM, 0.3 + 0.7 * hash(i, 125) * k), g: 0.045 * (0.5 + hash(i, 126)) * (0.35 + 0.65 * k)});
      }
      const src = W3(F, c, 80, 260, 260);
      protostar(src, CREAM, 0.9, 90, 900, 0.16);
      for (let k = 0; k < 3; k++) {   // three wide, faint, near-parallel beams through the gas, broken by dust
        const a = W3(F, src, -320 + 300 * k + 80 * hash(k, 128), 60 * hash(k, 129), -60), b = W3(F, a, -80, -900, -700 - 120 * hash(k, 127));
        addShaft(a, b, 300 + 120 * hash(k, 130), CREAM, 0.016);
        darkBall(D, W3(F, a, -40, -420 - 100 * hash(k, 131), -330), 120, 10, 600 + k, 0.2, 110, [1, 1.6, 1]);
      }
    }},
  newborn: {sky: 1223, tints: WT, gain: 0.85, exp: 1.1,         // the newborn star in its cleared cavity, wide slow halos
    haze: hz(1223, sc(APRI, 0.04), sc(GOLDH, 0.07), 0.5, [0.1, 0.05, -1], CREAM, [-0.5, 0.3, -0.5], APRI, 0.42),
    clouds: [[APRI, GOLDH, 0.02], [ROSEE, APRI, 0.016]],
    objects(L, F, D) {   // r2: we are inside a cleared cavity; its lumpy walls glow gold; the star bright but soft
      const c = along(DUR * 0.5, 320, 60, 20), fw = [0, 1, 2].map((i) => F.f[i]);
      protostar(c, CREAM, 1.0, 80, 520, 0.18);
      arcPuffs(L, D, c, 620, 2600, 141, fw, -0.55, GOLDH, APRI, 0.03, 70);     // far wall and sides (open behind us)
      arcPuffs(L, null, c, 760, 1200, 146, fw, 0.1, APRI, ROSEE, 0.018, 110);  // outer layer
      for (let k = 0; k < 12; k++) { const t = DUR * hash(k, 142), d = 40 + 140 * hash(k, 143), x = hash(k, 144) - 0.5, y = hash(k, 145) - 0.5;
        strand(L, along(t, d, x * 240, y * 120), along(t + 3, d + 120, x * 320, y * 160), 30, 150 + k, 10, APRI, ROSEE, 0.025, 24); }
    }},
  morning: {sky: 1225, tints: WT, gain: 0.7, exp: 1.02,         // wide calm tableau, the star small in the left third
    haze: hz(1225, sc(APRI, 0.035), sc(CREAM, 0.06), 0.45, [-0.3, 0.1, -1], CREAM, [0.5, 0.3, -0.5], APRI, 0.43),
    clouds: [[APRI, CREAM, 0.016]],
    objects(L, F) {
      const c = along(DUR, 900, -360, 70);
      protostar(c, CREAM, 0.9, 70, 0);
      addHalo(c, 700, GOLDH, 0.12);   // r2: one wide soft glow, not a ring stack
      shellPuffs(L, c, 300, 360, 161, APRI, CREAM, 0.02, 80, 0.3, [1.2, 0.8, 1]);
      backdrop(L, W3(F, c, 400, 0, 600), 1800, 600, 80, 162, APRI, VIOS, 0.012);
    }},
};

// ===== lush field (review r1 pt2): gas hugging the whole path so no frame is a black void
function lushField(L, Md) {
  const cl = Md.lush || Md.clouds, [cA, cB] = cl[0], cC = (cl[1] || cl[0])[0], sd = Md.sky * 7;
  for (let i = 0; i < 320; i++) {          // near wisps: close passes for parallax, some on the path itself
    const t = (DUR + 4) * hash(i, sd + 1) - 1, d = 15 + 190 * hash(i, sd + 2), sgn = hash(i, sd + 3) < 0.5 ? -1 : 1;
    const x = sgn * (6 + 110 * Math.pow(hash(i, sd + 4), 1.5)), y = (hash(i, sd + 5) - 0.5) * 110;
    L.push({p: along(t, d, x, y), s: 22 + 55 * hash(i, sd + 6), c: mixc(cA, cB, hash(i, sd + 7)), g: 0.022 * (0.4 + hash(i, sd + 8))});
  }
  for (let k = 0; k < 9; k++) {             // big mid-ground volumes on both sides, staggered in depth
    const t = DUR * (k + hash(k, sd + 9)) / 9, side = k % 2 ? 1 : -1;
    gasCloud(L, along(t, 260 + 380 * hash(k, sd + 10), side * (180 + 260 * hash(k, sd + 11)), (hash(k, sd + 12) - 0.5) * 260),
      170 + 140 * hash(k, sd + 13), 130, sd + 40 + k, k % 3 ? cA : cC, cB, 0.024, 120);
  }
  backdrop(L, along(DUR, 2400), 3200, 1300, 220, sd + 90, cA, cC, 0.03);   // deep warm wall
}

function sceneClouds(L, Md, Sc) {
  Sc.clouds.forEach((cl, k) => { const [cA, cB, g] = Md.clouds[k % Md.clouds.length];
    gasCloud(L, cloudAt(sim, cl), cl[1], 160, 700 + 37 * k + Md.sky, cA, cB, g * CLOUD, cl[1] * 0.9); });
}
function build() {
  const Md = MODES[mode], Sc = SCENES[mode]; O.flares = [];
  sim = simulate(Sc);
  makeSky(Md.sky, {brightness: 0.75, milkyWay: 0.55, galaxies: 1, extra: {dust: 0}});
  C.far = 30000; C.updateProjectionMatrix();
  O.back = makeStarShell(900, 12000, 16000, Md.sky, {tints: Md.tints});
  const L = [], D = [], F = frH(DUR / 2);
  sceneClouds(L, Md, Sc);
  lushField(L, Md);
  Md.objects(L, F, D);
  O.puffs = makePuffVolume(L, 12);
  if (D.length) addDark(D, 13, 4200);
  O.tube = tubeStars(1200, Md.sky + 5, Md.tints, 8, 170);
  S.traverse((o) => { o.frustumCulled = false; });
}
function frame3(T, t) {
  const P = poseAt(sim, Math.max(0, t)), Md = MODES[mode], g = Md.gain ?? 1, ct = chordTint(T);
  C.position.set(...P.p); C.quaternion.set(P.q[1], P.q[2], P.q[3], P.q[0]);
  updatePuffVolume(O.puffs, g * PUFF / 0.6, 4200);
  for (const v of O.darks || []) updateDarkPuffs(v.vol, 1, v.far);
  for (const v of O.sts || []) updateStars3D(v.st, v.gain, v.far);
  updateStars3D(O.tube, 1, 4000);
  for (const [f, col, m, s] of O.flares) { const c = col.clone(); c.r *= ct[0]; c.g *= ct[1]; c.b *= ct[2]; setFlare(f, c, m, 0, s); }
  updateExtras(T);
  FX.bloom = 0.55; FX.flash = 0; FX.fade = 1; FX.exposure = Md.exp ?? 1;
}

// ===== load (from deep-space-flight flight.js) and cards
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
  const SH = "0 0 .2em rgba(20,8,24,.95), 0 0 .8em rgba(20,8,24,.75), 0 0 2.2em rgba(255,170,130,.35)";
  if (mode === "hush") {   // present from frame 0 (no fade-in), leaves on the bar-5 cut
    card = await titleCard(ctx, {title: "Morning Drive: First Light", subtitle: "sixteen voices, one new star", side: "left", settle: 0, size: 5.2, tracking: 0.18,
      subSize: 2.1, subTracking: 0.26, start: 0, fadeIn: 0.001, hold: DUR, fadeOut: 0.001, shade: 0.85,
      color: "#fff1dc", subColor: "#f7c49a", accent: "#d9708a", glow: "rgba(255,170,140,.5)"});
    const sub = document.querySelector('[data-vidgen-id="title-card"] .vg-card-sub');
    if (sub) { const d = sub.cloneNode(); d.textContent = "G MINOR \u00b7 69 BPM"; d.style.color = "#ffd27a"; d.style.marginTop = "0.9em"; sub.after(d); }
    card.element.querySelectorAll("*").forEach((e) => { e.style.textShadow = SH; });
  }
  if (mode === "morning") {
    card = await endCard(ctx, {title: "Morning Drive: First Light", subtitle: "Made with schu-video-generator", link: "https://github.com/joaopauloschuler/schu-video-generator",
      side: "right", size: 4.4, tracking: 0.2, lineSize: 2.1, start: 0, fadeIn: 0.001, settle: 0, shade: 1,
      color: "#fff1dc", accent: "#ffd27a", glow: "rgba(255,190,140,.4)", lineColor: "#f7c49a"});
    card.element.querySelectorAll(".vg-card-sub, .vg-card-link, .vg-card-line, .vg-card-title").forEach((e) => { e.style.textShadow = SH; });
  }
}
export function frame(t, ctx) { fin.render(t); if (card) card.update(t); }
