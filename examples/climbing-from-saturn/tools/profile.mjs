// profile.mjs: the route's numbers from the page's own tables (the "pure" block of extensions/climb.js), no browser.
//   node tools/profile.mjs                 the route table: time, bar, height, pressure, latitude, distance from the
//                                          planet's middle, distance under the ring plane, speed
//   node tools/profile.mjs --every 5       a line every 5 seconds (default: every bar line that matters)
//   node tools/profile.mjs --layers        the layers' heights and pressures
//   node tools/profile.mjs --smooth        the camera's largest turn and change of speed per frame (a jump would show)
//   node tools/profile.mjs --sun           where the Sun stands on the 1920x1080 frame, every 2 seconds (off: outside it)
// Heights are from the 1-bar level (positive up); the pressure and temperature from the page's profile.
import {readFileSync} from "node:fs";
import {fileURLToPath} from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
const js = readFileSync(path.join(here, "..", "extensions", "climb.js"), "utf8");
const block = js.slice(js.indexOf("// ---------- pure: begin"), js.indexOf("// ---------- pure: end")).replace(/export /g, "");
const P = new Function(`${block}\nreturn {BAR, BARS, RS, heightAt, pressureAt, heightOf, tempAt, pose, LAYERS, H1, R1, outerShare, SUN_PLACE, SUN_RADIUS, SHOTS};`)();

const args = process.argv.slice(2), FPS = 30, RAD = Math.PI / 180;
const km = (z) => `${(z / 1000).toFixed(z < 1e6 ? 1 : 0)} km`;
const bar = (p) => !(p > 0) ? "—" : p >= 0.1 ? `${p.toFixed(2)} bar` : p >= 1e-3 ? `${(p * 1000).toFixed(1)} mbar` : `${(p * 1e6).toFixed(1)} µbar`;
const mmss = (t) => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, "0")}`;

if (args.includes("--layers")) {
  console.log(`scale height at 1 bar here: ${(P.H1 / 1000).toFixed(1)} km; the 1-bar level ${(P.R1 / 1000).toFixed(0)} km from the middle at 30 N`);
  for (const [k, l] of Object.entries(P.LAYERS)) console.log(`${l.name.padEnd(30)} ${km(l.base).padStart(10)} (${bar(P.pressureAt(l.base))}) to ${km(l.top).padStart(10)} (${bar(P.pressureAt(l.top))})`);
  for (const p of [20, 10, 5.7, 5, 3, 2, 1.8, 1, 0.5, 0.3, 0.1, 0.01, 0.001, 1e-4, 1e-5, 1e-6]) console.log(`  ${bar(p).padStart(10)}  ${km(P.heightOf(p)).padStart(10)}  ${P.tempAt(p).toFixed(0)} K (${(P.tempAt(p) - 273.15).toFixed(0)} °C)`);
} else if (args.includes("--sun")) {
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const norm = (a) => { const l = Math.hypot(...a); return a.map((x) => x / l); };
  for (let T = 0; T <= P.BARS * P.BAR; T += 2) {
    const p = P.pose(T), f = p.forward, right = norm(cross(f, p.up)), up = cross(right, f), s = P.SUN_PLACE;
    const z = dot(s, f), th = Math.tan(p.fov * RAD / 2), x = dot(s, right) / z / (th * 1920 / 1080), y = dot(s, up) / z / th;
    const on = z > 0 && Math.abs(x) <= 1 && Math.abs(y) <= 1;
    console.log(`${mmss(T).padStart(6)}  ${on ? `(${(960 + x * 960).toFixed(0)}, ${(540 - y * 540).toFixed(0)})` : "off"}`);
  }
} else if (args.includes("--smooth")) {
  // the forward vector's turn and the height's rate of change, frame to frame
  let worst = {turn: 0, at: 0}, accel = {v: 0, at: 0}, prev = null, prevRate = null;
  for (let f = 0; f <= P.BARS * P.BAR * FPS; f++) {
    const T = f / FPS, p = P.pose(T);
    if (prev) {
      const ang = (a, b) => Math.acos(Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2])) / RAD;
      const turn = Math.max(ang(p.forward, prev.forward), ang(p.up, prev.up)); if (turn > worst.turn) worst = {turn, at: T};
      const rate = Math.log(Math.abs(p.z) + 1e3) - Math.log(Math.abs(prev.z) + 1e3);
      if (prevRate !== null && Math.abs(rate - prevRate) > accel.v) accel = {v: Math.abs(rate - prevRate), at: T};
      prevRate = rate;
    }
    prev = p;
  }
  console.log(`largest turn of the camera (its aim or its up) in one frame: ${worst.turn.toFixed(3)} degrees at ${mmss(worst.at)}`);
  console.log(`largest change of the climb's rate (log height) between frames: ${accel.v.toExponential(2)} at ${mmss(accel.at)}`);
} else {
  const every = args.includes("--every") ? Number(args[args.indexOf("--every") + 1]) : null;
  const marks = [0, 8, 14, 22, 24.5, 26.5, 29, 30.5, 31.5, 32.5, 33.5, 34.2, 35, 36, 37.5, 38.5, 42, 44, 46, 50, 54];
  const times = every ? Array.from({length: Math.floor(P.BARS * P.BAR / every) + 1}, (_, i) => i * every) : marks.map((b) => b * P.BAR);
  const dist = (m) => m >= 1e6 ? `${(m / 1e3).toFixed(0)} km` : m >= 1e3 ? `${(m / 1e3).toFixed(1)} km` : `${m.toFixed(0)} m`;
  console.log("  time    bar   height (1 bar)   pressure     lat   from the middle   under the ring plane   speed        outer  fov");
  for (const T of times) {
    const ps = P.pose(T), q = P.pose(T + 1 / FPS), z = ps.z, p = z < 900e3 ? P.pressureAt(z) : NaN;
    const r = Math.hypot(...ps.P) * P.RS, v = Math.hypot(...q.centre.map((x, i) => x - ps.centre[i])) * FPS;
    console.log(`${mmss(T).padStart(6)}  ${(T / P.BAR + 1).toFixed(1).padStart(5)}  ${km(z).padStart(15)}  ${bar(p).padStart(10)}  ${ps.lat.toFixed(1).padStart(6)}  ${dist(r).padStart(15)}  ${dist(ps.under).padStart(19)}   ${(v >= 1e3 ? (v / 1e3).toFixed(1) + " km/s" : v.toFixed(1) + " m/s").padStart(12)}  ${P.outerShare(z).toFixed(2).padStart(5)}  ${ps.fov.toFixed(0).padStart(3)}`);
  }
}
