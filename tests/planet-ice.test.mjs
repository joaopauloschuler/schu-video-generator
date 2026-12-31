import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {EUROPA, GANYMEDE, CALLISTO, TITAN, ENCELADUS, TRITON, PLUTO, worldById} = await import("vidgen/planet-worlds");
const {advance, distance, headingVector, onGlobe} = await import("vidgen/planet-surface");
const {airOf} = await import("vidgen/space-air");
const {createExpedition} = await import("../games/spacesimulator/mars-explorer-expedition.mjs");
hook.deregister();

const worlds = [EUROPA, GANYMEDE, CALLISTO, TITAN, ENCELADUS, TRITON, PLUTO];
const position = site => onGlobe(site.lat,site.lon);
function sitePoint(world, id, metres = 0, bearing) {
  const site = world.sites.find(s => s.id === id), up = position(site);
  return advance(up,headingVector(up,bearing ?? site.heading),metres,world.radius).up;
}

test("seeded frozen relief stays continuous across the date line with valid air models", () => {
  for (const world of worlds) {
    assert.equal(worldById(world.id),world);
    const up = onGlobe(45,180);
    const expected = world.surface(up);
    assert.deepEqual(world.withSeed(world.seed).surface(up),expected);
    assert.notEqual(world.withSeed(74).floor(up),world.floor(up));
    assert.ok(Math.abs(world.height(onGlobe(45,-180))-expected.height) < 1e-6);
    if (world.climate.air) {
      const model = airOf({air:world.climate.air, radius:world.radius});
      assert.ok(model.H > 10000);
    }
  }
});

test("presets and arbitrary pins support touchdown, local time and rover travel", () => {
  for (const world of worlds) {
    for (const site of [...world.sites,{id:"pin", lat:-90, lon:0, heading:80}]) {
      const up = position(site), g = world.ground(up);
      if (site.id !== "pin") assert.ok(g.slope < .05,site.name);
      assert.ok(Math.abs(g.height) < world.relief);
      assert.equal(g.height,world.height(up));
      for (const k of ["r","g","b","rock"]) assert.ok(g[k] >= 0 && g[k] <= 1);
      const flight = createExpedition(() => null,world);
      flight.site = site;
      flight.descend();
      flight.step(32);
      assert.ok(distance(up,flight.sample().up,world.radius) < .001);
      flight.deploy();
      const start = flight.rover.up;
      flight.setHour(9);
      flight.clock.rate = world.climate.solarDaySeconds/24;
      flight.step(1);
      assert.ok(Math.abs(flight.weather().hour-10) < .001);
      assert.ok(flight.weather().temperatureC < -80);
      flight.step(1,{forward:1});
      assert.ok(Math.abs(distance(start,flight.rover.up,world.radius)-4.5) < .001);
    }
  }
});

test("Europa keeps the ocean below a solid shell between paired ridges", () => {
  const up = sitePoint(EUROPA,"minos"), trench = EUROPA.surface(sitePoint(EUROPA,"minos",55));
  assert.ok(trench.fissure > .8 && trench.r < EUROPA.surface(up).r);
  for (const side of [-1,1]) {
    const crest = sitePoint(EUROPA,"minos",side*640,90);
    assert.ok(EUROPA.height(crest) > trench.height+100);
  }
  assert.equal(EUROPA.isLiquid(up),false);
  assert.equal(EUROPA.height(up),EUROPA.floor(up));
  assert.equal(EUROPA.iceThickness,15000);
  const depth = EUROPA.oceanDepth(up);
  assert.ok(depth > 70000 && depth < 130000);
  assert.notEqual(depth,EUROPA.withSeed(9).oceanDepth(up));
  assert.equal(depth,EUROPA.withSeed(EUROPA.seed).oceanDepth(up));
});

test("Titan's methane seas have level surfaces and seeded floors beyond the dune belt", () => {
  const shore = sitePoint(TITAN,"kraken"), deep = sitePoint(TITAN,"ligeia");
  const sample = TITAN.surface(deep);
  assert.ok(sample.depth > 100 && sample.height === 0);
  assert.equal(TITAN.floor(deep),-sample.depth);
  assert.equal(TITAN.ground(deep).slope,0);
  assert.ok(TITAN.isLiquid(sitePoint(TITAN,"kraken",140)));
  assert.equal(TITAN.surface(shore,sample).depth,0);
  assert.ok(sample.height > 0 && TITAN.climate.dust > .5);
  const dune = TITAN.surface(sitePoint(TITAN,"shangri"));
  assert.ok(dune.sand > .9 && TITAN.height(sitePoint(TITAN,"shangri",650)) > dune.height+45);
});

test("ice cells, grooves, rings and tiger stripes separate the outer landscapes", () => {
  const sample = (world,id,m) => world.surface(sitePoint(world,id,m));
  const glacier = sample(PLUTO,"sputnik"), cap = sample(TRITON,"cap");
  assert.equal(glacier.glacier,1);
  assert.ok(sample(PLUTO,"norgay").height > glacier.height+3000);
  assert.ok(sample(PLUTO,"cthulhu").g < glacier.g/2);
  assert.ok(cap.r > cap.b && cap.ice > sample(TRITON,"cantaloupe").ice);
  assert.ok(TRITON.climate.rotationSeconds < 0 && PLUTO.climate.rotationSeconds < 0);
  assert.ok(sample(GANYMEDE,"uruk").ice > sample(GANYMEDE,"galileo").ice+.4);
  assert.ok(sample(CALLISTO,"valhalla").height > sample(CALLISTO,"valhalla",15200).height+700);
  const stripe = sample(ENCELADUS,"baghdad",1900);
  assert.ok(stripe.fissure > .9 && stripe.height < sample(ENCELADUS,"baghdad").height-600);
});
