import {test} from "node:test";
import assert from "node:assert/strict";
import {registerHooks} from "node:module";

// Resolve the browser's imports to the bundled files without installing npm packages.
const files = new URL("../src/vidgen/data/", import.meta.url);
const hooks = registerHooks({resolve(name, context, next) {
  if (name === "three" || name.startsWith("vidgen/")) {
    const path = name === "three" ? "three/three.module.js" : "web/modules/" + name.slice(7) + ".js";
    return {shortCircuit: true, url: new URL(path, files).href};
  }
  return next(name, context);
}});
const THREE = await import("three");
const {surfacePoint, sunAt} = await import("vidgen/planet-engine");
const {createTerrain} = await import("vidgen/planet-tiles");
const {faceDirection, headingVector, marsHeight, marsSurface, MARS_RADIUS} = await import("vidgen/planet-surface");
hooks.deregister();

function fixture(t) {
  const material = new THREE.ShaderMaterial({uniforms: {uRange: {value: 1}}});
  const terrain = createTerrain({material, radius: MARS_RADIUS, relief: 40000,
    surface: (up, out) => marsSurface(up, 15, out)});
  const camera = new THREE.PerspectiveCamera(48, 16/9, .04, 5e7);
  const aim = (up, height) => {
    camera.position.copy(surfacePoint(up, height));
    camera.lookAt(0,0,0);
  };
  t.after(() => { terrain.dispose(); material.dispose(); });
  return {terrain, camera, aim};
}

test("body coordinates keep the requested clearance and sun bearing at a pole and a cube corner", () => {
  for (const up of [[0,1,0], faceDirection(0,1,1)]) {
    const foot = surfacePoint(up, .04, 37), sun = sunAt(up, 30, 68);
    assert.ok(Math.abs(foot.length()-MARS_RADIUS-marsHeight(up, 37)-.04) < 1e-8);
    assert.ok(Math.abs(sun.dot(foot.normalize())-.5) < 1e-12);
    assert.ok(Math.abs(sun.dot(new THREE.Vector3(...headingVector(up, 68)))-Math.sqrt(.75)) < 1e-12);
  }
});

test("incremental refinement retains a parent until its replacements exist and culls the far face", t => {
  const {terrain, camera, aim} = fixture(t);
  aim([1,0,0], 7e6);
  const initial = terrain.update(camera, {budget: 0});
  assert.equal(initial.cached, 6);
  assert.ok(initial.pending > 0);
  const front = terrain.object.getObjectByName("0/0/0/0");
  assert.ok(front);
  assert.equal(terrain.object.getObjectByName("1/0/0/0"), undefined);
  const first = terrain.update(camera, {budget: 1});
  assert.equal(first.built, 1);
  assert.equal(first.pending, initial.pending - 1);
  assert.equal(front.parent, terrain.object);
  const next = terrain.update(camera, {budget: 3});
  assert.equal(next.built, 3);
  assert.equal(front.parent, null);
  for (let i = 0; i < 4; i++) {
    assert.ok(terrain.object.getObjectByName(`0/1/${i%2}/${i>>1}`));
  }
  const low = front.geometry.attributes.position;
  const child = terrain.object.getObjectByName("0/1/0/0");
  const fine = child.geometry.attributes;
  const read = (attr, i) => new THREE.Vector3(attr.getX(i), attr.getY(i), attr.getZ(i));
  const target = read(low, 0).lerp(read(low, 1), .5).add(front.position);
  const collapsed = read(fine.position, 1).add(read(fine.collapse, 1)).add(child.position);
  assert.ok(target.distanceTo(collapsed) < .25);
  assert.throws(() => terrain.update(camera, {budget: -1}), /budget/);
  camera.lookAt(camera.position.clone().multiplyScalar(2));
  assert.equal(terrain.update(camera, {settle: true}).visible, 0);
});

test("tile-relative geometry meets at a three-face junction with fine spacing and skirts", t => {
  const {terrain, camera, aim} = fixture(t);
  const up = faceDirection(0,1,1), corner = surfacePoint(up);
  aim(up, 1.8);
  const stats = terrain.update(camera, {settle: true});
  assert.equal(stats.pending, 0);
  const faces = new Set(), p = new THREE.Vector3(), q = new THREE.Vector3();
  for (const tile of terrain.object.children) {
    const {position, normal} = tile.geometry.attributes;
    const row = Math.sqrt(position.count + 8) - 2; // n² grid + 4(n-1) skirt
    for (const i of [0, row-1, row*(row-1), row*row-1]) {
      p.fromBufferAttribute(position, i).add(tile.position);
      if (p.distanceTo(corner) > 1e-5) continue;
      faces.add(tile.name[0]);
      assert.ok(q.fromBufferAttribute(normal, i).dot(new THREE.Vector3(...up)) > .85);
      const j = i%row ? i-1 : i+1;
      assert.ok(p.distanceTo(q.fromBufferAttribute(position, j).add(tile.position)) < .5);
      const rim = [0, row*(row-1), row*row-1, row-1].indexOf(i);
      q.fromBufferAttribute(position, row*row + rim*(row-1)).add(tile.position);
      assert.ok(q.length() < p.length());
    }
  }
  assert.deepEqual(faces, new Set(["0", "3", "5"]));
});

test("a streamed landing converges to the settled selection without exceeding the per-frame budget", t => {
  const {terrain, camera, aim} = fixture(t);
  const up = faceDirection(4, .36, .23);
  aim(up, 6);
  let stats = terrain.update(camera);
  for (let frame = 0; stats.pending && frame < 96; frame++) {
    const next = terrain.update(camera, {budget: 7});
    assert.ok(next.built <= 7 && next.pending < stats.pending);
    stats = next;
  }
  assert.equal(stats.pending, 0);
  const before = terrain.object.children.map(tile => tile.name);
  assert.equal(terrain.update(camera, {settle: true}).built, 0);
  assert.deepEqual(terrain.object.children.map(tile => tile.name), before);
  terrain.object.updateMatrixWorld();
  const ray = new THREE.Raycaster(camera.position, new THREE.Vector3(...up).negate());
  const [ground] = ray.intersectObject(terrain.object);
  assert.ok(Math.abs(ground.distance - 6) < .025);
});

test("settled seeks repeat the same meshes, evict old geometry and release the last view", t => {
  const {terrain, camera, aim} = fixture(t);
  function seek(up) {
    aim(up, 8e6);
    const stats = terrain.update(camera, {settle: true});
    assert.equal(stats.pending, 0);
    assert.ok(stats.cached <= 896);
    return terrain.object.children.map(m => [m.name, m.geometry.attributes.position.getX(3)]);
  }
  const start = seek([1,0,0]);
  assert.equal(terrain.update(camera).built, 0);
  let disposed = 0;
  for (const mesh of terrain.object.children) mesh.geometry.addEventListener("dispose", () => disposed++);
  seek([-1,0,0]);
  assert.ok(disposed > 0);
  assert.deepEqual(seek([1,0,0]), start);
  terrain.dispose();
  assert.equal(disposed, start.length);
  assert.equal(terrain.object.children.length, 0);
});
