import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {EARTH} = await import("vidgen/planet-worlds");
const {createEarth} = await import("vidgen/planet-network-world");
const {distance} = await import("vidgen/planet-surface");
const {createExpedition} = await import("../games/spacesimulator/mars-explorer-expedition.mjs");
const {departurePad} = await import("../games/spacesimulator/mars-explorer-route.mjs");
const {chaseMotorway,deckHeight} = await import("../games/spacesimulator/mars-explorer-motorway-view.mjs");
const {PerspectiveCamera} = await import("three");
hook.deregister();

const world = createEarth();
const near = (a,b,tol = .00001) => assert.ok(Math.abs(a-b) < tol,`${a} ≈ ${b}`);

function expedition(planet = world) {
  const data = new Map();
  const storage = () => ({getItem:k => data.get(k),setItem:(k,v) => data.set(k,v),removeItem:k => data.delete(k)});
  const load = () => createExpedition(storage,planet);
  const game = load();
  function resume(current = game) {
    assert.ok(current.persist());
    const copy = load();
    assert.ok(copy.resumeJourney());
    assert.equal(copy.mode,current.mode);
    assert.deepEqual(copy.journey.path,current.journey.path);
    assert.deepEqual(copy.clock,current.clock);
    assert.deepEqual(copy.journey.traffic,current.journey.traffic);
    near(copy.journey.metres,current.journey.metres);
    near(copy.rover.speed,current.journey.free ? 0 : current.rover.speed);
    near(distance(copy.rover.up,current.rover.up,planet.radius),0);
    return copy;
  }
  return {game,resume,data,load};
}

test("city streets through the rotary to the Shipyard and onward by car, plane and spacecraft",() => {
  const {game,resume} = expedition();
  assert.ok(game.startJourney({from:"london",to:"london",target:"shipyard"}));
  const j = game.journey, car = game.rover;
  game.step(7);
  game.step(4,{forward:-1});
  assert.equal(car.speed,0);
  assert.equal(car.cruise,false);
  const paused = resume();
  paused.step(4);
  near(paused.journey.metres,j.metres);
  car.cruise = true;
  const camera = new PerspectiveCamera(49,1.6,.04,5e7);
  chaseMotorway(camera,j.hub,j.trip);
  near(deckHeight(j.hub,j.trip)(car.up),j.deck.height);
  let closest = Infinity;
  for (let i = 0; !j.arrived && i < 6000; i++) {
    const {up,odometer,speed} = car;
    game.step(.2);
    const deck = j.deck;
    closest = Math.min(closest,distance(car.up,j.hub.node.up,world.radius+j.hub.height));
    near(distance(up,deck.up,world.radius+deck.height),car.odometer-odometer,.04);
    assert.ok(car.speed*3.6 <= deck.limit+.001 && speed-car.speed < .91);
  }
  assert.ok(j.arrived);
  near(closest,j.hub.ring,.02);
  near(car.odometer,j.length);
  const parked = car.up;
  assert.ok(game.routeJourney("london","airport"));
  near(distance(parked,car.up,world.radius),0);
  game.setJourneyRate(5000);
  game.step(2);
  assert.ok(j.arrived);
  game.boardPlane();
  assert.equal(game.plane.dock,"airport");
  const copy = resume();
  copy.drive("rover");
  assert.ok(copy.rejoinJourney());
  assert.ok(copy.routeJourney("london","spaceport"));
  copy.setJourneyRate(500);
  copy.step(6);
  assert.equal(departurePad(copy).town,j.hub.town);
  copy.freeDrive();
  copy.drive("rover");
  copy.step(1,{forward:1});
  assert.equal(copy.mode,"rover");
  assert.ok(resume(copy).rejoinJourney());
});

test("traffic, an actual charging slip, changing the next exit and driving the reverse carriageway",() => {
  const {game,resume} = expedition();
  assert.ok(game.startJourney({from:"london",to:"berlin",target:"airport"}));
  const j = game.journey;
  assert.equal(j.next,"amsterdam");
  game.setJourneyRate(20);
  for (let i = 0; !j.road && i < 60; i++) game.step(.5);
  assert.ok(j.road && j.traffic.cars.length);
  assert.equal(j.trip.direction,1);
  const copy = resume();
  copy.step(.15);
  game.step(.15);
  assert.deepEqual(copy.journey.traffic,j.traffic);
  near(copy.journey.metres,j.metres);
  game.setJourneyTraffic(false);
  assert.ok(game.journeyLane(0));
  game.step(.05);
  assert.ok(j.trip.offset > j.road.lanes.centers[0] && j.trip.offset < j.road.lanes.centers[1]);
  resume();
  game.setJourneyRate(5000);
  for (let i = 0; i < 300 && j.trip.navigation?.metres == null; i++) game.step(.01);
  assert.ok(j.trip.navigation?.metres > 0);
  assert.equal(j.trip.lane,1);
  assert.equal(j.trip.navigation.target,"service");
  resume();
  game.step(.1);
  assert.equal(j.charges,1);
  assert.ok(j.trip.battery > .9);
  const {up,odometer} = game.rover;
  assert.ok(!game.routeJourney("berlin","shipyard"));
  assert.ok(!game.routeJourney("paris","city","missing"));
  assert.ok(game.routeJourney("london","airport","london"));
  assert.deepEqual(j.path,["london","amsterdam","london"]);
  near(distance(up,game.rover.up,world.radius),0);
  near(odometer,j.metres,.001);
  for (let i = 0; i < 80 && j.index === 0; i++) game.step(.02);
  game.step(.1);
  assert.equal(j.trip.direction,-1);
  assert.equal(j.trip.offset,-j.road.lanes.centers[1]);
  resume();
  game.step(5);
  assert.ok(j.arrived && game.rover.speed === 0);
  near(game.rover.odometer,j.length,.002);
  game.boardPlane();
  assert.equal(game.plane.dock,"airport");
});

test("strict journey restore and independent A7, expedition and parked rover saves",() => {
  const {game,data,load} = expedition();
  game.descend();
  game.step(32);
  game.deploy();
  game.startMotorway();
  game.leaveMotorway();
  const original = game.rover, otherSaves = new Map(data);
  assert.ok(!game.startJourney({from:"berlin",origin:"shipyard",to:"london"}));
  assert.ok(game.startJourney({from:"london",to:"paris"}));
  game.step(7);
  game.leaveJourney();
  assert.equal(game.rover,original);
  for (const [key,value] of otherSaves) assert.equal(data.get(key),value);
  const key = [...data.keys()].find(k => k.includes(".journey."));
  const saved = JSON.parse(data.get(key));
  for (const patch of [{index:-1},{target:"shipyard"},{path:["london","missing","paris"]},
      {rate:123},{lap:1},{free:true},{trip:{...saved.journey.trip,metres:1e9}},
      {trip:{...saved.journey.trip,speed:400}}]) {
    data.set(key,JSON.stringify({...saved,journey:{...saved.journey,...patch}}));
    assert.ok(!load().resumeJourney());
  }
});

test("world lap follows every W1 link back to the Shipyard, with both directions available",() => {
  const {game,resume} = expedition();
  for (const lap of [1,-1]) {
    assert.ok(game.startJourney({lap,rate:5000}));
    assert.deepEqual(game.journey.path,world.graph.lap(lap));
    assert.equal(game.journey.origin,"shipyard");
    assert.equal(game.journey.target,"shipyard");
  }
  const j = game.journey, start = j.deck.up;
  game.step(.15);
  resume();
  const visited = [];
  for (let i = 0; !j.arrived && i < 10000; i++) {
    game.step(.08);
    if (j.road && visited.at(-1) !== j.road.edge) visited.push(j.road.edge);
    assert.ok(game.rover.speed*3.6 <= j.deck.limit+.001);
  }
  assert.deepEqual(visited,j.legs.slice(0,-1).map(leg => leg.link.edge));
  assert.ok(j.arrived && j.charges > 40 && j.length > 25000000);
  near(game.rover.odometer,j.length,.01);
  near(distance(game.rover.up,start,world.radius),0);
  assert.ok(resume().journey.arrived);
});
