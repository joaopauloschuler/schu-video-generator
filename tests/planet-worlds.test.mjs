import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const THREE = await import("three");
const {MARS, MOON, MERCURY, worldById} = await import("vidgen/planet-worlds");
const {advance, distance, headingVector, onGlobe} = await import("vidgen/planet-surface");
const {surfacePoint} = await import("vidgen/planet-engine");
const {createFlight, createLander, orbitFrame, pickSite} = await import("vidgen/planet-flight");
const {createExpedition} = await import("../games/spacesimulator/mars-explorer-expedition.mjs");
const {navigation} = await import("../games/spacesimulator/mars-explorer-rover.mjs");
hook.deregister();

const near = (a,b,eps = 1e-6) => assert.ok(Math.abs(a-b) < eps, `${a} ≈ ${b}`);

test("the catalogue binds seeds and metre-scale terrain to each world", () => {
  assert.equal(worldById(null), MARS);
  assert.equal(worldById("unknown"), MARS);
  assert.equal(worldById("moon"), MOON);
  assert.equal(worldById("mercury"), MERCURY);
  for (const [world, radius, gravity] of [[MOON,1737400,1.62], [MERCURY,2439700,3.7]]) {
    assert.equal(world.radius, radius);
    assert.equal(world.gravity, gravity);
    assert.equal(world.climate.air, null);
    const point = onGlobe(45,180), out = {};
    assert.equal(world.surface(point,out), out);
    assert.deepEqual(world.withSeed(world.seed).surface(point), out);
    assert.notEqual(world.withSeed(136).height(point), out.height);
    near(world.height(onGlobe(45,-180)), out.height);
    for (const site of world.sites) {
      const up = onGlobe(site.lat,site.lon), ground = world.ground(up);
      assert.ok(ground.slope < .05, site.name);
      near(ground.height, world.height(up));
      near(Math.hypot(...ground.normal),1);
      assert.ok(Math.abs(ground.height) < world.relief);
    }
  }
});

test("the lunar maria, peaks, rays and valley and the Mercury scarp have distinct relief", () => {
  function terrain(world,id) {
    const {lat,lon,heading} = world.sites.find(site => site.id === id);
    const up = onGlobe(lat,lon), forward = headingVector(up,heading);
    const rise = metres => world.height(advance(up,forward,metres,world.radius).up) - world.height(up);
    return {...world.surface(up), rise};
  }
  const sea = terrain(MOON,"tranquility"), tycho = terrain(MOON,"tycho");
  assert.ok(sea.dark > .9 && sea.r < tycho.r && sea.rise(180) < -10);
  assert.ok(tycho.rays > .5 && tycho.rise(15000) < -2000);
  assert.ok(terrain(MOON,"copernicus").rise(15000) > 1000);
  assert.ok(terrain(MOON,"hadley").rise(1200) < -250);
  assert.ok(terrain(MERCURY,"discovery").rise(15000) > 700);
  assert.ok(terrain(MERCURY,"hokusai").rays > .5);
});

test("pins, steering, camera and landing pads use the same body on each airless approach", t => {
  const camera = new THREE.PerspectiveCamera(49,1.5,.04,5e7);
  camera.setViewOffset(960,640,-130,0,960,640);
  for (const world of [MOON,MERCURY]) {
    const site = world.sites[0], up = onGlobe(site.lat,site.lon);
    const orbit = orbitFrame(site.lat-12,site.lon+16);
    camera.quaternion.copy(orbit);
    camera.position.set(0,0,world.radius*3).applyQuaternion(orbit);
    camera.updateMatrixWorld();
    const pin = pickSite(camera,surfacePoint(up,0,world).project(camera),world);
    near(distance(up,onGlobe(pin.lat,pin.lon),world.radius),0,.01);
    const flight = createFlight(pin,world), lander = createLander(world);
    t.after(() => lander.dispose());
    flight.descend(orbit, camera.position.length());
    lander.update(flight.sample(),camera);
    near(camera.position.length(),world.radius*3);
    flight.step(5);
    flight.step(1,{right: 1});
    assert.notEqual(flight.sample(15).phase,"Atmospheric entry");
    flight.step(32);
    const frame = flight.sample();
    near(frame.offset,distance(frame.up,up,world.radius),.01);
    assert.ok(frame.offset > 100);
    lander.update(frame,camera);
    const above = p => p.length() - world.radius - world.height(p.clone().normalize().toArray());
    assert.ok(above(camera.position) > 1);
    const ship = lander.object.children.find(child => child.userData.craft).userData.craft;
    const pads = [[3.81,0],[-3.81,0],[0,3.81],[0,-3.81]].map(([x,y]) =>
      above(ship.object.localToWorld(new THREE.Vector3(x,y,-ship.size.length/2))));
    near(Math.min(...pads),0,.06);
  }
});

test("fast trips resume per world and launching leaves other saves intact", () => {
  const data = new Map(), storage = () => ({
    getItem: key => data.get(key), setItem: (key,value) => data.set(key,value), removeItem: key => data.delete(key),
  });
  for (const world of [MARS,MOON,MERCURY]) {
    const game = createExpedition(storage, world);
    assert.equal(game.mode,"orbit");
    game.descend();
    game.step(32);
    game.deploy();
    const start = game.rover.up;
    Object.assign(game.rover,{rate: 5000, cruise: true, speed: 24});
    game.step(1);
    near(distance(start,game.rover.up,world.radius),120000);
    const restored = createExpedition(storage, world);
    assert.equal(restored.rover.speed,0);
    near(restored.rover.odometer,120000);
    near(navigation(restored.rover,restored.sample()).range,119993,.01);
  }
  assert.ok(data.has("schu.mars-explorer.expedition.v1"));
  const moon = createExpedition(storage, MOON);
  moon.returnHome();
  for (let i = 0; i < 500 && moon.rover.returning; i++) moon.step(.1);
  moon.board();
  moon.launch();
  assert.equal(moon.mode,"ascent");
  assert.equal(createExpedition(storage, MOON).mode,"orbit");
  assert.equal(createExpedition(storage, MERCURY).mode,"rover");
  assert.equal(createExpedition(storage).mode,"rover");
});
