import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const THREE = await import("three");
const {EARTH,MOON,destination} = await import("vidgen/planet-worlds");
const {createMarsRover,createPlanetRover} = await import("vidgen/planet-rover");
const {advance, distance, headingVector, latLon, MARS_RADIUS, marsHeight, onGlobe} =
  await import("vidgen/planet-surface");
const {createExpedition} = await import("../games/spacesimulator/mars-explorer-expedition.mjs");
const {deploy, drive, navigation} = await import("../games/spacesimulator/mars-explorer-rover.mjs");
hook.deregister();

const near = (a,b,tolerance = 1e-6) => assert.ok(Math.abs(a-b)<tolerance, `${a} ≈ ${b}`);
const pose = (lat,lon,heading) => {
  const up = onGlobe(lat,lon);
  return {up, forward: headingVector(up,heading)};
};

test("drive through both poles, tile edges and the date line, then complete a great circle", () => {
  const home = pose(35,30,0);
  for (const start of [pose(89.9999,0,0),pose(-89.9999,0,180),pose(0,44.9999,90),pose(0,179.9999,90)]) {
    const rover = {...deploy(home), ...start, cruise: true, speed: 24};
    drive(rover,home,.5);
    near(distance(rover.up,start.up),12);
    near(new THREE.Vector3(...rover.forward).dot(new THREE.Vector3(...start.forward)),1,1e-9);
    assert.ok(latLon(rover.up).every(Number.isFinite));
    rover.rate = 5000;
    const circle = 2*Math.PI*MARS_RADIUS;
    drive(rover,home,(circle-12)/(24*5000));
    near(distance(rover.up,start.up),0);
    near(distance(rover.forward,start.forward),0);
    near(rover.odometer,circle);
  }
});

test("reverse counts both legs and high warp cannot skip through the lander", () => {
  const home = pose(0,0,90);
  const rover = deploy(home);
  drive(rover,home,2,{forward: 1});
  drive(rover,home,2,{forward: -1});
  near(rover.travel,22.5);
  near(rover.odometer,31.5);
  Object.assign(rover,advance(home.up,home.forward,-1200),{speed: 24, cruise: true, rate: 5000});
  drive(rover,home,.1);
  near(navigation(rover,home).range,7.5);
  assert.equal(rover.speed,0);
  drive(rover,home,1,{forward: -1});
  assert.ok(navigation(rover,home).range > 10);
});

test("return from the antipode follows a shortest arc and stops in reboarding range", () => {
  const home = pose(90,0,25);
  const rover = {...deploy(home), ...pose(-90,0,33), returning: true};
  for (let i = 0; i < 1200 && rover.returning; i++) {
    const before = navigation(rover,home).range;
    drive(rover,home,.1);
    const after = navigation(rover,home).range;
    assert.ok(after <= before && before-after <= 12000.01);
  }
  near(rover.odometer,Math.PI*MARS_RADIUS-10,.02);
  assert.ok(navigation(rover,home).canBoard);
  assert.equal(rover.rate,1);
});

test("save actual steered touchdown and rover pose, restore stopped, return, board and relaunch", () => {
  const data = new Map(), storage = () => ({
    getItem: key => data.get(key), setItem: (key,v) => data.set(key,v), removeItem: key => data.delete(key),
  });
  const game = createExpedition(storage);
  game.site = {id: "pin", lat: 90, lon: -70, heading: 80};
  game.descend();
  game.step(5);
  game.step(1,{right: 1});
  game.step(32);
  assert.ok(game.sample().offset > 50);
  assert.equal(createExpedition(storage).mode,"landed");
  game.deploy();
  assert.equal(game.step(.1),false);
  game.rover.rate = 20;
  game.step(2,{forward: 1,right: -.1});
  const restored = createExpedition(storage);
  assert.equal(restored.rover.speed,0);
  for (const axis of ["up","forward"]) {
    near(distance(restored.sample()[axis],game.sample()[axis]),0);
    near(distance(restored.rover[axis],game.rover[axis]),0);
  }
  near(restored.rover.odometer,game.rover.odometer);
  restored.board();
  restored.launch();
  assert.equal(restored.mode,"rover");
  restored.returnHome();
  restored.step(.1,{right: 1});
  assert.equal(restored.rover.returning,false);
  restored.returnHome();
  for (let i = 0; i < 200 && restored.rover.returning; i++) restored.step(.1);
  restored.board();
  restored.launch();
  assert.equal(restored.mode,"ascent");
  near(distance(restored.sample().up,game.sample().up),0);
  restored.step(16);
  assert.equal(restored.mode,"orbit");
  assert.equal(data.size,0);
  restored.descend();
  restored.step(32);
  restored.deploy();
  restored.rover.rate = 20;
  restored.step(2,{forward: 1,right: .1});
  // A single frame can both start driving and stop against the parked lander.
  assert.ok(restored.rover.odometer > 0 && !restored.rover.speed);
  near(createExpedition(storage).rover.odometer,restored.rover.odometer);
  restored.restart();
  assert.equal(restored.mode,"orbit");
  assert.equal(data.size,0);
});

test("invalid or unavailable local storage still permits a new descent and drive", () => {
  const bad = {site: {id: "rift"}, lander: pose(0,0,0), rover: {up: [0,1,0], forward: [0,1,0]}};
  for (const storage of [() => { throw Error("denied"); }, () => ({getItem: () => "{"}),
    () => ({getItem: () => JSON.stringify(bad)})]) {
    const game = createExpedition(storage);
    assert.equal(game.mode,"orbit");
    game.descend();
    game.step(33);
    game.deploy();
    game.step(1,{forward: 1});
    assert.ok(game.rover.odometer > 0);
    assert.equal(game.persist(),false);
  }
});

function cabinLabels(t) {
  const gradient = {addColorStop() {}};
  const context = {canvas: {width:512,height:80},fillRect() {},fillText() {},
    createLinearGradient: () => gradient, createRadialGradient: () => gradient};
  globalThis.document = {createElement: () => ({getContext: () => context})};
  t.after(() => {delete globalThis.document;});
}

test("Earth keeps its road cars while the Moon and generated moons use pressure cabins", t => {
  cabinLabels(t);
  for (const world of [EARTH,MOON,destination("exo-0-c2")]) for (const racer of [true,false]) {
    const vehicle = createPlanetRover(world,{racer});
    t.after(() => vehicle.dispose());
    const earth = world === EARTH;
    const body = racer ? earth ? "Sprint car" : "Sprint pod" : earth ? "Trail cabin" : "Survey cabin";
    const shell = vehicle.object.getObjectByName(body);
    assert.ok(shell,world.id);
    const box = new THREE.Box3().setFromObject(shell);
    assert.ok(box.min.y > 0 && box.max.y < 4);
    assert.ok(box.min.x > -1.75 && box.max.x < 1.75 && box.min.z > -2.8 && box.max.z < 2.8);
    if (!racer) continue;
    vehicle.update({...pose(0,0,0),driveHeight:()=>80,travel:4.3,speed:12,steer:.5});
    const wheels = vehicle.object.getObjectsByProperty("name",earth ? "Racing slick" : "Ribbed wheel");
    assert.equal(wheels.length,4);
    for (const wheel of wheels) {
      assert.ok(wheel.visible);
      near(wheel.position.y,.43,1e-5);
      near(wheel.rotation.x,-10);
    }
  }
});

test("six turning wheels meet the same terrain, and the chase camera clears it", t => {
  cabinLabels(t);
  const vehicle = createMarsRover({seed: 29}), camera = new THREE.PerspectiveCamera(49,1.4,.04,5e7);
  t.after(() => vehicle.dispose());
  const clearance = point => point.length()-MARS_RADIUS-marsHeight(point.clone().normalize().toArray(),29);
  for (const start of [pose(90,0,45),pose(0,180,90),pose(-12,-70,50)]) {
    vehicle.update({...start,travel: 7,speed: 13,steer: .4},camera,{pitch: -.48, yaw: .7});
    assert.ok(clearance(camera.position) >= 1.099);
    vehicle.object.updateMatrixWorld();
    const tires = vehicle.object.getObjectsByProperty("name","Cleated wheel");
    assert.equal(tires.length,6);
    for (const tire of tires) {
      near(tire.rotation.x,-7/.61);
      const contact = tire.position.clone();
      contact.y -= .61;
      near(clearance(tire.parent.localToWorld(contact)),0,1e-4);
    }
  }
});
