import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {EARTH,MOON,MARS,TITAN} = await import("vidgen/planet-worlds");
const {GIANTS} = await import("vidgen/planet-giants");
const {ASCENT_SECONDS} = await import("vidgen/planet-flight");
const {createExpedition} = await import("../games/spacesimulator/mars-explorer-expedition.mjs");
const {createSettlements} = await import("../games/spacesimulator/mars-explorer-settlements.mjs");
const {readArrival,arrivalURL,departurePad,departure,LEG_SECONDS} =
  await import("../games/spacesimulator/mars-explorer-route.mjs");
const {transferView} = await import("../games/spacesimulator/mars-explorer-ship.mjs");
const {createLibrary} = await import("../games/spacesimulator/yard-library.mjs");
const {createFlight} = await import("../games/spacesimulator/yard-flight.mjs");
const {starter} = await import("../games/spacesimulator/yard-blueprint.mjs");
hook.deregister();

function surface(base) {
  const saves = new Map();
  const storage = () => ({getItem:k => saves.get(k) ?? null,setItem:(k,v) => saves.set(k,v),removeItem:k => saves.delete(k)});
  const book = createSettlements(base,storage);
  const load = arrival => createExpedition(storage,book.world,{arrival});
  const f = load();
  f.site = book.starter ?? base.sites.find(site => site.id === "shangri");
  f.descend();
  f.step(32);
  if (!book.starter) book.grow(book.grow(book.found("Vale",f.sample()).town).town);
  f.deploy();
  return {f,load,town:book.nearest(f.rover.up).town,storage};
}

test("launch starts on the exact pad and leaves the surface flight parked there",() => {
  const {f,load,town} = surface(EARTH);
  assert.equal(departurePad(f),undefined);
  f.drive("racer");
  f.step(11.7,{forward:1});
  f.boardPlane();
  assert.equal(departurePad(f),undefined);
  f.flyTo("spaceport");
  f.step(12);
  assert.equal(departurePad(f),undefined);
  f.step(42);
  const pad = departurePad(f);
  assert.equal(pad.town,town);
  assert.deepEqual(pad.up,f.plane.up);
  const sample = departure(f.plane.world,pad);
  assert.ok(sample(0).up.every((n,i) => Math.abs(n-pad.up[i]) < 1e-12));
  assert.equal(sample(0).altitude,0);
  assert.ok(sample(6).altitude > 0 && sample(14).altitude > 1e6);
  assert.equal(sample(ASCENT_SECONDS),null);
  assert.equal(load().plane.dock,"spaceport");
});

test("the car and rover can board in vacuum and in a player-built port, only on the pad",() => {
  for (const world of [MOON,TITAN]) {
    const {f,town} = surface(world);
    const {x,z,radius} = town.spaceport;
    Object.assign(f.rover,town.pose(x+radius+1,z));
    assert.equal(departurePad(f),undefined);
    Object.assign(f.rover,town.pose(x+radius-1,z));
    assert.equal(departurePad(f).town,town);
    f.drive("racer");
    assert.equal(departurePad(f).town,town);
    f.rover.airtime = .2;
    assert.equal(departurePad(f),undefined);
  }
});

test("arrival protects the saved race through orbit and descent, then replaces only the expedition",() => {
  const {f,load,town} = surface(MOON);
  f.startRace();
  f.step(55,{forward:1});
  const best = f.race.best;
  const arrival = load(true);
  assert.equal(arrival.mode,"orbit");
  assert.equal(arrival.previousSite.id,"crisium");
  arrival.site = MOON.sites.find(s => s.id !== "crisium");
  arrival.descend();
  assert.equal(arrival.mode,"orbit");
  arrival.descend(undefined,undefined,true);
  arrival.step(27);
  assert.equal(arrival.mode,"descent");
  assert.equal(arrival.persist(),false);
  assert.equal(load().site.id,"crisium");
  arrival.step(5);
  assert.equal(load().site.id,arrival.site.id);
  assert.equal(arrival.previousSite,null);
  arrival.launch();
  arrival.step(16);
  arrival.site = town.site;
  arrival.descend();
  arrival.step(32);
  arrival.deploy();
  arrival.startRace();
  assert.ok(best > 0);
  assert.equal(arrival.race.best,best);
});

test("a saved Shipyard design keeps its blocks and centre in view on ascent and on both legs",() => {
  const {f,town,storage} = surface(MOON);
  const {x,z} = town.spaceport;
  Object.assign(f.rover,town.pose(x,z));
  const pad = departurePad(f);
  const design = createLibrary(storage).save({...starter("explorer"),name:"Polaris"});
  const [giant] = GIANTS;
  const url = arrivalURL("https://example.org/mars-explorer.html",MOON,giant,design.id);
  assert.equal(url.searchParams.get("world"),giant.id);
  assert.equal(readArrival(url,MOON),undefined);
  const arrival = readArrival(url,giant);
  assert.equal(arrival.from,MOON);
  const ship = createFlight(createLibrary(storage).load(arrival.ship));
  const renderer = {autoClear:true,clearDepth() {},render(scene,camera) {
    camera.updateMatrixWorld();
    scene.updateMatrixWorld();
    const parts = [];
    scene.traverse(node => { if (node.userData.partId) parts.push(node); });
    assert.equal(parts.length,design.parts.length);
    for (const part of parts) {
      const point = part.getWorldPosition(camera.position.clone()).project(camera);
      assert.ok(point.toArray().every(n => Math.abs(n)<1));
    }
  }};
  for (const [body,port,inbound] of [[f.rover.world,pad,false],[giant,null,true],[MARS,null,false]]) {
    const view = transferView(renderer,camera => {
      assert.ok(camera.position.toArray().every(Number.isFinite));
      const up = camera.position.clone().normalize().toArray();
      assert.ok(camera.position.length() > (body.climate ? body.radius+body.height(up) : 1));
    },body,body.sites[0],ship,port,inbound);
    for (const seconds of [0,view.launch/2,view.launch,view.launch+LEG_SECONDS]) {
      view.draw(seconds,480,310);
      view.draw(seconds,350,700);
      assert.equal(renderer.autoClear,true);
    }
    view.dispose();
  }
});
