import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {MARS,ENCELADUS,destination} = await import("vidgen/planet-worlds");
const {createEarth} = await import("vidgen/planet-network-world");
const {distance} = await import("vidgen/planet-surface");
const {createExpedition} = await import("../games/spacesimulator/mars-explorer-expedition.mjs");
const {createSettlements} = await import("../games/spacesimulator/mars-explorer-settlements.mjs");
const {departurePad} = await import("../games/spacesimulator/mars-explorer-route.mjs");
const {planTurn} = await import("../games/spacesimulator/mars-explorer-journey.mjs");
const {roadArc} = await import("../games/spacesimulator/mars-explorer-road-map.mjs");
const {chaseMotorway,deckHeight,motorwayPanel} = await import("../games/spacesimulator/mars-explorer-motorway-view.mjs");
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
  game.setJourneyTraffic(true);
  assert.ok(!game.journeyLane(0));
  game.step(.1);
  assert.ok(j.trip.blocked > 1,"the busy lane warning uses real seconds at 20×");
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
  assert.ok(!game.journeyLane(0));
  resume();
  game.step(.1,{right:-1});
  assert.equal(j.charges,1);
  assert.ok(j.trip.battery > .9);
  assert.equal(j.trip.lane,0,"a held key takes effect on the first link after charging");
  const {up,odometer} = game.rover;
  assert.ok(!game.routeJourney("berlin","shipyard"));
  assert.ok(!game.routeJourney("paris","city","missing"));
  assert.ok(game.routeJourney("london","airport","london"));
  assert.deepEqual(j.path,["london","amsterdam","london"]);
  near(distance(up,game.rover.up,world.radius),0);
  near(odometer,j.metres,.001);
  for (let i = 0; i < 80 && j.index === 0; i++) game.step(.02,{right:-1});
  game.step(.1,{right:1});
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


test("previewing an exit keeps the driver's current turn, distance and lane untouched",() => {
  const {game} = expedition();
  game.startJourney({from:"london",to:"berlin",rate:5000});
  game.step(.55);
  const j = game.journey, {trip,metres,path} = j;
  assert.ok(j.road);
  const plan = planTurn(j,"london","shipyard","london");
  assert.deepEqual(plan.path,["london","amsterdam","london"]);
  near(plan.metres,metres);
  assert.equal(j.trip,trip);
  assert.equal(j.path,path);
  assert.ok(game.routeJourney("london","shipyard","london"));
  near(j.remaining,plan.remaining);
});

test("the W1 map crosses the date line without a chord across the world",() => {
  const edge = world.graph.edges.find(e => e.a === "kolyma" && e.b === "chukotka");
  const arc = roadArc(world.graph,edge);
  assert.ok(arc.at(-1)[0] > 180);
  for (let i = 1; i < arc.length; i++) assert.ok(Math.abs(arc[i][0]-arc[i-1][0]) < 3);
});

test("W1 in both directions returns to the same city on an airless moon",() => {
  const {world} = createSettlements(ENCELADUS,() => ({getItem() {}}));
  const {game,resume} = expedition(world);
  for (const lap of [1,-1]) {
    assert.ok(game.startJourney({lap,rate:5000}));
    const j = game.journey, start = j.deck.up;
    assert.deepEqual(j.path,world.graph.lap(lap));
    assert.equal(j.origin,"city");
    assert.equal(j.target,"city");
    game.step(.12);
    resume();
    for (let i = 0; !j.arrived && i < 200; i++) game.step(.2);
    assert.ok(j.arrived && j.charges > 0);
    near(j.metres,j.length,.001);
    near(distance(start,j.deck.up,world.radius),0);
    assert.ok(resume().journey.arrived);
    game.leaveJourney();
  }
});

function dashboard(t,planet) {
  const {game} = expedition(planet), elements = new Map();
  function element() {
    return {options:[],add(item) {
      if (!this.options.length) this.value = item.value;
      this.options.push(item);
    },replaceChildren(...items) { this.options = items; this.value = items[0]?.value; },
    append() {},showModal() { this.open = true; },close() { this.open = false; },
    classList:{toggle() {}},setAttribute() {},querySelector:get,
    getContext:() => ({createImageData:(w,h) => ({data:new Uint8ClampedArray(w*h*4)}),putImageData() {}})};
  }
  function get(id) {
    if (!elements.has(id)) elements.set(id,element());
    return elements.get(id);
  }
  const globals = {
    document:{getElementById:get,createElement:element,querySelectorAll:() => []},
    location:{href:"https://example.org/?world="+planet.id},
    history:{replaceState(state,title,url) { location.href = url.href; }},
    ResizeObserver:class { observe() {} },
    Option:class { constructor(text,value) { Object.assign(this,{text,value}); } },
  };
  Object.assign(globalThis,globals);
  t.after(() => { for (const name of Object.keys(globals)) delete globalThis[name]; });
  const panel = motorwayPanel(planet.motorway,game,{world:planet,release() {},refresh() {},focus() {}});
  panel.modeChanged();
  return {game,panel,get};
}

test("both London destinations board with F and leave the same apron by car",t => {
  const {game,panel,get} = dashboard(t,world);
  const yard = world.shipyard;
  for (const target of ["airport","shipyard"]) {
    assert.ok(game.startJourney({from:"london",to:"london",target,rate:5000}));
    game.step(2);
    assert.ok(game.journey.arrived);
    const {town} = game.journey.hub, {up} = game.rover;
    near(distance(up,town.pose(yard.parking.x,yard.parking.z).up,world.radius),0);
    panel.update();
    assert.equal(get("road-plane").hidden,false);
    panel.press("KeyF");
    assert.equal(game.plane.dock,"airport");
    near(distance(game.plane.up,yard.runwayPose().up,world.radius),0);
    game.drive("rover");
    assert.ok(game.rejoinJourney());
    assert.ok(game.routeJourney("london","city"));
    near(distance(up,game.rover.up,world.radius),0);
    game.leaveJourney();
  }
});

test("saved car on the town airport spur resumes parked at Runway 36",() => {
  const {game,data,load} = expedition();
  game.startJourney({from:"london",to:"london",target:"airport",rate:5000});
  game.step(2);
  game.persist();
  const key = [...data.keys()].find(k => k.includes(".journey."));
  const save = JSON.parse(data.get(key));
  delete save.journey.trip.hubLength;
  save.journey.trip.metres = 4469.620834523571;
  Object.assign(save.rover,game.journey.hub.town.pose(10.4,485.3923));
  data.set(key,JSON.stringify(save));
  const copy = load();
  assert.ok(copy.resumeJourney() && copy.journey.arrived);
  near(distance(copy.rover.up,game.rover.up,world.radius),0);
  copy.boardPlane();
  assert.equal(copy.plane.dock,"airport");
  Object.assign(save.journey,{origin:"airport",target:"city"});
  save.journey.trip.metres = 3828.069928056784;
  data.set(key,JSON.stringify(save));
  const departed = load();
  assert.ok(departed.resumeJourney() && departed.journey.arrived);
  assert.equal(departed.journey.target,"city");
});

test("World roads shares the dashboard and restores a lap separately from the A7",t => {
  const {game,panel,get} = dashboard(t,{...world,earthMap:() => ({width:1,height:1,pixels:[0,0,0,0]})});
  assert.equal(get("world-roads").hidden,false);
  panel.world.open(true);
  assert.ok(get("world-from").disabled && get("world-origin").disabled);
  assert.equal(get("world-origin").value,"shipyard");
  assert.equal(get("world-to").options.length,100);
  const kind = get("world-kind");
  kind.value = "-1";
  kind.onchange();
  get("world-go").onclick();
  assert.equal(game.journey.lap,-1);
  assert.match(location.href,/motorway=world/);
  panel.press("KeyT");
  assert.equal(game.journey.rate,20);
  game.step(1);
  panel.open();
  assert.ok(panel.paused);
  const pressP = tagName => get("world-plan").onkeydown({code:"KeyP",target:{tagName},stopPropagation() {}});
  pressP("SELECT");
  assert.ok(panel.paused,"typing a city name starting with P keeps the drive paused");
  pressP("BUTTON");
  assert.ok(!panel.paused);
  panel.open();
  const travelled = game.journey.metres;
  get("world-leave").onclick();
  assert.equal(game.mode,"orbit");
  assert.ok(!panel.paused);
  get("world-roads").onclick();
  assert.equal(kind.value,"saved");
  get("world-go").onclick();
  near(game.journey.metres,travelled);
  assert.equal(game.journey.lap,-1);
  panel.leave();
  game.startMotorway();
  panel.modeChanged();
  assert.ok(get("world-roads").hidden);
});

test("gas giants have no surface settlements or road planner",() => {
  assert.equal(createSettlements(destination("saturn")),null);
});

for (const base of [MARS,destination("exo-0-c2"),ENCELADUS]) {
  test(base.name+" map, changing exits, traffic and resuming a city trip",t => {
    const {world} = createSettlements(base,() => ({getItem() {}}));
    let samples = 0, detailed = 0;
    const planet = {...world,motorway:base === ENCELADUS ? null : world.motorway,
      coarseSurface(up,out) { samples++; return world.coarseSurface(up,out); },
      surface(up,out) { detailed++; return world.surface(up,out); }};
    const {game,panel,get} = dashboard(t,planet);
    assert.equal(get("world-roads").hidden,false);
    assert.equal(get("motorway").hidden,!planet.motorway);
    panel.world.open(true);
    const start = world.graph.lap()[0], end = get("world-to").value;
    assert.equal(get("world-from").value,start);
    assert.equal(get("world-from").disabled,false);
    assert.notEqual(end,start);
    assert.equal(world.graph.byId.get(end).kind,"city");
    assert.ok(get("world-status").textContent.includes(base.name));
    assert.ok(get("world-map").ariaLabel.includes(base.name));
    assert.doesNotMatch(get("world-save").textContent,/A7/);
    assert.deepEqual(get("world-origin").options.map(o => o.value),
      base.climate.pressureKPa ? ["city","airport","spaceport"] : ["city","spaceport"]);
    const count = samples;
    assert.ok(count > 0 && count < 40000);
    assert.equal(detailed,0,"The planner must not survey detailed roads");
    get("world-go").onclick();
    assert.equal(game.mode,"journey");
    game.setJourneyRate(20);
    for (let i = 0; !game.journey.road && i < 60; i++) game.step(.5);
    const j = game.journey;
    assert.ok(j.road && j.traffic.cars.length);
    panel.open();
    const to = get("world-to");
    to.value = start;
    to.onchange();
    get("world-target").value = "spaceport";
    get("world-rate").value = "5000";
    get("world-rate").onchange();
    get("world-go").onclick();
    assert.equal(j.to,start);
    assert.equal(j.target,"spaceport");
    assert.equal(samples,count);
    const travelled = j.metres;
    panel.leave();
    get("world-roads").onclick();
    get("world-go").onclick();
    near(game.journey.metres,travelled);
    for (let i = 0; !game.journey.arrived && i < 300; i++) game.step(.2);
    assert.ok(game.journey.arrived);
    assert.equal(departurePad(game).town,world.network.hub(world.graph.byId.get(start)).town);
    panel.modeChanged();
    panel.update();
    assert.equal(get("world-shipyard").hidden,true);
    assert.equal(get("road-plane").hidden,!base.climate.pressureKPa);
    assert.equal(get("road-ship").hidden,false);
    if (!base.climate.pressureKPa) {
      game.boardPlane();
      assert.equal(game.mode,"journey");
    }
    panel.press("KeyR");
    assert.equal(get("world-origin").value,"spaceport");
    get("world-go").onclick();
    assert.equal(game.journey.origin,"spaceport");
    assert.ok(!game.journey.arrived);
  });
}
