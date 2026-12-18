// sun_cuts.mjs: where the Sun stands on screen (pixels of the 1920x1080 frame) on the last frame before every cut and
// the first frame after it, from the page's own tables and camera (the "pure" block of extensions/sunrise.js).
//   node tools/sun_cuts.mjs            (from the project folder)
//   node tools/sun_cuts.mjs --every 2  (also a line every 2 seconds through every shot)
// x from the left, y from the top; "off" when the Sun is behind the camera or outside the frame. Venus draws no disc
// (its light is the overcast), so its row says so; a Sun under its visible horizon (VISITS[...].clears) is not seen.
import {readFileSync} from "node:fs";
import {fileURLToPath} from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
const js = readFileSync(path.join(here, "..", "extensions", "sunrise.js"), "utf8");
const bar = js.match(/export const BAR = ([^,]+),/)[1];
const block = js.slice(js.indexOf("// ---------- pure: begin"), js.indexOf("// ---------- pure: end"))
  .replace(/export /g, "");
const {VISITS, SHOTS, aim, sunElev, BAR} = new Function(`const BAR = ${bar};\n${block}\nreturn {VISITS, SHOTS, aim, sunElev, BAR};`)();

const W = 1920, H = 1080, FPS = 30, RAD = Math.PI / 180;
const sunDirection = (e, a) => [Math.cos(e * RAD) * Math.sin(a * RAD), Math.sin(e * RAD), -Math.cos(e * RAD) * Math.cos(a * RAD)];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const norm = (a) => { const l = Math.hypot(...a); return a.map((x) => x / l); };

// the Sun on screen at shot-relative frame `f` of shot `key`
function sunAt(key, f) {
  const sh = SHOTS[key], v = VISITS[sh.visit], dur = sh.bars * BAR, t = f / FPS, T = sh.bar * BAR + t;
  const a = aim(sh, t / dur), e = sunElev(v, T);
  const h = a.head * RAD, p = a.pitch * RAD;
  const fw = [Math.sin(h) * Math.cos(p), Math.sin(p), -Math.cos(h) * Math.cos(p)];
  const right = norm(cross(fw, [0, 1, 0])), up = cross(right, fw);
  const s = sunDirection(e, v.az), z = dot(s, fw);
  const ty = Math.tan(a.fov * RAD / 2), tx = ty * W / H;
  const nx = dot(s, right) / z / tx, ny = dot(s, up) / z / ty;
  const px = (nx + 1) / 2 * W, py = (1 - ny) / 2 * H;
  const on = z > 0 && Math.abs(nx) <= 1 && Math.abs(ny) <= 1;
  return {T, e, px, py, on, lamp: !!v.lamp, under: v.clears !== undefined && e < v.clears};
}
const fmt = (r) => r.lamp ? "no disc (Venus: the overcast is the light)" :
  `${r.on ? "" : "off "}${r.under ? "under the horizon, not seen, " : ""}(${r.px.toFixed(0)}, ${r.py.toFixed(0)}) px, the Sun ${r.e >= 0 ? "+" : ""}${r.e.toFixed(2)} deg`;
const clock = (T) => `${Math.floor(T / 60)}:${(T % 60).toFixed(2).padStart(5, "0")}`;

const keys = Object.keys(SHOTS).sort((a, b) => SHOTS[a].bar - SHOTS[b].bar);
const every = process.argv.includes("--every") ? Number(process.argv[process.argv.indexOf("--every") + 1]) : 0;
console.log(`${keys.length} shots, ${keys.length - 1} cuts (frames at ${FPS} fps; the frame is ${W}x${H})`);
for (let i = 0; i + 1 < keys.length; i++) {
  const A = keys[i], B = keys[i + 1], n = Math.round(SHOTS[A].bars * BAR * FPS);
  const a = sunAt(A, n - 1), b = sunAt(B, 0);
  const same = VISITS[SHOTS[A].visit] === VISITS[SHOTS[B].visit];
  const seen = (r) => !r.lamp && r.on && !r.under;
  const jump = seen(a) && seen(b) ? `, jump ${Math.hypot(a.px - b.px, a.py - b.py).toFixed(1)} px` : "";
  console.log(`cut ${i + 1} at ${clock(b.T)} (bar ${SHOTS[B].bar + 1})${same ? " inside one world" : ""}: ${A} last frame ${fmt(a)} | ${B} first frame ${fmt(b)}${jump}`);
}
if (every) for (const k of keys) {
  const n = Math.round(SHOTS[k].bars * BAR * FPS);
  for (let f = 0; f < n; f += Math.round(every * FPS)) console.log(`  ${k} +${(f / FPS).toFixed(1)} s: ${fmt(sunAt(k, f))}`);
  console.log(`  ${k} last: ${fmt(sunAt(k, n - 1))}`);
}
