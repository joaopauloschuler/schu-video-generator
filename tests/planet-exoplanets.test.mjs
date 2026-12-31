import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {generateSystem, exoplanet} = await import("vidgen/planet-exoplanets");
const {MARS, worldById} = await import("vidgen/planet-worlds");
const {onGlobe, distance} = await import("vidgen/planet-surface");
const {discoveries, discoveryURL, sharedPin} = await import("../games/spacesimulator/mars-explorer-atlas.mjs");
const {arrivalURL, readArrival} = await import("../games/spacesimulator/mars-explorer-route.mjs");
const {createExpedition} = await import("../games/spacesimulator/mars-explorer-expedition.mjs");
const {createSettlements} = await import("../games/spacesimulator/mars-explorer-settlements.mjs");
const {jump} = await import("../games/spacesimulator/mars-explorer-rover.mjs");
hook.deregister();

function storage() {
  const saves = new Map();
  return () => ({getItem:k=>saves.get(k) ?? null,setItem:(k,v)=>saves.set(k,v),removeItem:k=>saves.delete(k)});
}
const grove = exoplanet("exo-813-b"), moon = exoplanet("exo-813-b1");
const point = ({lat,lon}) => onGlobe(lat,lon);

test("the same addresses describe the same terrain, climate, parent planets and moons", () => {
  for (const seed of [0,813,4294967295]) {
    const system = generateSystem(seed);
    const planets = system.worlds.filter(w => !w.parentId);
    assert.ok(planets.length >= 3 && system.worlds.length >= planets.length+2);
    assert.ok(planets.some(w => w.rings));
    assert.equal(new Set(system.worlds.map(w=>w.id)).size,system.worlds.length);
    for (const world of system.worlds) {
      if (world.parentId) assert.ok(planets.some(p => p.id === world.parentId && p.radius > world.radius));
      const copy = worldById(world.id);
      assert.equal(copy.systemSeed,seed);
      assert.deepEqual(copy.climate,world.climate);
      assert.deepEqual(copy.rings,world.rings);
      for (const up of [onGlobe(-43.64,142.73),onGlobe(90,0),point(world.sites[0])]) {
        const sample = world.surface(up);
        assert.deepEqual(copy.surface(up),sample);
        assert.ok(Math.abs(sample.height) < world.relief);
        assert.equal(world.floor(up),sample.height-sample.depth);
        for (const value of [sample.r,sample.g,sample.b,sample.rock]) assert.ok(value>=0 && value<=1);
      }
      assert.equal(world.depth(point(world.sites[0])),0);
      if (world.liquid) assert.ok(world.depth(point(world.sites[1])) > 3000);
    }
  }
  assert.equal(grove.name,"Caelan b");
  assert.deepEqual([grove.sites[0].lat,grove.sites[0].lon],[21,-156]);
  assert.ok(grove.binary && grove.rings && grove.vegetation && grove.liquid);
  assert.ok(!exoplanet("exo-814-b").binary);
  assert.notEqual(grove.height(onGlobe(0,0)),exoplanet("exo-814-b").height(onGlobe(0,0)));
});

test("invalid system addresses and out-of-range pins never create a destination", () => {
  for (const seed of [null,"1",-1,.15,Infinity,4294967296]) assert.throws(()=>generateSystem(seed),RangeError);
  for (const id of ["exo-813-a","exo-813-b9","exo-0001-b","exo-4294967296-b",null]) {
    assert.equal(worldById(id),MARS);
  }
  for (const params of ["lat=&lon=0","lat=1","lat=91&lon=0","lat=0&lon=181","lat=no&lon=4"])
    assert.equal(sharedPin(new URL("https://example.org/?"+params),grove),undefined);
});

test("only the selected world takes a local name, even after reloading or corrupt storage", () => {
  const local = storage(), book = discoveries(local);
  for (const name of ["<b>x</b>","a".repeat(25),"",3]) assert.equal(book.rename(grove,name),false);
  assert.ok(book.rename(grove,"Violette"));
  book.visit(moon);
  const reopened = discoveries(local);
  assert.equal(reopened.name(grove),"Violette");
  assert.equal(reopened.name(moon),moon.name);
  assert.deepEqual(reopened.entries.map(w=>w.id),[moon.id,grove.id]);
  const denied = discoveries(()=>{throw Error("blocked");});
  assert.ok(denied.rename(moon,"Vale"));
  assert.equal(denied.saved,false);
  assert.deepEqual(discoveries(()=>({getItem:()=>"{bad"})).entries,[]);
});

test("landing, settlement, driving and jumps use the selected planet or moon and independent saves", () => {
  const local = storage();
  for (const base of [grove,moon]) {
    const book = createSettlements(base,local);
    const flight = createExpedition(local,book.world);
    assert.equal(flight.mode,"orbit");
    flight.descend();
    flight.step(32);
    assert.ok(book.found("West",flight.sample()).town);
    flight.deploy();
    flight.step(2,{forward:1});
    assert.ok(flight.rover.odometer>0);
    jump(flight.rover);
    assert.equal(flight.rover.airtime,7.2/base.gravity);
  }
  assert.ok(moon.gravity < grove.gravity);
  const loaded = createSettlements(exoplanet(grove.id),local);
  assert.equal(loaded.towns[0].site.name,"West");
  assert.equal(createExpedition(local,loaded.world).mode,"rover");
});

test("a shared pin targets the vehicle and protects an earlier expedition on arrival", () => {
  const local = storage(), flight = createExpedition(local,grove);
  const href = "https://example.org/explorer?from=earth&ship=local#extras";
  assert.deepEqual(point(sharedPin(discoveryURL(href,grove,flight),grove)),point(flight.site));
  flight.descend();
  flight.step(32);
  flight.deploy();
  flight.step(3,{forward:1});
  const link = discoveryURL(href,grove,flight);
  assert.deepEqual([...link.searchParams.keys()],["world","lat","lon"]);
  const body = worldById(link.searchParams.get("world"));
  const pin = sharedPin(link,body);
  assert.ok(distance(point(pin),flight.rover.up,body.radius)<.0001);
  const visit = createExpedition(local,body,{arrival:pin});
  visit.site = pin;
  visit.descend();
  assert.equal(visit.mode,"orbit");
  assert.equal(visit.previousSite.id,"mesa");
  assert.equal(createExpedition(local,body).mode,"rover");
  const route = arrivalURL(link,grove,moon,"carrier");
  assert.equal(sharedPin(route,moon),undefined);
  assert.equal(readArrival(route,moon).from.id,grove.id);
});
