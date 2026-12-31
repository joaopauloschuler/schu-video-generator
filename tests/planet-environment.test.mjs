import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {MARS, MOON, MERCURY, VENUS, IO, worldById} = await import("vidgen/planet-worlds");
const {conditionsAt, solarSecondsAt, solarState} = await import("vidgen/planet-environment");
const {advance, distance, headingVector, onGlobe} = await import("vidgen/planet-surface");
const {createExpedition} = await import("../games/spacesimulator/mars-explorer-expedition.mjs");
const {jump, navigation} = await import("../games/spacesimulator/mars-explorer-rover.mjs");
const {environmentPanel} = await import("../games/spacesimulator/mars-explorer-environment.mjs");
hook.deregister();

const near = (a,b,eps = 1e-6) => assert.ok(Math.abs(a-b) < eps, `${a} ≈ ${b}`);
const dot = (a,b) => a.reduce((sum,v,i) => sum+v*b[i],0);
const position = site => onGlobe(site.lat,site.lon);
function expedition(world,site = world.sites[0]) {
  const game = createExpedition(() => null,world);
  game.site = site;
  game.descend();
  game.step(32);
  game.deploy();
  return game;
}

test("volcanic sites and custom pins use the same seeded relief for landing and driving", () => {
  for (const world of [VENUS,IO]) {
    assert.equal(worldById(world.id),world);
    for (const site of [...world.sites,{id:"pin", lat:-90, lon:0, heading:90}]) {
      const up = position(site), ground = world.ground(up);
      if (site.id !== "pin") assert.ok(ground.slope < .05,site.name);
      assert.ok(Math.abs(ground.height) < world.relief);
      assert.notEqual(world.withSeed(41).height(up),ground.height);
      assert.deepEqual(world.withSeed(world.seed).surface(up),world.surface(up));
      for (const key of ["r","g","b","rock"]) assert.ok(ground[key] >= 0 && ground[key] <= 1);
      const game = expedition(world,site), start = game.rover.up;
      near(distance(up,game.sample().up,world.radius),0);
      game.step(1,{forward:1});
      near(distance(start,game.rover.up,world.radius),4.5);
    }
  }
});

test("Maxwell rises above cooled flows and Io has frozen sulphur and incandescent vents", () => {
  const mountain = position(VENUS.sites[0]), flows = position(VENUS.sites[2]);
  assert.ok(VENUS.height(mountain) > VENUS.height(flows)+7000 && VENUS.surface(flows).dark > .9);
  const ridge = advance(mountain,headingVector(mountain,90),4000,VENUS.radius);
  assert.ok(VENUS.height(ridge.up) > VENUS.height(mountain)+500);
  assert.ok(conditionsAt(VENUS,mountain).pressureKPa < conditionsAt(VENUS,flows).pressureKPa);
  assert.ok(conditionsAt(IO,position(IO.sites[4])).temperatureC < -100);
  for (const {up} of IO.vents) {
    assert.equal(IO.surface(up).heat,1);
    assert.ok(conditionsAt(IO,up).temperatureC > 1200);
  }
});

test("solar hours follow longitude, Venus runs retrograde and the stars use sidereal rotation", () => {
  for (const world of [MARS,MOON,MERCURY,VENUS,IO]) {
    const {solarDaySeconds,rotationSeconds} = world.climate;
    const up = onGlobe(0,-179), east = headingVector(up,90);
    const dawn = solarSecondsAt(world,up,6);
    near(dot(solarState(world,dawn).sun,east),world === VENUS ? -1 : 1);
    near(dot(solarState(world,dawn+solarDaySeconds/4).sun,up),1);
    near(conditionsAt(world,up,0,dawn+solarDaySeconds).hour,6);
    near(conditionsAt(world,onGlobe(0,-164),0,dawn).hour,world === VENUS ? 5 : 7);
    near(solarState(world,rotationSeconds).starAngle,0);
  }
  const game = expedition(MOON);
  game.setHour(5);
  game.step(20);
  near(game.weather().hour,5);
  game.clock.rate = MOON.climate.solarDaySeconds/120;
  game.step(5);
  near(game.weather().hour,6);
});

test("weather seeks to place and time, with hot winds on Venus and vacuum on Mercury", () => {
  const up = onGlobe(0,0), noon = conditionsAt(MERCURY,up);
  near(noon.temperatureC,430);
  assert.equal(noon.windMps,0);
  assert.equal(noon.pressureKPa,0);
  near(conditionsAt(MERCURY,up,0,MERCURY.climate.solarDaySeconds/2).temperatureC,-180);
  const hot = conditionsAt(VENUS,up,20);
  assert.ok(hot.windMps > 0 && hot.temperatureC > 400 && hot.pressureKPa > 8000);
  assert.notEqual(hot.windMps,conditionsAt(VENUS,up,10).windMps);
  assert.notEqual(hot.windMps,conditionsAt(VENUS,onGlobe(7,13),20).windMps);
  assert.deepEqual(conditionsAt(VENUS,up,20),hot);
});

test("rover protection recovers full speed on hot and cold worlds, and return always works", () => {
  for (const world of [VENUS,MERCURY,IO]) {
    const game = expedition(world), rover = game.rover;
    game.step(60);
    assert.equal(rover.stress,0);
    rover.protected = false;
    rover.cruise = true;
    game.step(4);
    near(rover.speed,32);
    game.step(60);
    near(rover.speed,6);
    rover.protected = true;
    game.step(6);
    near(rover.speed,24);
    rover.protected = false;
    game.step(60);
    game.returnHome();
    for (let i = 0; i < 300 && rover.returning; i++) game.step(.1);
    assert.ok(navigation(rover,game.sample()).canBoard);
  }
});

test("jumps use local gravity, with no double jumps or boarding in the air", () => {
  const moon = expedition(MOON), venus = expedition(VENUS);
  for (const game of [moon,venus]) {
    const rover = game.rover;
    jump(rover);
    const duration = rover.airtime;
    game.step(duration/2);
    jump(rover);
    near(rover.lift,rover.world.gravity*duration**2/8);
    near(rover.airtime,duration/2);
    game.board();
    assert.equal(game.mode,"rover");
  }
  assert.ok(moon.rover.lift > 5*venus.rover.lift);
  moon.step(3);
  near(moon.rover.lift,0);
  moon.board();
  assert.equal(moon.mode,"landed");
});

test("the instrument panel changes solar time and switches rover protection", t => {
  const elements = new Map();
  function get(id) {
    if (!elements.has(id)) elements.set(id,{hidden:true,querySelector:get,setAttribute() {},classList:{toggle() {}}});
    return elements.get(id);
  }
  globalThis.document = {getElementById:get};
  t.after(() => {delete globalThis.document;});
  const game = expedition(VENUS);
  let facedSunrise = false;
  const update = environmentPanel(VENUS,game,() => {},() => { facedSunrise = true; });
  get("environment").onclick();
  get("hour").valueAsNumber = 840;
  get("hour").oninput();
  update(game.weather());
  assert.equal(get("hour-text").textContent,"14:00");
  assert.match(get("weather").textContent,/Hot wind/);
  assert.equal(get("thermal").hidden,false);
  get("protection").onclick();
  assert.equal(game.rover.protected,false);
  game.drive("racer");
  update(game.weather());
  assert.equal(get("thermal").hidden,true);
  game.drive("rover");
  get("sunrise").onclick();
  assert.ok(facedSunrise && get("conditions").hidden);
  game.step(1);
  near(game.weather().hour,6);
});
