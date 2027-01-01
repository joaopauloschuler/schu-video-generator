import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const THREE = await import("three");
const {createPlanetRover} = await import("vidgen/planet-rover");
const {createOcean} = await import("vidgen/planet-ocean");
const {createSeabed} = await import("../src/vidgen/data/web/modules/planet-seabed.js");
const {worldById} = await import("vidgen/planet-worlds");
const {distance, advance} = await import("vidgen/planet-surface");
const {createExpedition} = await import("../games/spacesimulator/mars-explorer-expedition.mjs");
const {jump} = await import("../games/spacesimulator/mars-explorer-rover.mjs");
hook.deregister();

function land(id,site) {
  const world = worldById(id);
  let data;
  const storage = () => ({getItem:() => data, setItem:(k,v) => { data = v; }});
  const restore = () => createExpedition(storage,world);
  const f = restore();
  f.site = world.sites.find(x => x.id === site);
  f.descend();
  f.step(32);
  f.deploy();
  return {world,f,restore,storage};
}

test("the rover crosses Kraken Shore both ways, with no dive on land or in shallows", () => {
  const {world,f} = land("titan","kraken");
  const {rover} = f;
  f.submersible("deploy");
  assert.equal(f.mode,"rover");
  f.step(5.6,{forward:1});
  assert.ok(world.depth(rover.up) > 0 && world.depth(rover.up) < 3);
  jump(rover);
  assert.equal(rover.airtime,0);
  f.submersible("deploy");
  assert.equal(f.mode,"rover");
  f.step(14,{forward:-1});
  assert.ok(!world.isLiquid(rover.up));
  jump(rover);
  assert.ok(rover.airtime > 0);
});

test("open water dives travel on the globe, reload at depth, and resurface where stopped", () => {
  for (const [id,site] of [["earth","coral"],["titan","ligeia"]]) {
    const {world,f,restore,storage} = land(id,site);
    const origin = f.rover.up;
    f.submersible("deploy");
    f.board();
    assert.equal(f.mode,"dive");
    f.step(1,{forward:1,right:-.5,sink:1});
    const {up,depth} = f.dive;
    assert.ok(Math.abs(distance(up,origin,world.radius)-7) < .01);
    assert.equal(depth,6.5);
    const saved = JSON.parse(storage().getItem());
    const game = restore();
    assert.equal(game.dive.depth,depth);
    assert.equal(game.dive.speed,0);
    assert.ok(distance(up,game.dive.up,world.radius) < .001);
    game.submersible("recover");
    game.step(3);
    assert.equal(game.mode,"rover");
    assert.ok(distance(up,game.rover.up,world.radius) < .001);
    saved.dive.depth = 1e9;
    storage().setItem(null,JSON.stringify(saved));
    assert.equal(restore().mode,"rover");
  }
});

test("diving toward the parked lander leaves the resurfacing zone clear", () => {
  const {f,world} = land("titan","ligeia");
  f.submersible("deploy");
  f.step(1,{forward:1,right:.5});
  assert.equal(f.dive.speed,0);
  assert.ok(Math.abs(distance(f.dive.up,f.sample().up,world.radius)-7.5) < .001);
  f.submersible("recover");
  f.step(.1);
  f.board();
  f.launch();
  assert.equal(f.mode,"ascent");
});

test("a piloted sub cannot climb onto a bank or go through the floor", () => {
  const {world,f} = land("titan","kraken");
  Object.assign(f.rover,advance(f.rover.up,f.rover.forward,560,world.radius));
  f.submersible("deploy");
  f.step(60,{sink:1});
  assert.equal(f.dive.depth,world.depth(f.dive.up)-1.5);
  f.step(100,{forward:-1});
  assert.ok(world.depth(f.dive.up) >= 3);
  assert.equal(f.dive.speed,0);
  assert.ok(f.dive.depth >= 1.5 && f.dive.depth <= world.depth(f.dive.up)-1.5);
  f.step(1,{forward:1});
  assert.ok(f.dive.speed > 0);
});

test("drill from the current ice elevation and recover through the same bore after a deep dive", () => {
  const {world,f,restore} = land("europa","minos");
  f.step(3,{forward:1});
  const origin = f.rover.up;
  f.submersible("deploy");
  assert.equal(f.dive.ice,world.iceThickness+world.height(origin));
  f.step(1.5,{forward:1});
  const game = restore();
  assert.equal(game.mode,"drill");
  assert.equal(game.dive.drilled,4800);
  f.submersible("stop");
  assert.equal(f.mode,"rover");
  game.step(5);
  assert.equal(game.mode,"dive");
  game.step(.5,{sink:-1});
  assert.equal(game.dive.depth,1.5);
  game.submersible("floor");
  for (let i=0; i<90; i++) game.step(.1);
  const {depth,up} = game.dive;
  assert.equal(depth,world.oceanDepth(up)-1.5);
  const radius = world.radius-world.iceThickness-depth;
  game.step(2,{forward:1});
  assert.ok(Math.abs(distance(game.dive.up,up,radius)-16) < .001);
  game.submersible("recover");
  game.step(.1,{forward:1});
  assert.equal(game.dive.assist,null);
  game.submersible("recover");
  for (let i=0; i<100 && game.dive; i++) game.step(.1);
  assert.equal(game.mode,"rover");
  assert.ok(distance(origin,game.rover.up,radius) < .001);
});

test("a dive saved opposite the borehole has no false marker and can recover", t => {
  const {world,f,restore} = land("europa","minos");
  f.submersible("deploy");
  f.step(6);
  const entrance = {value:new THREE.Vector2()};
  const bed = createSeabed(world,new THREE.Scene(),{entrance});
  t.after(() => bed.dispose());
  const bore = f.rover.up;
  const local = bed.update(f.dive,bore);
  assert.ok(local.center.distanceTo(local.hole) < 2);
  f.dive.up = bore.map(v => -v);
  f.persist();
  const game = restore();
  const far = bed.update(game.dive,game.rover.up);
  assert.ok(far.center.distanceTo(far.hole) > 36);
  assert.ok(entrance.value.length() > 36);
  game.submersible("recover");
  for (let i=0; i<140 && game.dive; i++) game.step(.1);
  assert.equal(game.mode,"rover");
  assert.ok(distance(bore,game.rover.up,world.radius) < .001);
});

test("pontoons replace visible wheels, ROV thrusters and chase camera follow depth", t => {
  const gradient = {addColorStop() {}};
  const context = {canvas:{width:512,height:80},fillRect(){},fillText(){},
    createLinearGradient:() => gradient,createRadialGradient:() => gradient};
  globalThis.document = {createElement:() => ({getContext:() => context})};
  t.after(() => {delete globalThis.document;});
  const {world,f} = land("titan","ligeia");
  const craft = createPlanetRover(world), ocean = createOcean(world);
  t.after(() => {craft.dispose(); ocean.dispose();});
  const camera = new THREE.PerspectiveCamera(49,1.4,.04,5e7);
  craft.update({...f.rover,driveHeight:() => world.height(f.rover.up)+30},camera);
  assert.ok(!craft.object.getObjectByName("Pontoons").parent.visible);
  assert.ok(craft.object.getObjectByName("Cleated wheel").visible);
  craft.update(f.rover,camera);
  assert.ok(craft.object.getObjectByName("Pontoons").parent.visible);
  assert.equal(craft.object.getObjectByName("Cleated wheel").visible,false);
  f.submersible("deploy");
  ocean.update(f.dive,f.rover.up,camera,{pitch:1});
  assert.ok(camera.position.y < 0);
  f.submersible("floor");
  f.step(9);
  ocean.update(f.dive,f.rover.up,camera,{pitch:-.47});
  const thruster = ocean.scene.getObjectByName("Thruster rotor");
  assert.ok(Math.abs(thruster.getWorldPosition(new THREE.Vector3()).y+f.dive.depth) < .5);
  assert.ok(camera.position.y > world.floor(f.dive.up));
});
