import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {PerspectiveCamera,Scene,Vector3} = await import("three");
const {createAircraft} = await import("vidgen/planet-aircraft");
const {createPlanetRover} = await import("vidgen/planet-rover");
const {transport} = await import("../games/spacesimulator/mars-explorer-transport.mjs");
const {EARTH,MOON,TITAN} = await import("vidgen/planet-worlds");
const {distance} = await import("vidgen/planet-surface");
const {streetClearance} = await import("vidgen/planet-settlements");
const {createSettlements} = await import("../games/spacesimulator/mars-explorer-settlements.mjs");
const {createExpedition} = await import("../games/spacesimulator/mars-explorer-expedition.mjs");
hook.deregister();

function start(base = EARTH) {
  const data = new Map(), storage = () => ({
    getItem:k => data.get(k),setItem:(k,v) => data.set(k,v),removeItem:k => data.delete(k),
  });
  const book = createSettlements(base,storage);
  const reload = () => createExpedition(storage,book.world);
  const game = reload();
  game.site = book.starter ?? base.sites.find(s => s.id === "shangri");
  game.descend();
  game.step(32);
  if (!book.starter) {
    const outpost = book.found("Gemini",game.sample()).town;
    const district = book.grow(outpost).town;
    book.grow(district);
  }
  game.deploy();
  return {game,reload,town:book.nearest(game.rover.up).town};
}

test("Earth and Moon laps count ordered gates, pause at rest before starting and keep a best per town",() => {
  for (const base of [EARTH,MOON]) {
    const {game,reload} = start(base);
    game.startRace();
    assert.equal(game.mode,"racer");
    game.step(2);
    assert.equal(game.race.seconds,0);
    game.step(8,{forward:1});
    assert.ok(game.race.next > 0 && game.race.next < 5);
    const resume = reload();
    assert.equal(resume.race.next,game.race.next);
    resume.step(55,{forward:1});
    assert.equal(resume.race.next,resume.race.gates.length);
    assert.ok(resume.race.record);
    const best = resume.race.seconds;
    assert.ok(best > 34 && best < 45);
    resume.startRace();
    resume.step(1,{forward:1});
    resume.step(5);
    resume.step(55,{forward:1});
    assert.equal(resume.race.record,false);
    assert.equal(resume.race.best,best);
    resume.board();
    resume.deploy();
    resume.startRace();
    assert.equal(resume.race.best,best);
  }
});

test("manual race car can outrun assisted driving but skipping a gate cannot finish a lap",() => {
  const {game,town} = start();
  game.drive("racer");
  game.startRace();
  game.race.assist = false;
  game.step(4,{forward:1});
  assert.equal(game.rover.speed,46);
  const gate = game.race.next;
  Object.assign(game.rover,town.pose(-10,-8));
  game.step(.4,{forward:1});
  assert.equal(game.race.next,gate);
  game.drive("rover");
  assert.equal(game.race,null);
});

test("runway takeoff, climb, bank, resume a flight, land at the port and return by plane", () => {
  for (const world of [EARTH,TITAN]) {
    const {game,reload,town} = start(world);
    game.boardPlane();
    assert.equal(game.mode,"rover");
    game.step(21.41,{forward:1});
    game.boardPlane();
    assert.equal(game.mode,"plane");
    game.step(2,{forward:1});
    assert.equal(game.plane.lift,0);
    assert.ok(town.local(game.plane.up).z > town.runway.z+45);
    game.step(8,{forward:1});
    const before = game.plane.lift;
    game.step(2,{forward:1,right:1,sink:-1});
    assert.ok(game.plane.bank > 0 && game.plane.lift > before && game.plane.speed > 90);
    game.drive("racer");
    game.persist();
    const resumed = reload();
    assert.equal(resumed.mode,"plane");
    assert.equal(resumed.plane.lift,game.plane.lift);
    resumed.flyTo("spaceport");
    resumed.step(2);
    resumed.step(.1,{right:1});
    assert.equal(resumed.plane.assist,null);
    resumed.flyTo("spaceport");
    resumed.step(50);
    assert.equal(resumed.plane.dock,"spaceport");
    const arrived = reload();
    arrived.drive("racer");
    assert.equal(arrived.mode,"racer");
    assert.ok(Math.abs(town.local(arrived.rover.up).z-town.spaceport.z) < .1);
    arrived.boardPlane();
    arrived.flyTo("airport");
    arrived.step(50);
    assert.equal(arrived.plane.dock,"airport");
    arrived.drive("rover");
    assert.equal(arrived.mode,"rover");
    assert.equal(arrived.rover.speed,0);
  }
});

test("airless terminals stay closed and automatic return takes clear streets",() => {
  const {game,town} = start(MOON);
  Object.assign(game.rover,town.pose(town.airport.x,town.airport.z));
  game.boardPlane();
  assert.equal(game.mode,"rover");
  Object.assign(game.rover,town.pose(230,218));
  game.returnHome();
  for (let i = 0; i < 500 && game.rover.returning; i++) {
    const before = game.rover.up;
    game.step(.1);
    assert.equal(streetClearance(game.rover.world,before,game.rover.up),1);
  }
  assert.ok(distance(game.sample().up,game.rover.up,MOON.radius) <= 14);
  game.board();
  assert.equal(game.mode,"landed");
});

test("manual touchdown during a hover, reload at the runway, then leave vertically",() => {
  const {game,reload} = start();
  game.step(21.41,{forward:1});
  game.boardPlane();
  game.step(9,{forward:1});
  game.step(3,{forward:-1});
  assert.equal(game.plane.speed,0);
  assert.ok(game.plane.lift > 100);
  game.step(5,{sink:1});
  assert.equal(game.plane.dock,"airport");
  const restored = reload(), {up} = restored.plane;
  restored.step(1,{forward:1});
  assert.ok(restored.plane.lift > 1);
  assert.ok(distance(up,restored.plane.up,EARTH.radius) < .01);
});

test("assisted flight departs the airport, survives reload and hands control to the car on the pad",() => {
  const {game,reload,town} = start();
  game.drive("racer");
  game.step(11.7,{forward:1});
  game.boardPlane();
  game.flyTo("spaceport");
  game.step(15);
  const flight = reload();
  assert.equal(flight.plane.assist,"spaceport");
  assert.ok(flight.plane.lift > 100);
  flight.step(25);
  flight.drive("racer");
  assert.equal(flight.mode,"racer");
  const position = town.local(flight.rover.up);
  assert.ok(Math.hypot(position.x-town.spaceport.x,position.z-town.spaceport.z) < .01);
  flight.returnHome();
  for (let i = 0; i < 500 && flight.rover.returning; i++) flight.step(.1);
  flight.board();
  assert.equal(flight.mode,"landed");
});

function vehicleControls(t) {
  const controls = new Map();
  function get(id) {
    if (!controls.has(id)) controls.set(id,{setAttribute() {}});
    return controls.get(id);
  }
  const gradient = {addColorStop() {}};
  const context = {fillRect() {},fillText() {},createLinearGradient:() => gradient,createRadialGradient:() => gradient};
  globalThis.document = {getElementById:get,createElement() {
    context.canvas = {getContext:() => context};
    return context.canvas;
  }};
  t.after(() => { delete globalThis.document; });
  return get;
}

function vehicles(game) {
  const scene = new Scene();
  const camera = new PerspectiveCamera(49,1.6,.04,5e7);
  const view = transport(scene,game.rover.world,game,{navigationPanel() {},metres:String});
  const draw = () => {
    const position = view.update(camera,{},new Vector3(...game.sample().up));
    assert.ok(position.toArray().every(Number.isFinite));
    assert.ok(camera.position.length() > position.length());
    if (game.plane) view.planePanel();
    else if (!["motorway","journey"].includes(game.mode)) view.roadPanel();
    const bodies = [];
    scene.traverseVisible(o => {
      if (["Hatchback","Sprint car","Sprint pod","Trail cabin"].includes(o.name)) bodies.push(o.name);
    });
    return bodies;
  };
  return {draw,scene};
}

test("Earth uses the hatchback on both roads, on resume and in free drive, with a separate car for timed laps",t => {
  const {game,reload} = start();
  const get = vehicleControls(t), {draw,scene} = vehicles(game);
  assert.deepEqual(draw(),["Trail cabin"]);
  assert.equal(get("car").textContent,"Hatchback");
  game.drive("racer");
  assert.deepEqual(draw(),["Hatchback"]);
  assert.equal(get("phase").textContent,"Hatchback");
  assert.ok(game.startMotorway());
  assert.deepEqual(draw(),["Hatchback"]);
  game.leaveMotorway();
  assert.ok(game.startJourney({from:"london",to:"berlin"}));
  assert.deepEqual(draw(),["Hatchback"]);
  const copy = reload();
  assert.ok(copy.resumeJourney());
  assert.deepEqual(vehicles(copy).draw(),["Hatchback"]);
  game.leaveJourney();
  game.startRace();
  assert.deepEqual(draw(),["Sprint car"]);
  assert.deepEqual(vehicles(reload()).draw(),["Sprint car"]);
  game.drive("rover");
  assert.deepEqual(draw(),["Trail cabin"]);
  game.drive("racer");
  assert.deepEqual(draw(),["Hatchback"]);
  assert.equal(scene.getObjectsByProperty("name","Hatchback").length,1);
});

test("the Moon keeps a single sprint pod for road trips and racing",t => {
  const {game} = start(MOON);
  vehicleControls(t);
  const {draw,scene} = vehicles(game);
  assert.ok(game.startMotorway());
  assert.deepEqual(draw(),["Sprint pod"]);
  game.leaveMotorway();
  game.startRace();
  assert.deepEqual(draw(),["Sprint pod"]);
  assert.equal(scene.getObjectsByProperty("name","Sprint pod").length,1);
});

test("gate and vehicle meshes follow the selected mode and flight controls at each dock",t => {
  const {game} = start();
  const get = vehicleControls(t), {draw,scene} = vehicles(game);
  game.startRace();
  draw();
  assert.equal(scene.getObjectsByProperty("name","Racing slick").length,4);
  assert.ok(scene.getObjectByName("Gate 0").visible);
  game.drive("rover");
  game.step(21.41,{forward:1});
  draw();
  assert.equal(scene.getObjectByName("Gate 0"),undefined);
  assert.equal(get("board-plane").hidden,false);
  game.boardPlane();
  draw();
  assert.equal(get("fly").hidden,false);
  assert.equal(get("board-ship").hidden,true);
  game.flyTo("spaceport");
  game.step(19);
  draw();
  assert.equal(get("garage").hidden,true);
  game.step(30);
  draw();
  assert.equal(get("garage").hidden,false);
  assert.equal(get("fly").hidden,true);
  assert.equal(get("board-ship").hidden,false);
  assert.equal(get("return").textContent,"Airport");
});

test("dipped beams follow the hatchback and landing lights bank with the wing",t => {
  vehicleControls(t);
  const world = {...EARTH,height:()=>30,isLiquid:()=>false};
  const car = createPlanetRover(world,{roadCar:true}), plane = createAircraft(world);
  t.after(()=>{ car.dispose(); plane.dispose(); });
  const frame = {up:[0,1,0],forward:[0,0,-1],lift:0,bank:0,pitch:0,seconds:0,speed:0};
  car.update({...frame,tunnel:true});
  assert.equal(car.lamps.tunnel,true);
  const nose = car.lamps.mount.localToWorld(car.lamps.lamp.clone()).sub(car.object.position);
  assert.ok(nose.z < -2.1 && nose.y > .6 && nose.y < .8);
  plane.update({...frame,lift:25,bank:.5});
  assert.ok(plane.lamps.landing > 0);
  const {mount,lamp} = plane.lamps;
  const left = mount.localToWorld(lamp.clone());
  const right = mount.localToWorld(lamp.clone().setX(-lamp.x));
  assert.ok(Math.abs(left.y-right.y)>1);
  plane.update({...frame,lift:500});
  assert.equal(plane.lamps.landing,0);
});
