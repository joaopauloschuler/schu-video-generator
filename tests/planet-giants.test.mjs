import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {createAerostat} = await import("vidgen/planet-aerostat");
const {Box3} = await import("three");
const {GIANTS} = await import("vidgen/planet-giants");
const {worldById} = await import("vidgen/planet-worlds");
const {distance,latLon} = await import("vidgen/planet-surface");
const {giantFlight,ENTRY_SECONDS,RETURN_SECONDS,SAMPLE_WH} =
  await import("../games/spacesimulator/mars-explorer-glide.mjs");
hook.deregister();

function enter(world,site = world.sites[0]) {
  const s = giantFlight(world);
  s.site = site;
  s.descend();
  s.step(ENTRY_SECONDS/2);
  assert.equal(s.mode,"descent");
  assert.ok(s.air.bar < .5);
  s.step(ENTRY_SECONDS/2);
  assert.equal(s.mode,"glide");
  assert.equal(s.air.bar,1);
  assert.ok(Math.abs(latLon(s.up)[0]-site.lat)<1e-8);
  return s;
}

test("giant catalogue stays separate from terrain and the lift field only acts vertically",() => {
  assert.deepEqual(GIANTS.map(g => g.id),["jupiter","saturn","uranus","neptune"]);
  for (const world of GIANTS) {
    assert.equal(worldById(world.id).id,"mars");
    assert.equal(world.height,undefined);
    const f = enter(world), other = enter(world);
    for (const s of [f,other]) {
      const {heatDrawKW,liftN,outputKW} = s.contra;
      assert.ok(heatDrawKW > 0 && outputKW === .4*heatDrawKW);
      assert.ok(Math.abs(liftN - heatDrawKW*1000*world.gravity/9.80665)<1e-8);
    }
    f.step(1/30,{sink:1});
    other.step(1/30,{sink:-1});
    assert.equal(f.speed,other.speed);
    assert.ok(f.contra.liftN < other.contra.liftN);
    assert.ok(f.air.bar > 1 && other.air.bar < 1);
  }
});

test("the sampler waits for 1.6 bar",() => {
  for (const world of GIANTS) {
    const f = enter(world);
    f.depth = Math.log(1.59);
    f.step(1/30);
    assert.equal(f.sampleWh,0);
    f.depth = Math.log(1.61);
    f.step(1/30);
    assert.ok(f.sampleWh > 0);
  }
});

test("a dive charges the sampler from the atmosphere, then pressure forces a climb",() => {
  for (const world of GIANTS) {
    const f = enter(world);
    const initial = f.contra.availableKW;
    f.step(28,{sink:1});
    assert.ok(f.air.bar > 1.6 && f.air.bar < 2);
    assert.ok(f.contra.availableKW > initial);
    f.step(7);
    assert.equal(f.sampleWh,SAMPLE_WH);
    f.step(21,{sink:1});
    assert.ok(f.recovering && f.climbMS > 0);
    f.step(18);
    assert.ok(f.air.bar < 2 && !f.recovering);
  }
});

test("follow a drifting station, cancel with manual controls, dock and return",() => {
  for (const world of GIANTS) {
    const f = enter(world,{lat:42,lon:179.999});
    const original = f.platform.up;
    f.dock();
    f.step(1,{right:1});
    assert.equal(f.assist,false);
    f.step(4,{sink:1});
    assert.ok(distance(original,f.platform.up,world.radius) > 100);
    f.dock();
    f.step(30);
    assert.equal(f.mode,"docked");
    f.step(1);
    assert.equal(distance(f.up,f.platform.up),0);
    assert.equal(f.contra.temperatureK,f.air.temperatureK);
    assert.equal(f.contra.densityKgM3,f.air.densityKgM3);
    f.dock();
    assert.equal(f.mode,"glide");
    f.launch();
    f.step(RETURN_SECONDS);
    assert.equal(f.mode,"orbit");
  }
});

test("long-range flight through polar latitudes preserves the local frame",() => {
  const s = enter(GIANTS[3],{lat:90,lon:0});
  for (let i=0;i<3;i++) s.warp();
  s.step(80,{forward:1});
  assert.ok(s.travel > 1e7);
  assert.ok(Math.abs(Math.hypot(...s.up)-1)<1e-8);
  assert.ok(Math.abs(s.up.reduce((sum,x,i)=>sum+x*s.forward[i],0))<1e-8);
});

test("approach from the deep deck, deliver a sample and depart away from the lab",() => {
  const bounds = new Box3().setFromObject(createAerostat());
  assert.ok(bounds.min.z < 0 && bounds.max.z > 40);
  const s = enter(GIANTS[1]);
  s.step(32,{sink:1});
  assert.equal(s.sampleWh,SAMPLE_WH);
  s.dock();
  s.step(56);
  assert.equal(s.mode,"docked");
  assert.equal(s.sampleWh,SAMPLE_WH);
  s.dock();
  assert.equal(s.sampleWh,0);
  assert.ok(s.forward.reduce((sum,x,i)=>sum+x*s.platform.forward[i],0) < -.99);
});
