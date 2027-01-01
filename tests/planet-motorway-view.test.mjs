import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {Vector3,PerspectiveCamera} = await import("three");
const {EARTH} = await import("vidgen/planet-worlds");
const {createMotorway} = await import("vidgen/planet-motorway");
const {motorwayWorld,createMotorwayView} = await import("vidgen/planet-motorway-view");
const {roadBatch,roadChunk} = await import("vidgen/planet-motorway-mesh");
hook.deregister();

const road = createMotorway(EARTH), world = motorwayWorld(EARTH,road);
const point = (p,h = 0) => new Vector3(...p.up).multiplyScalar(road.radius+p.height+h);
const close = (x,y) => assert.ok(Math.abs(x-y) < .0001,`${x} ≈ ${y}`);

test("terrain leaves dry shoulders and separates the bridge and tunnel from their ground",() => {
  const out = {};
  for (const s of [246300,246950,247800,247810,248100]) {
    const p = road.sample(s,-road.lanes.edge);
    world.surface(p.up,out);
    close(out.roadOffset,-road.lanes.edge);
    close(out.height,world.height(p.up));
    close(out.aboveDeck,out.height-p.height);
    close(world.ground(p.up).height,out.height);
    assert.equal(out.onRoute,1);
    assert.ok(out.graded && !out.forest && !out.grass && !out.depth);
    if (s === 246950) assert.ok(out.aboveDeck < -50);
    else if (s === 248100) assert.ok(out.aboveDeck > 90);
    else if (s === 247810) assert.ok(out.aboveDeck > 0 && out.aboveDeck < 9);
    else close(out.aboveDeck,-.4);
  }
  const away = road.sample(246300,2000).up;
  world.surface(away,out);
  assert.equal(out.height,EARTH.height(away));
  assert.ok(!out.graded && !out.onRoute);
  assert.equal(out.forest,EARTH.surface(away).forest);
});

test("gravel leaves a clear shoulder and yields to the local biome on both sides of the A7",() => {
  const shades = new Set();
  for (const s of [246300,246327,246420,246510]) for (const side of [-1,1]) {
    const at = x => road.sample(s,x*side).up;
    const shoulder = world.surface(at(15));
    assert.ok(shoulder.graded && !shoulder.grass && !shoulder.forest);
    assert.equal(world.surface(at(26)).forest,0);
    shades.add(shoulder.r);
    for (const x of [31,75,300,600]) {
      const up = at(x), base = EARTH.surface(up), ground = world.surface(up);
      for (const k of ["rock","ice","grass","forest","sand","r","g","b"]) assert.equal(ground[k],base[k]);
      assert.equal(ground.height,world.height(up));
    }
  }
  assert.equal(shades.size,8);
});

test("dry road and wet surroundings agree for the floor, depth and liquid queries",() => {
  const base = {...EARTH,depth:() => 9,surface(up,out) {
    EARTH.surface(up,out);
    out.depth = 9;
    return out;
  }};
  const graded = motorwayWorld(base,road);
  const fill = graded.surface(road.sample(245600,75).up);
  close(fill.rock,.84);
  assert.ok(!fill.depth && !fill.forest && !fill.grass);
  for (const offset of [0,14,2100]) {
    const p = road.sample(245600,offset), depth = offset < 20 ? 0 : 9;
    assert.equal(graded.surface(p.up).depth,depth);
    assert.equal(graded.depth(p.up),depth);
    assert.equal(graded.isLiquid(p.up),depth > 0);
    close(graded.floor(p.up),graded.height(p.up)-depth);
  }
});

test("armco gaps affect only their side and the mesh uses station coordinates",() => {
  const start = 246240, end = start+240;
  const gaps = [{side:1,start:start+25,end:start+197}];
  const mesh = roadChunk(road,start,end,0,null,gaps);
  const {road:coords,position} = mesh.geometry.attributes;
  const rails = new Set();
  for (let i = 0; i < position.count; i++) {
    const s = coords.getZ(i)+Math.floor(start/480)*480, x = coords.getX(i);
    if (s < start+30 || s > start+190 || coords.getY(i) < .1 || Math.abs(x) < 13) continue;
    rails.add(Math.sign(x));
  }
  assert.deepEqual([...rails],[-1]);
  const batch = roadBatch(road,start,null);
  batch.strip(start,end,[[8.125,0],[9,0]],0xffffff);
  const slab = batch.mesh();
  const p = new Vector3().fromBufferAttribute(slab.geometry.attributes.position,1).add(slab.position);
  close(p.distanceTo(point(road.sample(end,8.125))),0);
  mesh.geometry.dispose();
  slab.geometry.dispose();
});

test("streamed detail stays bounded, repeats after a seek and disposes geometry and material",() => {
  const view = createMotorwayView(road), camera = new PerspectiveCamera();
  function seek(s) {
    camera.position.copy(point(road.sample(s,4.375),3));
    const stats = view.update(camera);
    assert.ok(stats.cached <= 108 && stats.visible <= stats.cached);
    return stats;
  }
  const first = seek(246700);
  assert.ok(first.visible > 0);
  assert.equal(seek(246700).built,0);
  assert.ok(seek(246740).built <= 4);
  const list = () => view.object.children.map(mesh => [mesh.name,mesh.geometry.index.count]);
  const results = list();
  const released = new Set();
  for (const mesh of view.object.children) {
    assert.ok(mesh.geometry.attributes.position.array.every(Number.isFinite));
    mesh.geometry.addEventListener("dispose",() => released.add(mesh));
  }
  seek(448000);
  assert.ok(released.size > 0);
  seek(246740);
  assert.deepEqual(list(),results);
  camera.position.set(0,0,0);
  assert.equal(view.update(camera).visible,0);
  let disposed = 0;
  view.material.addEventListener("dispose",() => disposed++);
  view.material.uniforms.uGrain.value.addEventListener("dispose",() => disposed++);
  view.dispose();
  assert.equal(disposed,2);
  assert.equal(released.size,results.length);
});
