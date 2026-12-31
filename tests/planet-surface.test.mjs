import {test} from "node:test";
import assert from "node:assert/strict";
import {
  VERSION, MARS_RADIUS, MARS_SEED, MARS_SITES, onGlobe, latLon, headingVector, tangentFrame,
  offsetDirection, distance, advance, faceDirection, cubeFace, marsHeight, marsSurface, marsGround,
} from "../src/vidgen/data/web/modules/planet-surface.js";

const dot = (a, b) => a.reduce((sum, n, i) => sum + n*b[i], 0);
const near = (a, b, eps = 1e-12) => assert.ok(Math.abs(a-b) < eps, `${a} ≈ ${b} within ${eps}`);
const vector = (a, b, eps) => a.forEach((x, i) => near(x, b[i], eps));

test("space-bodies meridians and space-land tangent axes", () => {
  assert.equal(MARS_RADIUS, 3389500);
  vector(onGlobe(0, 0), [1, 0, 0]);
  vector(onGlobe(0, 90), [0, 0, -1]);
  vector(onGlobe(90, 12), [0, 1, 0]);
  vector(tangentFrame([1, 0, 0]).south, [0, -1, 0]);
  for (const lat of [-90, -56, 0, 41, 89.999999, 90]) {
    for (const lon of [-170, 35, 179.99]) {
      const up = onGlobe(lat, lon);
      vector(latLon(up), [lat, Math.abs(lat) === 90 ? 0 : lon]);
      const {east, north, south} = tangentFrame(up);
      vector(headingVector(up, 90), east);
      vector(headingVector(up, 180), south);
      near(dot(east, north), 0);
      near(dot(north, up), 0);
      near(dot(east, up), 0);
      near(dot(north, north), 1);
      near(dot(east, east), 1);
    }
  }
});

test("all twelve edges and eight corners share directions, heights and materials", () => {
  const seams = new Map(), samples = [-1, -0.729, 0, 0.729, 1];
  for (let face = 0; face < 6; face++) {
    for (const u of samples) for (const v of samples) {
      const up = faceDirection(face, u, v);
      near(dot(up, up), 1);
      const hit = cubeFace(up);
      vector(faceDirection(hit.face, hit.u, hit.v), up);
      if (Math.max(Math.abs(u), Math.abs(v)) < 1) {
        assert.equal(hit.face, face);
        vector([hit.u, hit.v], [u, v]);
        continue;
      }
      const key = up.join(",");
      if (!seams.has(key)) seams.set(key, []);
      seams.get(key).push(marsSurface(up));
      const inside = faceDirection(face, u*(1-1e-10), v*(1-1e-10));
      near(marsHeight(inside), marsHeight(up), 0.001);
    }
  }
  const groups = [...seams.values()];
  assert.equal(groups.filter(g => g.length === 3).length, 8);
  assert.equal(groups.filter(g => g.length === 2).length, 12*3);
  for (const group of groups) for (const sample of group) assert.deepEqual(sample, group[0]);
  vector(faceDirection(0, 1, 1), [1, -1, -1].map(x => x/Math.sqrt(3)));
});

test("height and normals meet across the dateline and the two poles", () => {
  for (const lat of [-89, 0, 47]) {
    const a = marsGround(onGlobe(lat, 180)), b = marsGround(onGlobe(lat, -180));
    near(a.height, b.height, 1e-8);
    vector(a.normal, b.normal, 1e-8);
  }
  for (const sign of [-1, 1]) {
    const pole = marsGround(onGlobe(sign*90, 0));
    for (const lon of [0, 35, 141, -158]) {
      const nearPole = marsGround(onGlobe(sign*(90-1e-9), lon));
      near(nearPole.height, pole.height, 1e-4);
      vector(nearPole.normal, pole.normal, 1e-4);
    }
  }
});

test("submetre offsets and signed travel stay precise across a pole", () => {
  for (const up of [onGlobe(90, 0), onGlobe(-18, 179.9999999), faceDirection(3, 1, 1)]) {
    const to = offsetDirection(up, 0.06, -0.08);
    near(distance(up, to), 0.1, 1e-8);
    near(distance(up, offsetDirection(up, 0, 0)), 0, 1e-8);
    const forward = headingVector(up, Math.atan2(3, -4) * 180 / Math.PI);
    const next = advance(up, forward, 0.1);
    vector(next.up, to);
    vector(advance(next.up, next.forward, -0.1).up, up);
  }
  const start = onGlobe(89, 0);
  const over = advance(start, headingVector(start, 0), Math.PI*MARS_RADIUS/90);
  vector(over.up, onGlobe(89, 180));
  vector(over.forward, tangentFrame(over.up).south);
});

test("transported heading follows one tilted great circle through a full revolution", () => {
  const origin = onGlobe(23, -143), bearing = headingVector(origin, 68);
  let up = origin, forward = bearing;
  const steps = 8000, half = Math.PI*MARS_RADIUS;
  for (let i = 1; i <= steps; i++) {
    ({up, forward} = advance(up, forward, 2*half/steps));
    if (i === steps/2) near(distance(origin, up), half, 1e-5);
  }
  near(distance(origin, up), 0, 1e-5);
  near(dot(up, forward), 0);
  near(dot(forward, forward), 1);
  vector(forward, bearing, 1e-11);
});

test("a version and seed reproduce the same metre heights independent of order and buffers", () => {
  assert.equal(VERSION, 1);
  const up = onGlobe(0, 0), buffer = {};
  const a = marsSurface(up);
  near(a.height, 84.533452689, 1e-6);
  near(marsHeight(up, 1234), -976.626299145, 1e-6);
  const dest = [0, 0, 0];
  for (let i = 0; i < 300; i++) {
    const p = faceDirection(i%6, Math.sin(i), Math.cos(17*i), dest);
    assert.equal(p, dest);
    assert.equal(marsSurface(p, i, buffer), buffer);
    assert.equal(buffer.height, marsHeight(p, i));
    for (const key of ["rock", "dark", "ice", "sand", "r", "g", "b"]) {
      assert.ok(buffer[key] >= 0 && buffer[key] <= 1);
    }
  }
  assert.deepEqual(marsSurface(up, MARS_SEED, buffer), a);
});

test("bright polar ice stays within unit albedo and retains its tint", () => {
  const {ice, r, g, b} = marsSurface(onGlobe(88, -69));
  assert.equal(ice, 1);
  assert.ok(r <= 1 && r > g && g > b && b > 0);
  near(g / r, 0.85 / 0.89);
  near(b / r, 0.82 / 0.89);
});

test("landing sites lie on gentle ground beside the named landforms", () => {
  const sites = {};
  for (const {id, lat, lon, heading} of MARS_SITES) {
    const up = onGlobe(lat, lon), forward = headingVector(up, heading);
    const ground = marsGround(up);
    assert.ok(ground.slope < 0.05, id);
    assert.equal(ground.height, marsHeight(up));
    const rise = m => marsHeight(advance(up, forward, m).up) - ground.height;
    sites[id] = {...ground, rise};
  }
  const {rift, olympus, gale, dunes, hellas, ice} = sites;
  assert.ok(rift.height < -5000 && rift.rise(7000) > 900 && rift.rise(42000) > 4000);
  assert.ok(olympus.height > 18000 && olympus.rise(42000) < -4000);
  assert.ok(gale.rise(700) > 130);
  assert.ok(dunes.sand > 0.8 && dunes.dark > 0.8 && dunes.rise(100) < -4);
  assert.ok(hellas.height < -6500);
  assert.ok(ice.ice > 0.9 && ice.b > 0.5);
});

test("the normal agrees with independent east and north height differences", () => {
  const up = onGlobe(29.7, -105.1), step = 0.001;
  const {normal, slope, height} = marsGround(up, 58, step);
  const {east, north} = tangentFrame(up);
  const h = (x, y) => marsHeight(offsetDirection(up, x, y), 58);
  const span = 2*step*(1 + height/MARS_RADIUS);
  const e = (h(step, 0)-h(-step, 0))/span, n = (h(0, step)-h(0, -step))/span;
  near(dot(normal, normal), 1);
  assert.ok(dot(normal, up) > 0);
  near(dot(normal, east) / dot(normal, up), -e, 1e-5);
  near(dot(normal, north) / dot(normal, up), -n, 1e-5);
  near(slope, Math.hypot(e, n), 1e-5);
  assert.throws(() => marsGround(up, 58, 0), RangeError);
});
