// Wormhole Drive: one three.js module for all thirteen scenes of the film, drawn from song time alone; data.mode
// picks the scene's set (intro, tunnel, lattice, calm3d, build, drop1, nebula, pulsar1, pulsar2, aurora1, ring3d,
// galaxy, outro). Every scene passes its own place in the song (music_data's t0), so one clock runs through the film.
//
// What it borrows:
//  - "Parallel Space" (examples/parallel-space): one script and one song time for the whole film; light on black built
//    from vidgen/three-kit (glowing strokes, glass crystals, a ring tunnel, a corridor, great rings, shock rings,
//    glints); the score read through music_data / vidgen/music-time; the kick lights objects, never the frame, the
//    zoom or a turn; three-kit's SkyDome haze (the baked fbm nebula, two layers turning against each other).
//  - "Escapement" (examples/escapement): a filmic finish through vidgen/three-finish (ACES, bloom on highlights only,
//    grain, vignette); the title in a third of the frame and the mirrored end card (vidgen/title-cards).
//  - vidgen's space modules: vidgen/space-sky (a photographic sky: stars by magnitude and colour, the Milky Way,
//    emission and reflection nebulae, far galaxies), its spiralGalaxy (a galaxy of particles to fly toward), and
//    vidgen/space-phenomena's ray-traced wormhole for the drop.
// Every sky turns slowly with the flight (the photographic sky slowest, the haze faster, the near clouds stream past
// with the stars), so the distances read as parallax. The vN notes below record what each review changed.
// Rules kept: the kick pulses the brightness of chosen objects only; every move is smooth and from T; nothing comes
// nearer than about 11 units to the camera; no ground and no horizon.
import * as THREE from "three";
import {clamp, smoothstep, smootherstep, hash, count, barClock, trackArrays, hitEnvelope, signalLevel} from "vidgen/music-time";
import {setStage, color, mixColor, Glow, polyhedronEdges, makeTesseract, updateTesseract, tesseractAngles,
  makeStarField, updateStarField, makeStarShell, makeFlare, setFlare, makeShockRings, updateShockRings, updateGlints, updateTunnel,
  makeLattice, updateLattice, makeRingStructure, updateRingStructure, makeCrystalSwarm, updateCrystalSwarm, makeCrystalField, updateCrystalField, aimCamera, SkyDome} from "vidgen/three-kit";
import {Finish} from "vidgen/three-finish";
import {spaceSky, spiralGalaxy} from "vidgen/space-sky";
import {wormhole} from "vidgen/space-phenomena";
import {titleCard, endCard} from "vidgen/title-cards";

const {bar: BAR, beat: BEAT} = barClock(52 / 30), TAU = Math.PI * 2, L8 = 8 * BAR;
let R, S, C, fin, M, AU, mode, t0, card = null, W, H;
const O = {}, FX = {flash: 0, fade: 1, exposure: 1, bloom: 0.55};
const V3 = new THREE.Vector3();

// the Summer palette (sRGB hex)
const MAG = color(0xff2fa8), CYN = color(0x1ff0d0), ORG = color(0xff8c1a), VIO = color(0xa04cff), GLD = color(0xffd166), ROSE = color(0xff5a7a),
  WHT = color(0xfff4e6), BLU = color(0x2fb8ff);
const PAL = [MAG, CYN, ORG, VIO, GLD, ROSE];

// ---------- the score ----------
const HITS = {kick: ["kick"], snap: ["clap", "snare"], crash: ["crash"], boom: ["boom"]};
const NOTES = {acid: ["acid"], stabs: ["stabs"], lead: ["lead", "riff"]};
const kick = (T) => Math.min(1, hitEnvelope(AU.hits.kick, T, 0.1));
const acidEnv = (T) => Math.min(1, hitEnvelope({t: AU.notes.acid.t, g: AU.notes.acid.t.map(() => 1)}, T, 0.08));
const pad = (T) => signalLevel(M, "pad", T, 1.2);

// ---------- the sky: photographic, one per scene, the band and nebulae placed ahead (-z) ----------
function makeSky(seed, o = {}) {
  O.sky = spaceSky(R, {seed, look: "rich", center: [0, 0, -1], pole: [0, 1, 0.15], brightness: o.brightness ?? 0.85, glare: 1.2, milkyWay: o.milkyWay ?? 1.3,
    nebulae: o.nebulae ?? [], galaxies: o.galaxies ?? 2, ...(o.extra ?? {})});
  S.add(O.sky.object);
}

// ---------- the hero (v6): all light, no solids. Three nested polyhedra drawn only as neon edges, a burst of rays from
// the centre and three tilted orbit rings; the "energetic" lines were kept in place of v4/v5's metal cage ----------
function circleSegs(r, n = 72) { const out = []; for (let i = 0; i < n; i++) { const a0 = i / n * TAU, a1 = (i + 1) / n * TAU; out.push(Math.cos(a0) * r, Math.sin(a0) * r, 0, Math.cos(a1) * r, Math.sin(a1) * r, 0); } return out; }
function makeHero(size = 1) {
  const g = new THREE.Group(), grp = () => { const x = new THREE.Group(); g.add(x); return x; };
  const outer = grp(), mid = grp(), inner = grp(), burst = grp(), orbits = grp();
  const neonO = Glow.from(polyhedronEdges("dodeca").map((v) => v * 5.0), {parent: outer, px: 1.6, world: 0.07, halo: 1.8, haloGain: 0.5, max: 6});
  const neonM = Glow.from(polyhedronEdges("ico").map((v) => v * 3.6), {parent: mid, px: 1.4, world: 0.06, halo: 1.8, haloGain: 0.5, max: 5});
  const neonI = Glow.from(polyhedronEdges("octa").map((v) => v * 2.4), {parent: inner, px: 1.3, world: 0.05, halo: 1.8, haloGain: 0.5, max: 5});
  // rays: 44 directions spread over the sphere, each from just outside the core to 6.5..10.5 units
  const rays = [];
  for (let i = 0; i < 44; i++) {
    const z = 1 - 2 * (i + 0.5) / 44, r = Math.sqrt(1 - z * z), a = i * 2.39996, d = [Math.cos(a) * r, Math.sin(a) * r, z], L = 6.5 + 4 * hash(i, 41);
    rays.push(d[0] * 1.2, d[1] * 1.2, d[2] * 1.2, d[0] * L, d[1] * L, d[2] * L);
  }
  const rayG = Glow.from(rays, {parent: burst, px: 1.0, world: 0.035, halo: 1.6, haloGain: 0.4, max: 5});
  const rings = [0, 1, 2].map((i) => { const x = new THREE.Group(); x.rotation.set(0.5 + i * 1.05, i * 0.8, i * 0.4); orbits.add(x);
    return Glow.from(circleSegs(6.8 + 0.5 * i), {parent: x, px: 1.1, world: 0.04, halo: 1.6, haloGain: 0.4, max: 5}); });
  g.scale.setScalar(size); S.add(g);
  return {g, outer, mid, inner, burst, orbits, neonO, neonM, neonI, rayG, rings};
}
// the hero at song time T: turns slowly (never on a beat); k lights its lines toward white, never its size
// v6: the crystals keep only their neon edges (their glass faces read as solids)
const edgesOnlyField = (f) => { edgesOnly(f.list); return f; };
const edgesOnly = (list) => { list.forEach((g) => { g.userData.faces.visible = false; }); return list; };
function updateHero(h, T, k, glow = 1, spin = 1) {
  h.outer.rotation.set(T * 0.11 * spin, T * 0.17 * spin, T * 0.05 * spin);
  h.mid.rotation.set(-T * 0.19 * spin, T * 0.13 * spin, -T * 0.09 * spin);
  h.inner.rotation.set(T * 0.23 * spin, -T * 0.29 * spin, T * 0.15 * spin);
  h.burst.rotation.set(T * 0.07 * spin, -T * 0.05 * spin, T * 0.03 * spin);
  h.orbits.rotation.set(0, T * 0.21 * spin, T * 0.06 * spin);
  h.neonO.tint(mixColor(MAG, WHT, 0.4 * k), glow * (0.85 + 1.8 * k));
  h.neonM.tint(mixColor(CYN, WHT, 0.4 * k), glow * (0.75 + 1.5 * k));
  h.neonI.tint(mixColor(ORG, WHT, 0.4 * k), glow * (0.7 + 1.3 * k));
  h.rayG.tint(mixColor(GLD, WHT, 0.3 * k), glow * (0.32 + 0.9 * k));
  h.rings.forEach((r, i) => r.tint([VIO, CYN, ROSE][i], glow * (0.5 + 0.6 * k)));
}

// shock rings on the clap and snare, glints on the stabs: kit pieces that every groove scene uses
function grooveKit() { O.shocks = makeShockRings(3, 128); O.glints = new Glow(5 * 14, {px: 1.5, halo: 1.6, haloGain: 0.5}); }
function grooveKitUpdate(T, at, ringC, glintC, zc = -80, face = true) {
  updateShockRings(O.shocks, AU.hits.snap, T, ringC, {at, r0: 4, r1: 34, life: 1.1, gain: 1.8, face});
  updateGlints(O.glints, AU.notes.stabs, T, {n: 14, life: 1.6, rise: 0.02, c: glintC, size: 1.6, gain: 4,
    place: (j) => { const a = hash(j, 1) * TAU, r = 18 + 10 * hash(j, 2); return [Math.cos(a) * r, Math.sin(a) * r * 0.6, zc - 20 * hash(j, 3)]; }});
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

const MODES = {};

// ---- 01 intro (bars 1-8): out of deep space towards the hero, which blazes on frame 1; the title in the left third ----
MODES.intro = {
  atm: () => ({turn: [0.002, 0.010, 0.004], haze: {seed: 3, b: sc(VIO, 0.05), c: sc(MAG, 0.32), gain: 0.65, k: 3, l1: [0.4, 0.05, -1], l1c: ORG, l1m: 0.18},
    puffs: {n: 60, pal: [MAG, VIO, ORG, ROSE], rad: [34, 170], depth: 520, size: 55, gain: 0.075, flight: (T, t) => 34 * t + 9 * t * t / L8}}),
  build() {
    makeSky(31, {nebulae: [{kind: "emission", at: {l: -22, b: 4}, size: 10}, {kind: "reflection", at: {l: 30, b: -10}, size: 6}], galaxies: 3, milkyWay: 0.6});
    // v13: a real galaxy of particles (stars, gas, dust, a bulge, some thickness) 2100 units ahead, tipped steeply so it
    // reads as a band; it comes nearer with the flight like the stars and clouds (no turn of its own)
    O.igal = spiralGalaxy({seed: 13, radius: 1000, arms: 2, wind: 2.6, brightness: 0.42, color: 1.35, bulge: 0.45, dust: 1.2, thickness: 1.4, stars: 200000, clouds: 2600});   // v13b: closer
    O.igal.object.rotation.set(-1.22, 0.0, 0.16); S.add(O.igal.object);
    O.icore = makeFlare(1, {streak: 0.4, rays: 0.0});
    O.hero = makeHero(1);
    O.stars = makeStarField(1100, [14, 220], 520, 11, {tints: [WHT, GLD, ROSE, CYN]});
    O.flare = makeFlare(1, {streak: 1.4, rays: 0.5});
    O.rings = makeShockRings(4, 128);
  },
  frame(T, t) {
    const p = clamp(t / L8), k = kick(T), blaze = Math.exp(-t / 0.8);
    const D = 52 - 26 * smootherstep(p);                                      // the hero comes from 52 to 22 units ahead
    O.hero.g.position.set(0.42 * D, 0.05 * D, -D);                          // in the right third; the title has the left
    updateHero(O.hero, T, Math.max(k, blaze), 1 + 0.6 * blaze);
    O.flare.position.copy(O.hero.g.position);
    setFlare(O.flare, mixColor(MAG, ORG, p), 0.18 + 2.4 * blaze + 0.18 * k, T * 0.05, 14 + 30 * blaze);
    updateShockRings(O.rings, AU.hits.kick, T, mixColor(MAG, ORG, p), {at: O.hero.g.position, r0: 4, r1: 40, life: 1.5, gain: 2.4, face: true, only: (x) => x < BAR - 0.01});
    updateStarField(O.stars, T, -(34 * t + 9 * t * t / L8), 0.6 + 2.4 * (1 - p), 0, 1);
    // v13: the galaxy ahead comes nearer by the same flight as the stars (from 1950 to about 1350 units): it grows, its
    // near side opens faster than its core
    const fl = 34 * t + 9 * t * t / L8;
    O.igal.object.position.set(40, -170, -1200 + fl);   // v13b: from 1200 to about 600 units: twice as big by the end
    O.icore.position.copy(O.igal.object.position);
    setFlare(O.icore, mixColor(GLD, WHT, 0.4), 0.12, 0, 200);
    const cx = Math.sin(T * 0.31) * 1.2, cy = Math.cos(T * 0.23) * 0.8;
    aimCamera(cx, cy, 0, cx * 0.4, cy * 0.4, -100, 0.04 * Math.sin(T * 0.17), 52);
    card.update(t);
    FX.bloom = 0.6; FX.flash = 0; FX.fade = smoothstep(0, 0.15, t);
  },
};

// ---- 02 tunnel (bars 9-16): rings of neon on every half beat rush past; snare rings far ahead, stab glints ----
MODES.tunnel = {
  atm: () => ({turn: [0.0, 0.008, 0.003], haze: {seed: 7, b: sc(VIO, 0.07), c: sc(CYN, 0.42), gain: 1.35, k: 4, lo: 0.4, l1c: MAG, l1m: 0.3},
    puffs: {n: 80, pal: [CYN, VIO, MAG, BLU], rad: [32, 170], depth: 560, size: 65, gain: 0.13, flight: (T) => 49 * T}}),
  build() {
    makeSky(7, {nebulae: [{kind: "emission", at: {l: 6, b: -3}, size: 12}, {kind: "reflection", at: {l: -18, b: 8}, size: 7}], brightness: 0.75});
    O.tun = new Glow(18 * 8, {px: 1.6, world: 0.12, halo: 1.7, haloGain: 0.4, max: 6});
    O.stars = makeStarField(1000, [18, 240], 560, 13, {tints: [WHT, CYN, MAG, GLD]});
    O.field = edgesOnlyField(makeCrystalField(26, [17, 46], 340, 8, [MAG, CYN, ORG, VIO], {gain: 1.4, s0: 0.6, s1: 1.4, kinds: 5}));
    grooveKit();
  },
  frame(T, t) {
    const v = 70, k = kick(T);
    updateTunnel(O.tun, T, BEAT / 2, (tk) => -(tk - T) * v - 4, 560, 15, (idx, tk) => {
      const on = idx % 2 === 0, bar = count(tk, BAR);
      return [mixColor(on ? PAL[bar % 3] : VIO, WHT, 0.45 * k), (on ? 1.5 : 0.6) * (1 + 1.8 * k), [6, 3, 8, 5][bar % 4]];
    });
    updateStarField(O.stars, T, -v * T * 0.7, 2.2, 0, 1);
    updateCrystalField(O.field, T, -v * T * 0.8, k, (b) => M.band(b, T), 0, 0.9, 14);
    grooveKitUpdate(T, V3.set(0, 0, -95), ORG, CYN, -90);
    aimCamera(Math.cos(T * 0.6) * 1.4, Math.sin(T * 0.47) * 1.2, 0, 0, 0, -120, 0.25 * Math.sin(T * 0.13) + 0.05 * T, 60);
    FX.bloom = 0.6; FX.flash = 0; FX.fade = 1;
  },
};

// ---- 03 lattice (bars 17-24): the acid line runs light down a twisting corridor; great rings turn far ahead ----
MODES.lattice = {
  atm: () => ({turn: [0.003, 0.008, 0.0], haze: {seed: 12, b: sc(MAG, 0.07), c: sc(VIO, 0.5), gain: 1.4, k: 3, lo: 0.4, l1c: CYN, l1m: 0.3},
    puffs: {n: 80, pal: [VIO, MAG, CYN], rad: [30, 170], depth: 520, size: 60, gain: 0.13, flight: (T) => 27.6 * T}}),
  build() {
    makeSky(19, {nebulae: [{kind: "emission", at: {l: -4, b: 2}, size: 9}], brightness: 0.8});
    O.lat = makeLattice(16, 22, 12, {world: 0.06});
    O.rings = makeRingStructure({radii: [34, 70, 118, 186]});   // v8: the outermost ring (280) taken out
    O.stars = makeStarField(900, [20, 260], 600, 17, {tints: [WHT, CYN, ROSE]});
    grooveKit();
  },
  frame(T, t) {
    const v = 46, k = kick(T), p = clamp(t / L8), dist = v * T;
    updateLattice(O.lat, T, -dist, 0, mixColor(CYN, MAG, 0.5 + 0.5 * Math.sin(T * 0.2)), (i, ahead) => 0.25 + 2.2 * acidEnv(T - ahead / 380) + 1.4 * k * Math.exp(-ahead / 130), 0.5);
    O.rings.g.position.set(0, 0, -520 + 120 * p);
    updateRingStructure(O.rings, T, (q) => q % 2 ? CYN : MAG, (q) => (0.5 + 0.5 * p) * (1 + 0.8 * k) * (q === 0 ? 1.3 : 1));
    updateStarField(O.stars, T, -dist * 0.6, 1.2, 0, 1);
    grooveKitUpdate(T, V3.set(0, 0, -110), CYN, MAG, -100);
    aimCamera(Math.sin(T * 0.32) * 2.2, Math.cos(T * 0.26) * 1.6, 0, Math.sin(T * 0.32) * 0.5, Math.cos(T * 0.26) * 0.4, -120, 0.06 * Math.sin(T * 0.22), 58);
    FX.bloom = 0.6; FX.flash = 0; FX.fade = 1;
  },
};

// ---- 05 build (bars 33-40): down a hot corridor faster and faster towards a white star; it fills the frame on bar 40 ----
MODES.build = {
  atm: () => ({turn: [0.0, 0.004, 0.006], haze: {seed: 37, b: sc(MAG, 0.08), c: sc(ORG, 0.5), gain: 1.8, k: 4, lo: 0.4, l1c: GLD, l1m: 0.35, l1p: 6},
    puffs: {n: 84, pal: [ORG, MAG, ROSE], rad: [30, 170], depth: 560, size: 60, gain: 0.13, flight: (T, t) => 0.6 * (40 * t + 90 * t * t / L8)}}),
  build() {
    makeSky(37, {nebulae: [{kind: "emission", at: {l: 0, b: 0}, size: 14}], brightness: 0.7});
    O.lat = makeLattice(16, 22, 12, {world: 0.06});
    O.tun = new Glow(16 * 8, {px: 1.5, world: 0.1, halo: 1.6, haloGain: 0.35, max: 5});
    O.stars = makeStarField(1000, [20, 260], 600, 19, {tints: [WHT, GLD, ORG, ROSE]});
    O.flare = makeFlare(1, {streak: 1.8, rays: 0.8});
    O.tes = makeTesseract({world: 0.4}); O.tes.scale.setScalar(9);
    grooveKit();
  },
  frame(T, t) {
    const p = clamp(t / L8), hot = p * p, dist = 40 * t + 90 * t * t / L8, v = 40 + 180 * p;   // v: d(dist)/dt
    // v9: the kick's pulse on the lattice and tunnel is calmed over bars 6-7, so the white lines around the camera don't read as flashes before the one flash into the wormhole
    const k = kick(T) * (1 - 0.8 * smoothstep(5 * BAR, 6 * BAR, t));
    updateLattice(O.lat, T, -dist, 0, mixColor(MAG, WHT, 0.1 + 0.6 * hot), (i, ahead) => smoothstep(10, 10 + 0.3 * v, ahead) * (0.3 + 0.5 * p + (1.4 + p) * k * Math.exp(-ahead / 140) + 1.2 * acidEnv(T - ahead / 420)), 0.5);   // near cells fade over ~0.3 s of flight: no 1-frame pops at speed
    const per = t < 4 * BAR ? BEAT : t < 6 * BAR ? BEAT / 2 : BEAT / 4, speed = 60 + 140 * hot;
    // rings that only exist at the finer spacings fade in over half a second when the spacing halves (no pop of new rings)
    const tier = (tk) => { const q = Math.round(tk / (BEAT / 4)); return q % 4 === 0 ? 1 : q % 2 === 0 ? smoothstep(4 * BAR, 4 * BAR + 0.5, t) : smoothstep(6 * BAR, 6 * BAR + 0.5, t); };
    updateTunnel(O.tun, T, per, (tk) => -(tk - T) * speed - 4, 520, 16, (idx, tk) => [mixColor(ORG, WHT, 0.3 * hot + 0.4 * k), tier(tk) * smoothstep(18, 18 + 0.35 * speed, (tk - T) * speed + 4) * (1.0 + 1.5 * hot) * (1 + 1.5 * k), [6, 8][idx % 2]]);
    updateStarField(O.stars, T, -dist * 0.6, 1 + 9 * hot, 0, 1);
    O.flare.position.set(0, 0, -420); O.tes.position.set(0, 0, -420);
    updateTesseract(O.tes, tesseractAngles(T * 0.6), mixColor(GLD, WHT, hot), 1.4 + 1.5 * k, 3 + 3 * k);
    setFlare(O.flare, mixColor(ORG, WHT, 0.3 + 0.7 * hot), 0.6 + 2.2 * hot + 0.3 * k, T * 0.12, 50 + 200 * hot);
    grooveKitUpdate(T, V3.set(0, 0, -100), MAG, GLD, -95, false);   // v9: no filled discs on the snare in the build (they read as white flashes)
    aimCamera(1.4 * Math.sin(T * 0.4), 1.2 * Math.cos(T * 0.31), 0, 0, 0, -100, 0.02 * t * t, 58 + 10 * hot);
    FX.bloom = 0.6 + 0.3 * hot; FX.fade = 1;
    FX.flash = 0;                                                               // v9: no flashes in the build; the one white flash is on the cut into the wormhole
  },
};

// ---- 06 drop (bars 41-48): a ray-traced wormhole (vidgen/space-phenomena) with a swarm of crystals round its mouth;
//      the kick lights the rim and the crystals; bars 46-48 pass through it to a richer sky on the far side ----
MODES.drop1 = {
  atm: () => ({skyTurn: true, turn: [0.0015, 0.007, 0.0], haze: {seed: 41, b: sc(VIO, 0.06), c: sc(MAG, 0.42), gain: 1.3, k: 3, lo: 0.4, over: true, l1: [0, 0, -1], l1c: ORG, l1m: 0.2},
    puffs: {n: 90, pal: [MAG, ORG, VIO, ROSE], rad: [30, 220], depth: 620, size: 80, gain: 0.17, center: [0, 0, 170], flight: (T) => 6 * T}}),
  build() {
    makeSky(41, {nebulae: [{kind: "emission", at: {l: 10, b: 6}, size: 10}, {kind: "reflection", at: {l: -30, b: -12}, size: 8}], brightness: 0.9, galaxies: 4});
    // the far side: a richer sky with a great emission nebula, seen inside the mouth and arrived under after the passage
    O.sky2 = spaceSky(R, {seed: 77, look: "rich", center: [0, 0, -1], pole: [0, 1, 0.1], brightness: 1.0, glare: 0.6, milkyWay: 1.4,
      nebulae: [{kind: "emission", at: {l: 0, b: 2}, size: 16}, {kind: "reflection", at: {l: 24, b: -8}, size: 8}, {kind: "emission", at: {l: -28, b: 10}, size: 9}], galaxies: 3});
    O.sky2.object.visible = false; O.sky2.object.traverse((o) => { o.renderOrder = -20; }); S.add(O.sky2.object);
    O.door = wormhole(R, {sky: O.sky, other: O.sky2, length: 4, rim: 1.2, rimColor: 0xff6ad0, glow: 1.0, lens: 6, quality: "fast", otherGain: 2.2});
    O.door.object.scale.setScalar(22); O.door.object.position.set(0, 0, -110); S.add(O.door.object);
    O.swarmG = new THREE.Group(); O.swarmG.position.copy(O.door.object.position); O.swarmG.rotation.set(0.3, 0, 0.2); S.add(O.swarmG);
    O.swarm = edgesOnly(makeCrystalSwarm(18, [70, 105], 17, [MAG, CYN, ORG, GLD, VIO], {gain: 1.5, world: 0.12, s0: 2.0, s1: 3.2, tilt: 0.15}));
    O.swarm.forEach((g) => O.swarmG.add(g));
    O.stars = makeStarField(700, [30, 300], 600, 23, {tints: [WHT, GLD, ROSE, MAG]});
    grooveKit();
  },
  frame(T, t) {
    const k = kick(T), c = O.door.object.position;
    // bars 41-45: a slow arc towards the mouth; bars 46-48: the passage, straight through, eased (no jolt, no zoom)
    const P0 = 5 * BAR, pass = smootherstep(clamp((t - P0) / (L8 - P0 - 0.05)));
    const leave = 1 - smoothstep(0.22, 0.42, pass);                             // this side's crystals, glints and near stars fade before the throat
    const away = 1 - smoothstep(0.58, 0.8, pass);                              // once through, the far mouth's rim fades (no ring left hanging)
    O.door.options.rim = (1.0 + 1.4 * k) * away;                                // the kick lights the mouth's rim only
    O.door.options.glow = (0.9 + 0.5 * k) * away;
    updateCrystalSwarm(O.swarm, T * 0.9, k, (b) => M.band(b, T), 1.3 * leave, 1);
    O.swarmG.visible = leave > 0.001;
    updateStarField(O.stars, T, -30 * T, 0.6, 0, 0.8 * leave);
    O.stars.visible = leave > 0.001;
    updateGlints(O.glints, AU.notes.stabs, T, {n: 14, life: 1.6, rise: 0.02, c: CYN, size: 2.4, gain: 4 * leave,
      place: (j) => { const a = hash(j, 1) * TAU, r = 60 + 30 * hash(j, 2); return [c.x + Math.cos(a) * r, c.y + Math.sin(a) * r * 0.5, c.z + 20 * (hash(j, 3) - 0.5)]; }});
    if (t < P0) {
      O.door.release();
      const q = smootherstep(clamp(t / P0)), a = -0.35 + 0.45 * q, d = 175 - 45 * q;
      aimCamera(c.x + Math.sin(a) * d, c.y + 14 * Math.cos(T * 0.12) + 6 * (1 - q), c.z + Math.cos(a) * d, c.x, c.y, c.z, 0.06 * Math.sin(T * 0.15) * (1 - q), 55);
      O.sky.object.visible = true; O.sky2.object.visible = false;
    } else {
      if (O.door.state.progress === null) {
        // start the passage from where the arc ended (the camera stays where it is; the aim is already the centre)
        const q = 1, a = -0.35 + 0.45 * q, d = 175 - 45 * q;
        O.door.passage(C, 0, {from: [c.x + Math.sin(a) * d, c.y + 14 * Math.cos((T - t + P0) * 0.12), c.z + Math.cos(a) * d]});
      }
      const st = O.door.passage(C, pass);
      if (Math.abs(C.fov - 55) > 1e-3) { C.fov = 55; C.updateProjectionMatrix(); }
      O.sky.object.visible = st.side > 0; O.sky2.object.visible = st.side < 0;    // under the other sky once through
    }
    FX.bloom = 0.6; FX.fade = 1;
    FX.flash = 1.1 * Math.exp(-t / 0.1);                                        // the one short white flash, on the cut into the wormhole
  },
};


// v10b (the haze moved against the stars, "going forward or backward?"): the stars, lattices and crystal
// fields now come towards the camera like the clouds and rings; one slow turn for everything (the camera's); the haze is
// fixed in the world and opens outward slowly with the flight; clouds no longer swirl; sideways moves slide, not turn.
// ======================================================================================================
// v10: the hazy finale (intense haze and no object near the camera). Four ideas in
// order: a nebula dive, a distant pulsar sweeping two thin beams through the fog, a green and violet haze, and the
// haze thinning to reveal a huge spiral galaxy that ends the piece. Every piece of geometry is hundreds of units
// away; lines are thin (pixel width, no world width); the kick lights only chosen far glow spots or the pulsar's core.
// ======================================================================================================
const AUR = color(0x3dffb0);
// far glow spots: soft wide dots; every third one answers the kick, the others breathe slowly
function makeSpots(n, seed, box) {
  const gl = new Glow(n, {px: 1.6, halo: 2.6, haloGain: 0.7, max: 14, order: 3}), base = [];
  for (let i = 0; i < n; i++) base.push({x: box[0] * (hash(i, seed) - 0.5) * 2, y: box[1] * (hash(i, seed + 1) - 0.5) * 2, z: -box[2] - box[3] * hash(i, seed + 2),
    c: [MAG, ORG, CYN, VIO, GLD, ROSE][i % 6], w: 4 + 5 * hash(i, seed + 3), ph: hash(i, seed + 4) * TAU, kick: i % 3 === 0});
  return {gl, base};
}
function updateSpots(sp, T, k, gain = 1, drift = [0, 0, 0]) {
  sp.base.forEach((b, i) => {
    sp.gl.dot(i, b.x + drift[0], b.y + drift[1], b.z + drift[2]);
    const breathe = 0.55 + 0.45 * Math.sin(T * 0.35 + b.ph);
    sp.gl.col(i, b.c, gain * (0.5 * breathe + (b.kick ? 1.6 * k : 0)), b.w);
  });
  sp.gl.flush();
}
// stars that fade in and out slowly, as if through drifting cloud
function starsThroughCloud(st, T, dist, gain, near = 40) {
  updateStarField(st, T, -dist, 0, 0, gain, near);   // v10b: towards the camera (see sky notes)
  const c = st.gl.c;
  for (let i = 0; i < st.base.length; i++) { const f = Math.pow(0.5 + 0.5 * Math.sin(T * (0.25 + 0.05 * (i % 5)) + i * 1.7), 2); c[i * 4] *= f; c[i * 4 + 1] *= f; c[i * 4 + 2] *= f; }
  st.gl.flush(false, true);
}

// ---- a pulsar: a hot core far away, its spin axis tipped, two thin beams sweeping round once every two bars ----
function makePulsar(at, axis, tilt) {
  const p = {at: new THREE.Vector3(...at), axis: new THREE.Vector3(...axis).normalize(), tilt, strands: 13};
  p.beams = new Glow(2 * p.strands * 6, {px: 1.0, halo: 3.0, haloGain: 0.6, max: 3, order: 4});
  p.core = makeFlare(1, {streak: 1.4, rays: 0.5}); p.core.position.copy(p.at);
  p.halo = makeFlare(1, {streak: 0.0, rays: 0.0}); p.halo.position.copy(p.at);
  // a basis around the spin axis
  p.u = new THREE.Vector3(0, 0, 1).cross(p.axis).normalize(); if (p.u.lengthSq() < 0.5) p.u.set(1, 0, 0); p.v = p.axis.clone().cross(p.u).normalize();
  return p;
}
const _b = new THREE.Vector3(), _o = new THREE.Vector3(), _e = new THREE.Vector3();
function updatePulsar(p, T, k, gain = 1, L = 1400) {
  const ang = TAU * T / (2 * BAR);                                             // one turn every two bars, steady (no jolt)
  const st = Math.sin(p.tilt), ct = Math.cos(p.tilt);
  for (let s = 0; s < 2; s++) {
    const sg = s ? -1 : 1;
    for (let j = 0; j < p.strands; j++) {
      const off = (j - (p.strands - 1) / 2) / ((p.strands - 1) / 2), da = off * 0.07;   // a fan of thin strands: a soft beam, widening away from the star
      const a = ang + da;
      _b.copy(p.axis).multiplyScalar(ct).addScaledVector(p.u, st * Math.cos(a)).addScaledVector(p.v, st * Math.sin(a)).multiplyScalar(sg).normalize();
      for (let q = 0; q < 6; q++) {                                             // six pieces along the beam, fading out into the fog
        _o.copy(p.at).addScaledVector(_b, 6 + L * q / 6); _e.copy(p.at).addScaledVector(_b, 6 + L * (q + 1) / 6);
        const i = (s * p.strands + j) * 6 + q;
        p.beams.seg(i, _o.x, _o.y, _o.z, _e.x, _e.y, _e.z);
        p.beams.col(i, mixColor(CYN, WHT, 0.4 - 0.35 * Math.abs(off)), gain * 0.3 * Math.exp(-off * off * 2.2) * Math.exp(-q * 0.45), 1 + 2.0 * (1 - Math.abs(off)) * (1 + q * 0.5));   // wider and softer down its length
      }
    }
  }
  p.beams.flush();
  setFlare(p.core, mixColor(CYN, WHT, 0.6), gain * (1.6 + 1.8 * k), T * 0.4, 150);   // the kick lights the core only
  setFlare(p.halo, mixColor(BLU, VIO, 0.4), gain * 0.45, 0, 420);
}

// ---- the galaxy of the ending: the same placement in both scenes, by song time, so the cut does not jump ----
const GAL_T0 = 152.5333333;
function galaxyBuild() {
  makeSky(83, {brightness: 0.45, milkyWay: 0.5, galaxies: 2});
  O.gal = spiralGalaxy({seed: 21, radius: 1000, arms: 2, wind: 2.8, brightness: 1.2, color: 1.35, bulge: 0.8, dust: 1.2, stars: 70000, clouds: 2600});
  S.add(O.gal.object);
  O.core = makeFlare(1, {streak: 0.8, rays: 0.3});
  O.stars = makeStarField(700, [40, 320], 800, 61, {tints: [WHT, GLD, CYN, ROSE]});
  O.spots = makeSpots(15, 91, [700, 300, 600, 500]);
}
function galaxyFrame(T, t, outro) {
  const q = clamp((T - GAL_T0) / (16 * BAR)), k = kick(T) * (outro ? 1 - clamp(t / (6 * BAR)) : 1);
  const D = 1700 - 350 * smootherstep(q);                                     // a slow glide towards it over both scenes
  O.gal.object.position.set(140, -60, -D);
  O.gal.object.rotation.set(-1.05, 0.12, 0.35); O.gal.object.rotateZ(0.018 * (T - GAL_T0));   // turning slowly
  const reveal = smootherstep(clamp((T - GAL_T0) / (3 * BAR)));
  O.gal.set({brightness: 0.25 + 1.05 * reveal});
  O.core.position.copy(O.gal.object.position);
  setFlare(O.core, mixColor(GLD, WHT, 0.4), (0.35 + 0.5 * reveal) * (1 + 0.5 * k), T * 0.05, 520);   // the kick: the galaxy's core flare only
  starsThroughCloud(O.stars, T, 14 * (T - GAL_T0), 0.8, 60);
  updateSpots(O.spots, T, k, 0.8 * (1 - 0.6 * q), [0, 0, 350 * smootherstep(q)]);   // v10b: nearer with the galaxy
  const cx = 8 * Math.sin(T * 0.09), cy = 5 * Math.cos(T * 0.07);
  // v10c: in the outro the view turns slowly right over its first 4 bars, so the galaxy's bright core settles in the
  // left third, away from the end card on the right (a smooth turn of the camera: everything turns together)
  const pan = outro ? 420 * smootherstep(clamp(t / (4 * BAR))) : 0;
  aimCamera(cx, cy, 0, 60 + pan + cx * 2, -25 + cy * 2, -1000, 0.03 * Math.sin(T * 0.05), 55);
}

MODES.nebula = {
  atm: () => ({turn: [0.001, 0.007, 0.002], haze: {seed: 61, b: sc(VIO, 0.06), c: sc(MAG, 0.55), gain: 1.7, k: 4, lo: 0.42, l1: [0.15, 0.05, -1], l1c: ORG, l1m: 0.5, l1p: 4, l2: [-0.6, 0.35, -0.5], l2c: CYN, l2m: 0.25},
    puffs: {n: 130, pal: [MAG, VIO, ORG, ROSE, CYN], rad: [40, 230], depth: 760, size: 85, gain: 0.14, flight: (T) => 52 * T, swirl: 0.018}}),
  build() {
    // the far side of the wormhole: the same rich sky with its pink nebula ahead, now dived into
    makeSky(77, {nebulae: [{kind: "emission", at: {l: 0, b: 2}, size: 18}, {kind: "reflection", at: {l: 24, b: -8}, size: 9}, {kind: "emission", at: {l: -28, b: 10}, size: 10}], brightness: 0.95, galaxies: 3});
    O.stars = makeStarField(1100, [40, 300], 760, 71, {tints: [WHT, GLD, ROSE, CYN, MAG]});
    O.spots = makeSpots(21, 31, [260, 150, 380, 420]);
    O.deep = makeFlare(1, {streak: 1.2, rays: 0.4}); O.deep.position.set(30, 10, -900);
    O.glints = new Glow(5 * 14, {px: 1.4, halo: 1.6, haloGain: 0.5});
  },
  frame(T, t) {
    const k = kick(T);
    starsThroughCloud(O.stars, T, 52 * T, 1.0, 45);
    updateSpots(O.spots, T, k, 1.6, [0, 0, 12 * (t - L8 / 2)]);   // v10b: they come slowly nearer with the flight
    setFlare(O.deep, mixColor(ORG, ROSE, 0.4), 0.9 + 0.3 * Math.sin(T * 0.3), T * 0.06, 260);
    updateGlints(O.glints, AU.notes.stabs, T, {n: 14, life: 1.8, rise: 0.02, c: ORG, size: 2.6, gain: 3,
      place: (j) => { const a = hash(j, 1) * TAU, r = 90 + 80 * hash(j, 2); return [Math.cos(a) * r, Math.sin(a) * r * 0.6, -260 - 200 * hash(j, 3)]; }});
    const cx = 7 * Math.sin(T * 0.13), cy = 4 * Math.cos(T * 0.11);
    aimCamera(cx, cy, 0, 30 * Math.sin(T * 0.05), 10 + 6 * Math.sin(T * 0.07), -500, 0.04 * Math.sin(T * 0.09), 55);
    FX.bloom = 0.62; FX.flash = 0; FX.fade = 1;
  },
};
const pulsarMode = (side) => ({
  atm: () => ({turn: [0.0, 0.005 * side, 0.002], haze: {seed: 71 + side, b: sc(BLU, 0.09), c: sc(VIO, 0.55), gain: 2.2, k: 3, lo: 0.36, l1: [0.12, 0.05, -1], l1c: CYN, l1m: 0.55, l1p: 5, l2: [-0.5, -0.2, -0.6], l2c: MAG, l2m: 0.2},
    puffs: {n: 130, pal: [BLU, VIO, CYN, MAG], rad: [40, 240], depth: 720, size: 95, gain: 0.2, flight: (T) => 26 * T, swirl: 0.012}}),
  build() {
    makeSky(63 + side, {nebulae: [{kind: "reflection", at: {l: 6, b: 3}, size: 14}, {kind: "emission", at: {l: -30, b: -6}, size: 9}], brightness: 0.7, galaxies: 3});
    O.pulsar = makePulsar([90, 25, -760], [0.62, 0.72, 0.31], 0.62);
    O.stars = makeStarField(900, [40, 300], 720, 81 + side, {tints: [WHT, CYN, BLU, VIO]});
    O.spots = makeSpots(15, 41 + side, [420, 200, 420, 400]);
    O.glints = new Glow(5 * 14, {px: 1.4, halo: 1.6, haloGain: 0.5});
  },
  frame(T, t) {
    const k = kick(T), p = clamp(t / L8);
    updatePulsar(O.pulsar, T, k, 1.0);
    starsThroughCloud(O.stars, T, 26 * T, 0.9, 45);
    updateSpots(O.spots, T, k * 0.6, 0.7);
    updateGlints(O.glints, AU.notes.stabs, T, {n: 14, life: 1.8, rise: 0.02, c: CYN, size: 2.6, gain: 3,
      place: (j) => { const a = hash(j, 5) * TAU, r = 120 + 120 * hash(j, 6); return [90 + Math.cos(a) * r, 25 + Math.sin(a) * r * 0.5, -620 - 150 * hash(j, 7)]; }});
    // the camera drifts across (scene 1 from the left, scene 2 round to the other side), always looking at the pulsar
    const x = side === 1 ? -170 + 120 * smootherstep(p) : 130 + 170 * smootherstep(p), y = side === 1 ? 0 : 30 + 20 * smootherstep(p);
    const ax = side === 1 ? x + 200 : x - 120, ay = side === 1 ? 25 : y - 15;   // v10b: the aim slides with the camera
    aimCamera(x, y + 6 * Math.sin(T * 0.1), 20 * Math.cos(T * 0.06), ax, ay, -760, 0.035 * Math.sin(T * 0.08), 52);
    FX.bloom = 0.62; FX.flash = 0; FX.fade = 1;
  },
});
MODES.pulsar1 = pulsarMode(1);
MODES.pulsar2 = pulsarMode(2);
// ---- 10 aurora (bars 73-80): green and violet haze, stars through the cloud, far glow spots, lead notes as glints high
//      up (v13 took out the aurora curtains for their sharp edges; the scene id keeps the name) ----
MODES.aurora1 = {
  atm: () => ({anchor: 124.8 + 8 * BAR, turn: [0.0, 0.003, 0.001], haze: {seed: 82, b: sc(BLU, 0.07), c: sc(AUR, 0.3), gain: 1.7, k: 2, lo: 0.36, l1: [0, 0.25, -1], l1c: AUR, l1m: 0.3, l1p: 4, l2: [0.4, 0.5, -0.6], l2c: VIO, l2m: 0.3},
    puffs: {n: 110, pal: [CYN, VIO, BLU, AUR], rad: [45, 240], depth: 700, size: 100, gain: 0.17, flight: (T) => 12 * T, swirl: 0.01}}),
  build() {
    makeSky(91, {nebulae: [{kind: "reflection", at: {l: -10, b: 12}, size: 12}], brightness: 0.55, milkyWay: 0.9, galaxies: 2});
    O.stars = makeStarField(800, [40, 300], 700, 93, {tints: [WHT, CYN, VIO]});
    O.spots = makeSpots(15, 52, [500, 120, 480, 300]);
    O.glints = new Glow(5 * 14, {px: 1.4, halo: 1.6, haloGain: 0.5});
  },
  frame(T, t) {
    starsThroughCloud(O.stars, T, 12 * T, 0.8, 45);
    updateSpots(O.spots, T, 0, 0.6);                                            // no kick: the spots only breathe
    updateGlints(O.glints, AU.notes.lead, T, {n: 14, life: 2.6, rise: 0.05, c: AUR, size: 3, gain: 2.5,
      place: (j) => { const a = hash(j, 8); return [-500 + 1000 * a, 40 + 120 * hash(j, 9), -560 - 200 * hash(j, 10)]; }});
    const tt = T - 124.8;
    aimCamera(-40 + 4 * tt, -10 + 0.4 * tt, 0, 40 + 4 * tt, 330 + 0.4 * tt, -800, 0.03 * Math.sin(T * 0.06), 58);   // a slow glide, looking up
    FX.bloom = 0.6; FX.flash = 0; FX.fade = 1;
  },
};
MODES.galaxy = {
  atm: () => ({anchor: GAL_T0 + 8 * BAR, turn: [0.0, 0.003, 0.001], hazeGain: (t) => 1 - 0.72 * smootherstep(clamp(t / (6 * BAR))),   // the haze thins: the reveal
    haze: {seed: 97, b: sc(VIO, 0.07), c: sc(VIO, 0.45), gain: 2.0, k: 3, lo: 0.36, l1: [0.25, -0.1, -1], l1c: GLD, l1m: 0.4, l1p: 4},
    puffs: {n: 120, pal: [MAG, VIO, GLD, ROSE], rad: [45, 240], depth: 700, size: 95, gain: 0.2, flight: (T) => 14 * T, swirl: 0}}),
  build() { galaxyBuild(); },
  frame(T, t) { galaxyFrame(T, t, false); FX.bloom = 0.6; FX.flash = 0; FX.fade = 1; },
};

MODES.outro = {
  atm: () => ({anchor: GAL_T0 + 8 * BAR, turn: [0.0, 0.003, 0.001], hazeGain: (t) => 0.28 - 0.08 * clamp(t / L8),
    haze: {seed: 97, b: sc(VIO, 0.07), c: sc(VIO, 0.45), gain: 2.0, k: 3, lo: 0.36, l1: [0.25, -0.1, -1], l1c: GLD, l1m: 0.4, l1p: 4},
    puffs: {n: 120, pal: [MAG, VIO, GLD, ROSE], rad: [45, 240], depth: 700, size: 95, gain: 0.2, flight: (T) => 14 * T, swirl: 0}}),
  build() { galaxyBuild(); },
  frame(T, t) {
    galaxyFrame(T, t, true);
    const fade = 1 - smoothstep(6 * BAR, 8 * BAR - 0.1, t);
    card.element.style.opacity = (card.update(t) * fade).toFixed(3);
    FX.bloom = 0.6; FX.flash = 0; FX.fade = fade;
  },
};

// ---- the cloud dome (v11): dense soft clouds from SkyDome's baked gas, drawn round the camera; used by calm3d ----
const CLOUD_VERT = /* glsl */`varying vec3 vD; void main(){ vD = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;
const CLOUD_FRAG = /* glsl */`
varying vec3 vD; uniform samplerCube uSky; uniform mat3 uM1, uM2;
uniform vec3 uMid, uHot, uRim, uLdir, uLcol; uniform float uLo, uHi, uOp, uGain, uLp;
void main(){
  vec3 d = normalize(vD);
  vec4 s1 = textureCube(uSky, uM1 * d), s2 = textureCube(uSky, uM2 * d);
  float dens = smoothstep(uLo, uHi, s1.r * 0.6 + s2.r * 0.4);          // two layers of the same baked gas, crossed
  float fil = s1.g * (0.4 + s2.g);
  float lit = pow(max(dot(d, uLdir), 0.0), uLp);                        // the side of the clouds facing the galaxy, lit warm
  float edge = dens * (1.0 - dens) * 4.0;                               // the thin borders of each cloud, round the gaps
  vec3 c = uMid * dens + uHot * dens * dens * (0.3 + 1.4 * fil) + uRim * edge * (0.3 + fil) + uLcol * lit * (0.04 + dens) * (0.5 + edge);
  float a = uOp * smoothstep(0.0, 1.0, dens);
  gl_FragColor = vec4(c * uGain, a);                                    // premultiplied: dims what is behind, adds its own light
}`;
function makeCloudDome(seed, o) {
  const h = new SkyDome(seed); h.turn(0, 0); h.mesh.visible = false;    // only its baked cube map is used
  const u = {uSky: {value: h.u.uSky.value}, uM1: {value: new THREE.Matrix3()}, uM2: {value: new THREE.Matrix3()},
    uMid: {value: o.mid.clone()}, uHot: {value: o.hot.clone()}, uRim: {value: o.rim.clone()}, uLdir: {value: new THREE.Vector3(...o.ldir).normalize()}, uLcol: {value: o.lcol.clone()},
    uLo: {value: o.lo}, uHi: {value: o.hi}, uOp: {value: o.op}, uGain: {value: 1}, uLp: {value: o.lp ?? 3}};
  const e = new THREE.Euler(), m4 = new THREE.Matrix4();
  u.uM1.value.setFromMatrix4(m4.makeRotationFromEuler(e.set(0.2, 0.6, 0.1)));
  u.uM2.value.setFromMatrix4(m4.makeRotationFromEuler(e.set(1.3, 2.1, 0.7)));
  const mat = new THREE.ShaderMaterial({uniforms: u, vertexShader: CLOUD_VERT, fragmentShader: CLOUD_FRAG, side: THREE.BackSide, depthTest: false, depthWrite: false,
    transparent: true, premultipliedAlpha: true, blending: THREE.NormalBlending});
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(3000, 3000, 3000), mat); mesh.frustumCulled = false; mesh.renderOrder = o.order ?? 10; S.add(mesh);
  return {mesh, u};
}
// a direction from yaw (left/right) and pitch (up/down), radians, looking down -z
const dirOf = (yaw, pitch) => [Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), -Math.cos(yaw) * Math.cos(pitch)];

// ---- the ring nebula's texture (v11): a ring of gas, teal inside and amber outside; ring3d draws it among its puffs ----
const RING_FRAG = /* glsl */`
varying vec2 vUv; uniform vec3 uTeal, uAmber, uRed, uCore; uniform float uGain, uSeed;
float h2(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7)) + uSeed) * 43758.5453); }
float vn(vec2 p){ vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(h2(i), h2(i + vec2(1, 0)), f.x), mix(h2(i + vec2(0, 1)), h2(i + vec2(1, 1)), f.x), f.y); }
float fbm(vec2 p){ float s = 0.0, a = 0.5; for (int i = 0; i < 4; i++){ s += a * vn(p); p = p * 2.03 + 7.1; a *= 0.5; } return s; }
void main(){
  vec2 p = vUv * 2.0 - 1.0;
  float ca = cos(0.55), sa = sin(0.55); p = vec2(ca * p.x - sa * p.y, sa * p.x + ca * p.y);
  vec2 q = vec2(p.x, p.y / 0.8);                                         // a little oval, like the real one
  float r = length(q), ang = atan(q.y, q.x);
  float n = fbm(q * 3.0 + 4.0), m = fbm(vec2(ang * 3.0, r * 9.0) + 11.0), f = fbm(q * 9.0 + 23.0);
  float w = 0.10 + 0.05 * n;
  float rr = r - 0.04 * (n - 0.5);
  float ring = exp(-pow((rr - 0.5) / w, 2.0)) * (0.3 + 1.1 * m * m + 0.35 * f);   // knots and streaks round the ring
  float inner = smoothstep(0.5, 0.0, r) * (0.10 + 0.16 * n + 0.08 * f);           // a faint teal fill
  float halo = exp(-pow((r - 0.78) / 0.15, 2.0)) * 0.16 * pow(fbm(vec2(ang * 5.0, r * 4.0) + 2.0) * fbm(q * 6.0 + 9.0) * 2.2, 2.0);   // wisps outside
  vec3 rc = mix(mix(uTeal, uCore, 0.35), uAmber, smoothstep(0.42, 0.62, rr));
  rc = mix(rc, uRed, smoothstep(0.6, 0.72, rr));
  vec3 c = uTeal * inner + rc * ring + uRed * halo;
  c *= smoothstep(1.0, 0.85, r);
  gl_FragColor = vec4(c * uGain, 1.0);
}`;
const FLARE_VERT_V11 = "varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }";

// =====================================================================================================================
// v12 (v11 felt like an image background being translated or zoomed, with no real sense of depth):
// both new scenes rebuilt as real 3D volumes the camera flies through. The sky itself stays still (nothing moves on its
// own: no galaxy spin, no cloud drift, no star streaks); depth comes only from the camera moving forward, so near wisps
// and stars pass by fast, mid layers slower, the galaxy and the deepest stars hardly move. No zoom (the view stays 50
// degrees), no 3D shapes: soft cloud sprites and points of light only, each fading smoothly by its distance from the
// camera (never popping at the near plane); additive light, so the drawing order never matters (no sorting flicker).
// =====================================================================================================================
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
const gauss = (i, s) => { const u = Math.max(1e-6, hash(i, s)), w = hash(i, s + 1); return Math.sqrt(-2 * Math.log(u)) * Math.cos(TAU * w); };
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

// ---- 04 calm (v12): a slow flight through still clouds towards a far galaxy ----
const CALM3_GAL = dirOf(0.04, 0.035), CALM3_V = 70, CALM3_D = 1940;   // v13b: 1940 -> 970 units, twice as big by the end   // v13: the galaxy 2700 units ahead (was 13000)                     // the galaxy's direction; the flight speed (units/s)
MODES.calm3d = {
  atm: () => ({turn: [0, 0, 0]}),
  build() {
    makeSky(23, {brightness: 0.5, milkyWay: 0.6, galaxies: 2});
    O.gal = spiralGalaxy({seed: 5, radius: 1100, arms: 2, wind: 2.6, brightness: 0.5, color: 1.3, bulge: 0.6, dust: 1.1, thickness: 1.3, stars: 220000, clouds: 3200});
    C.far = 30000; C.updateProjectionMatrix();
    O.gal.object.position.set(...CALM3_GAL.map((v) => v * CALM3_D)); O.gal.object.rotation.set(-1.0, 0.25, 0.5); S.add(O.gal.object);   // far, tilted, never turning
    O.core = makeFlare(1, {streak: 0.4, rays: 0.0}); O.core.position.copy(O.gal.object.position);
    // the deepest cloud: v11's still dome, thinner, a far backdrop with its gap round the galaxy
    O.clouds = makeCloudDome(29, {mid: sc(VIO, 0.09), hot: sc(mixColor(MAG, VIO, 0.35), 0.17), rim: sc(GLD, 0.04), lcol: sc(ORG, 0.22), ldir: CALM3_GAL, lp: 4, lo: 0.38, hi: 0.8, op: 0.7, order: -5});   // v13: behind the (now near) galaxy
    // the 3D clouds: banks at every depth along the way (z from -40 to -2600), thinner straight ahead and towards the
    // galaxy so it shows through; near ones beside the path, so they slide past the camera
    const L = [], warm = [ORG, GLD], cool = [VIO, MAG, ROSE, mixColor(MAG, VIO, 0.5)];
    const galAt = (x, y, depth) => Math.hypot(x - CALM3_GAL[0] / -CALM3_GAL[2] * depth, (y - CALM3_GAL[1] / -CALM3_GAL[2] * depth) * 1.6) / (80 + 0.35 * depth);
    for (let i = 0; i < 520; i++) {
      const near = i < 340;                                             // near banks along the way (we pass them), then far ones
      const depth = near ? 30 + 1500 * hash(i, 101) : 1300 + 2000 * hash(i, 101), z = -depth;
      const a = hash(i, 102) * TAU, r = near ? 55 + 360 * Math.pow(hash(i, 103), 1.3) : 220 + 0.6 * depth * Math.pow(hash(i, 103), 0.8);
      const x = Math.cos(a) * r * 1.5, y = Math.sin(a) * r * 0.75, ahead = depth - CALM3_V * L8 * 0.5;
      const isWarm = hash(i, 104) < 0.1;
      L.push({p: [x, y, z], s: near ? 90 + 140 * hash(i, 105) : 300 + 300 * hash(i, 105), c: (isWarm ? warm : cool)[i % (isWarm ? 2 : 4)].clone().multiplyScalar(0.6 + 0.4 * hash(i, 106)),
        g: (near ? 0.05 : 0.05) * (isWarm ? 1.1 : 1) * smoothstep(0.3, 1.1, galAt(x, y, Math.max(200, ahead)))});
    }
    O.puffs = makePuffVolume(L, 12);
    const SL = [], tints = [WHT, GLD, ROSE, CYN, WHT];
    for (let i = 0; i < 1400; i++) {
      const z = 60 - 4200 * hash(i, 201), depth = Math.max(10, -z), r = 20 + (60 + 0.7 * depth) * Math.sqrt(hash(i, 202)), a = hash(i, 203) * TAU;
      SL.push({p: [Math.cos(a) * r * 1.6, Math.sin(a) * r * 0.9, z], c: tints[i % 5], m: 0.3 + 1.4 * Math.pow(hash(i, 204), 2.6), w: 0.6 + 1.2 * Math.pow(hash(i, 205), 3)});
    }
    O.st3 = makeStars3D(SL); O.st3.gl.mesh.renderOrder = 20;
    O.back = makeStarShell(900, 16000, 20000, 125, {tints: [WHT, GLD, ROSE, CYN]});
  },
  frame(T, t) {
    const p = clamp(t / L8), k = kick(T);
    // forward at an even pace, drifting a touch right and up; the view eases a little towards the galaxy (steering)
    // v13: the flight heads straight at the galaxy (2700 -> about 1730 units away), so it grows and opens up; a faint
    // sway, the view held a touch above and left of its core
    const f = CALM3_V * t, cx = CALM3_GAL[0] * f + 10 * Math.sin(0.5 + t * 0.09), cy = CALM3_GAL[1] * f + 5 * Math.sin(t * 0.07), cz = CALM3_GAL[2] * f;
    const G = O.gal.object.position;
    aimCamera(cx, cy, cz, G.x - 0.05 * (G.z - cz), G.y - 0.06 * (G.z - cz), G.z, 0.03 - 0.03 * p, 50);
    O.clouds.mesh.position.copy(C.position);
    updatePuffVolume(O.puffs, 1, 3600);
    updateStars3D(O.st3, 1, 3400);
    setFlare(O.core, mixColor(GLD, WHT, 0.45), (0.3 + 0.06 * pad(T)) * (1 + 0.2 * k), 0, 240);   // the kick: the galaxy's core only, softly
    FX.bloom = 0.55; FX.flash = 0; FX.fade = 1;
  },
};

// ---- 11 ring (v12): a ring nebula built of gas at many depths; the camera flies towards it and into its outer threads ----
const RING3_C = [40, 30, -1650], RING3_V = 70;
MODES.ring3d = {
  atm: () => ({turn: [0, 0, 0], haze: {seed: 103, b: sc(BLU, 0.05), c: sc(CYN, 0.18), gain: 0.8, k: 3, lo: 0.42, l1: [0.02, 0.02, -1], l1c: CYN, l1m: 0.12, l1p: 6, l2: [-0.5, 0.4, -0.6], l2c: VIO, l2m: 0.18}}),
  build() {
    makeSky(97, {brightness: 0.55, milkyWay: 0.55, galaxies: 2});
    C.far = 30000; C.updateProjectionMatrix();
    O.back = makeStarShell(1100, 12000, 16000, 141, {tints: [WHT, CYN, GLD, BLU]});
    // the nebula's frame: the ring lies in a plane tipped 0.5 rad back and 0.3 rad round, its long axis 300 units
    const grp = new THREE.Group(); grp.position.set(...RING3_C); grp.rotation.set(0.5, 0.3, 0.0); grp.updateMatrixWorld(true);
    const RC = Math.cos(0.55), RS = Math.sin(0.55);   // the shader's oval turned 0.55 rad in its plane; the sprites follow it
    const at = (x, y, z) => new THREE.Vector3(x, y, z).applyMatrix4(grp.matrixWorld).toArray();
    const L = [], TEAL = color(0x2ee6d0), PALE = color(0xbff7f0), AMB = color(0xffa040), RED = color(0xff5a3c);
    for (let i = 0; i < 900; i++) {                                     // the ring: knots of gas round an oval, some depth to it
      const a = hash(i, 301) * TAU, rr = 1 + 0.11 * gauss(i, 302), R = 300;
      const x0 = Math.cos(a) * R * rr, y0 = Math.sin(a) * R * 0.8 * rr, z = 45 * gauss(i, 304), x = RC * x0 + RS * y0, y = -RS * x0 + RC * y0;
      const u = clamp((rr - 0.86) / 0.28), knot = 0.4 + 1.2 * Math.pow(hash(i, 305), 3);
      L.push({p: at(x, y, z), s: 60 + 70 * hash(i, 306), c: mixColor(mixColor(PALE, TEAL, 0.4), AMB, smoothstep(0.25, 0.75, u)), g: 0.035 * knot});
    }
    for (let i = 0; i < 220; i++) {                                     // the faint teal fill inside it
      const a = hash(i, 311) * TAU, r = 250 * Math.sqrt(hash(i, 312));
      L.push({p: at(Math.cos(a) * r, Math.sin(a) * r * 0.8, 60 * gauss(i, 313)), s: 120 + 90 * hash(i, 314), c: TEAL.clone(), g: 0.012 + 0.012 * hash(i, 315)});
    }
    for (let i = 0; i < 420; i++) {                                     // red and amber threads all round it, out to ~1100 units, also towards us
      const zz = 2 * hash(i, 321) - 1, q = Math.sqrt(1 - zz * zz), a = hash(i, 322) * TAU, r = 420 + 700 * Math.pow(hash(i, 323), 1.4);
      const v = [Math.cos(a) * q, Math.sin(a) * q, zz];
      L.push({p: at(v[0] * r, v[1] * r * 0.85, v[2] * r), s: 90 + 140 * hash(i, 324), c: mixColor(RED, AMB, 0.3 * hash(i, 325)), g: (0.018 + 0.022 * hash(i, 326)) * (1 - 0.5 * clamp((r - 420) / 700))});
    }
    O.puffs = makePuffVolume(L, 12);
    // under the knots, v11's soft ring of gas as one layer in the ring's own tipped plane (so it foreshortens and grows
    // in perspective as we near it)
    const rmat = new THREE.ShaderMaterial({vertexShader: FLARE_VERT_V11, fragmentShader: RING_FRAG, transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
      uniforms: {uTeal: {value: color(0x2ee6d0).multiplyScalar(0.9)}, uAmber: {value: color(0xffa040).multiplyScalar(0.95)}, uRed: {value: color(0xff5a3c).multiplyScalar(0.7)},
        uCore: {value: color(0xe8fbff)}, uGain: {value: 0.3}, uSeed: {value: 3.7}}});
    O.ringPlane = new THREE.Mesh(new THREE.PlaneGeometry(1200, 1200), rmat); O.ringPlane.renderOrder = 10; O.ringPlane.frustumCulled = false; grp.add(O.ringPlane); S.add(grp);
    const SL = [], tints = [WHT, CYN, GLD, BLU, WHT];
    for (let i = 0; i < 1500; i++) {
      const z = 60 - 3400 * hash(i, 401), depth = Math.max(10, -z), r = 20 + (60 + 0.75 * depth) * Math.sqrt(hash(i, 402)), a = hash(i, 403) * TAU;
      SL.push({p: [Math.cos(a) * r * 1.6, Math.sin(a) * r * 0.9, z], c: tints[i % 5], m: 0.3 + 1.4 * Math.pow(hash(i, 404), 2.6), w: 0.6 + 1.2 * Math.pow(hash(i, 405), 3)});
    }
    O.st3 = makeStars3D(SL); O.st3.gl.mesh.renderOrder = 20;
    O.star = makeFlare(1, {streak: 0.35, rays: 0.0}); O.star.position.set(...RING3_C); O.star.renderOrder = 14;
  },
  frame(T, t) {
    const p = clamp(t / L8);
    // forward at an even pace from 1650 to about 680 units from the nebula's heart, the view held on it
    const cz = -RING3_V * t, cx = 10 * Math.sin(t * 0.08), cy = 4 * Math.sin(0.4 + t * 0.06);
    aimCamera(cx, cy, cz, RING3_C[0] * 0.9, RING3_C[1] * 0.9, RING3_C[2], 0.02 * Math.sin(0.3 + t * 0.05), 50);
    updatePuffVolume(O.puffs, 0.9 + 0.15 * smootherstep(p), 3200);   // the build lifts the light, smoothly (no beat)
    updateStars3D(O.st3, 1, 3500);
    setFlare(O.star, mixColor(WHT, CYN, 0.15), 1.3, 0, 60);          // fixed size in space: it grows as we come nearer
    FX.bloom = 0.55; FX.flash = 0; FX.fade = 1;
  },
};

export async function load(ctx) {
  mode = ctx.data.mode; M = ctx.music; t0 = M.t0; W = ctx.width; H = ctx.height;
  AU = trackArrays(M, {hits: HITS, notes: NOTES});
  document.documentElement.style.background = "#000"; document.body.style.background = "#000"; document.body.style.margin = "0"; document.body.style.overflow = "hidden";
  R = new THREE.WebGLRenderer({canvas: ctx.canvas, antialias: false, powerPreference: "high-performance"});
  R.setPixelRatio(1); R.setSize(W, H, false); R.setClearColor(0x000000, 1);
  S = new THREE.Scene();
  C = new THREE.PerspectiveCamera(55, W / H, 0.5, 6000);
  setStage({renderer: R, scene: S, camera: C, width: W, height: H});
  MODES[mode].build();
  atmosphere(MODES[mode].atm());
  // three-finish: ACES, bloom on highlights only, no FXAA (it breaks the stars), fine grain, a vignette, a warm grade
  fin = new Finish(R, S, C, ctx, {update: (tt) => { skyDrift(t0 + tt, tt); MODES[mode].frame(t0 + tt, tt); atmosUpdate(t0 + tt, tt); }, toneMapping: "aces", antialias: "none", grain: 0.022, fringe: 0.4,
    exposure: () => FX.exposure, fade: () => FX.fade,
    bloom: () => ({strength: FX.bloom, radius: 0.6, threshold: 0.85, scale: 0.5}),
    flash: () => ({amount: FX.flash, color: [1, 0.93, 0.95]}),
    grade: {saturation: 1.18, contrast: 1.06, temperature: 0.04},
    vignette: {amount: 0.35, inner: 0.35, outer: 1.25},
    dof: false});   // v10: no depth of field (its blur made the breakdown's near edges look thick)
  if (mode === "intro") card = await titleCard(ctx, {title: "WORMHOLE DRIVE", subtitle: "a techno flight through space", side: "left", settle: 0, size: 5.4, tracking: 0.2, subSize: 2.15, subTracking: 0.26,
    start: 0.5 * BAR, fadeIn: 1.0 * BAR, hold: 4.0 * BAR, fadeOut: 1.5 * BAR, shade: 0.7,
    color: "#fff6ee", subColor: "#ffb3dc", accent: "#ff8c1a", glow: "rgba(255,47,168,.45)"});
  if (mode === "intro") {
    // v8: the key and tempo on the opening card (a line like the subtitle, under it; it fades with the card)
    const sub = document.querySelector('[data-vidgen-id="title-card"] .vg-card-sub');
    if (sub) { const d = sub.cloneNode(false); d.textContent = "B minor \u00b7 138 BPM"; d.style.color = "#7ff5e2"; d.style.marginTop = "0.9em"; sub.after(d); }
  }
  // v10c: the tool's credit and link as on Parallel Space's end card (subtitle "Made with schu-video-generator", the
  // project's link, the card from bar 3 of the scene); a deeper shade and a dark halo under every line so the
  // type reads over the bright galaxy (which the camera turns away from the card, see galaxyFrame)
  if (mode === "outro") {
    card = await endCard(ctx, {title: "WORMHOLE DRIVE", subtitle: "Made with schu-video-generator", link: "https://github.com/joaopauloschuler/schu-video-generator",
      side: "right", size: 4.4, tracking: 0.22, lineSize: 2.1, start: 3 * BAR, settle: 0, shade: 0.9, lines: ["An original techno score in space."],
      color: "#fff6ee", accent: "#ff8c1a", glow: "rgba(31,240,208,.4)", lineColor: "#ffc9e6"});
    const dark = "0 0 0.18em rgba(0,0,0,.95), 0 0 0.6em rgba(0,0,0,.85), 0 0 1.4em rgba(0,0,0,.6)";
    card.element.querySelectorAll(".vg-card-sub, .vg-card-link, .vg-card-line").forEach((d) => { d.style.textShadow = dark; });
    const ti = card.element.querySelector(".vg-card-title"); if (ti) ti.style.textShadow = dark + ", 0 0 1.6em rgba(31,240,208,.35)";
  }
}

export function frame(t, ctx) { fin.render(t); }
