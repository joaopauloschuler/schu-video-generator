import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";
import {PerspectiveCamera,Vector3} from "../src/vidgen/data/three/three.core.js";
import {starter} from "../games/spacesimulator/yard-blueprint.mjs";
import {createFlight,stepFlight} from "../games/spacesimulator/yard-flight.mjs";
import {flightTape} from "../games/spacesimulator/yard-replay.mjs";
import {flightCamera} from "../games/spacesimulator/yard-camera.mjs";
import {flightGeography} from "../games/spacesimulator/yard-geography.mjs";
import {ION_ALTITUDE,ION_SPEED,ION_RADIUS,stepEarth} from "../games/spacesimulator/yard-earth.mjs";
import {PAD,setFlightSurface,surfaceHeight} from "../games/spacesimulator/yard-launch.mjs";
import {RUNWAY_Z} from "../games/spacesimulator/yard-glide.mjs";
import {RUNWAY,runwayPosition} from "../games/spacesimulator/departure.mjs";
import {flyReturn} from "../games/spacesimulator/return.mjs";
import {MISSIONS,missionFlight} from "../games/spacesimulator/missions.mjs";
import {flightRecorder} from "../games/spacesimulator/recorder.mjs";
import {journeyFlight} from "../games/spacesimulator/journey.mjs";

const hook = planetImports();
const {flightEarth} = await import("../games/spacesimulator/yard-airspace.mjs");
const {aircraft,flyPlane,terminal,restorePlane} = await import("../games/spacesimulator/mars-explorer-aircraft.mjs");
const {streetClearance} = await import("vidgen/planet-settlements");
const {distance,tangentFrame,onGlobe} = await import("vidgen/planet-surface");
const {dot} = await import("vidgen/space-camera");
hook.deregister();

const saved = {lat:24.99743,lon:8,heading:30,level:1,name:"Desert airfield"};
const world = flightEarth(() => ({getItem:() => JSON.stringify([saved])}));
const {network,graph,shipyard} = world;
const {pose,toLocal,floor} = flightGeography(world);
const hub = network.hub(graph.byId.get("london")), {town} = hub;
const near = (a,b,eps = .00001) => assert.ok(Math.abs(a-b) < eps,`${a} ≈ ${b}`);

test("every London arm and facility can drive to and from the same Shipyard bay",() => {
  assert.equal(town.shipyard,shipyard);
  assert.deepEqual(hub.targets,["city","airport","spaceport","shipyard"]);
  assert.equal(network.hub(graph.byId.get("paris")).route("city","shipyard"),undefined);
  const links = graph.adjacency.get("london").map(link => link.edge);
  for (const target of [...links,"city","airport","spaceport","shipyard"]) {
    const entry = hub.route(target,"shipyard"), exit = hub.route("shipyard",target);
    const parked = entry.sample(entry.length), start = exit.sample(0);
    near(distance(parked.up,start.up,world.radius),0);
    near(dot(parked.forward,start.forward),1);
    near(start.height,parked.height);
    const {x,z} = town.local(parked.up);
    near(x,shipyard.parking.x);
    near(z,shipyard.parking.z);
    if (typeof target !== "string") continue;
    const loop = hub.route(target,target);
    for (let m = 0; m < loop.length; m += 7) {
      const a = loop.sample(m), b = loop.sample(m+7);
      assert.equal(streetClearance(world,a.up,b.up),1);
      const {x,z} = town.local(a.up), pad = shipyard.pad;
      assert.ok(Math.hypot(x-pad.x,z-pad.z) > pad.radius+25);
      assert.ok(Math.abs(a.curve) < .18 && Math.abs(a.grade) < .065);
      if (z > 1500) near(a.height-world.height(a.up),.036,.001);
    }
  }
  for (const {x,z} of [shipyard.pad,shipyard.hangar])
    assert.ok(streetClearance(world,town.pose(260,1810).up,town.pose(x,z).up) < 1);
});

test("Explorer uses the surveyed London threshold, heading and landing bounds",() => {
  assert.equal(town.runway,shipyard.runway);
  assert.equal(town.airport,shipyard.parking);
  const dock = pose => terminal({...pose,world,rate:1})?.dock;
  const start = shipyard.toEarth([0,0,RUNWAY_Z]).normalize().toArray();
  const plane = aircraft(world,town,"airport");
  near(distance(start,plane.up,world.radius),0);
  near(dot(plane.forward,tangentFrame(start).north),1);
  flyPlane(plane,2,{forward:1});
  assert.equal(plane.takeoff,"runway");
  const {across,along} = shipyard.runwayOffset(plane.up);
  near(across,0,.001);
  assert.ok(along>25 && along<32);
  plane.assist = "spaceport";
  flyPlane(plane,55);
  assert.equal(plane.dock,"spaceport");
  plane.assist = "airport";
  flyPlane(plane,55);
  assert.equal(plane.dock,"airport");
  near(distance(start,plane.up,world.radius),0);
  for (const [d,x,lands] of [[18,0,true],[1900,16,true],[2001,0,true],[5987,-16,true],
      [5987,19,false],[5989,0,false],[6001,0,false]]) {
    const up = shipyard.toEarth([x,0,RUNWAY_Z-d]).normalize().toArray();
    Object.assign(plane,shipyard.runwayPose(d,x),{dock:null,lift:1});
    near(distance(plane.up,up,world.radius),0);
    flyPlane(plane,.1,{sink:1});
    assert.equal(plane.dock,lands ? "airport" : null);
    if (lands) assert.equal(dock(plane),"airport");
  }
  const paris = network.hub(graph.byId.get("paris")).town;
  assert.equal(paris.runway.length,1040);
  assert.equal(dock(paris.pose(-10,475)),"airport");
  for (const z of [475,555,1200]) assert.equal(dock(town.pose(-10,z)),undefined);
  assert.ok(!world.surface(town.pose(-10,1200).up).graded);
  assert.equal(streetClearance(world,town.pose(-10,572).up,town.pose(84,572).up),1);
  const save = {id:"london",dock:"airport",speed:0,lift:0,takeoff:null};
  const parked = restorePlane(world,save,shipyard.runwayPose(5987,-16));
  near(shipyard.runwayOffset(parked.up).along,5987);
  near(shipyard.runwayOffset(parked.up).across,-16);
  const moved = restorePlane(world,save,town.pose(-10,555));
  near(distance(start,moved.up,world.radius),0);
  const rolling = restorePlane(world,{...save,dock:null,takeoff:"runway",speed:28},town.pose(-10,583));
  near(shipyard.runwayOffset(rolling.up).along,28);
  near(shipyard.runwayOffset(rolling.up).across,0);
  assert.equal(restorePlane(world,save,town.pose(0,0)),undefined);
});

test("Shipyard flight coordinates meet the graded runway and raised deck",() => {
  const {toEarth,toLocal,pavement} = shipyard;
  const up = p => p.clone().normalize().toArray();
  const start = toEarth([0,0,RUNWAY_Z]), end = toEarth([0,0,RUNWAY_Z-RUNWAY]);
  near(start.distanceTo(end),6000);
  assert.equal(town.runway.width,48);
  near(dot(end.sub(start).normalize().toArray(),tangentFrame(up(start)).north),1);
  const deck = toEarth([PAD.x,surfaceHeight(PAD.x,PAD.z),PAD.z]);
  const local = town.local(up(deck));
  near(local.x,shipyard.pad.x,.001);
  near(local.z,shipyard.pad.z,.001);
  near(deck.length()-world.radius-world.height(up(deck)),pavement+PAD.height);
  for (const x of [-24,0,24]) {
    let previous;
    for (let d = -200; d <= RUNWAY+400; d += 40) {
      const point = toEarth([x,0,RUNWAY_Z-d]), axis = up(point);
      const ground = world.surface(axis);
      assert.ok(ground.graded && !ground.grass && !ground.forest && !ground.depth);
      near(point.length()-world.radius-ground.height,pavement);
      near(world.coarseSurface(axis,{}).height,ground.height);
      assert.ok((network.locate(axis)?.distance ?? Infinity)>700);
      near(toLocal(point).z,RUNWAY_Z-d);
      if (previous) assert.equal(streetClearance(world,previous,axis),1);
      previous = axis;
    }
  }
});

test("wheels roll across the 2 km mark and touch down beside the far threshold",() => {
  const f = createFlight(starter("explorer"),{site:"runway"});
  const height = f.position[1], end = RUNWAY_Z-RUNWAY;
  setFlightSurface(f,floor);
  f.position[2] = RUNWAY_Z-1999.99;
  f.velocity[2] = -20;
  stepFlight(f);
  assert.ok(f.grounded && f.position[2]<RUNWAY_Z-2000);
  near(f.position[1],height);
  f.grounded = false;
  f.position = [0,height+.001,end+5];
  f.velocity = [0,-1,-30];
  stepFlight(f);
  assert.equal(f.result,"Landed");
  near(f.position[1],height);
  near(floor(f,24,end-f.position[2]),0);
  near(floor(f,25,0),-shipyard.pavement);
  near(floor(f,0,end-f.position[2]-1),-shipyard.pavement);
});

test("Shipyard uses the saved towns, exact London launch plane and continuous Earth altitude",() => {
  const town = world.settlements.find(t => t.site.name===saved.name);
  near(pose(toLocal(town.origin)).position.distanceTo(town.origin),0);
  for (const point of [[PAD.x,PAD.height,PAD.z],[0,0,RUNWAY_Z],[0,10,RUNWAY_Z-RUNWAY],[24,0,RUNWAY_Z-RUNWAY]]) {
    const at = pose(point);
    near(at.position.distanceTo(shipyard.toEarth(point)),0);
    near(at.quaternion.angleTo(shipyard.quaternion),0);
    toLocal(at.position).forEach((value,i) => near(value,point[i]));
    near(floor({position:point}),surfaceHeight(point[0],point[2]));
  }
  for (const y of [0,5000,6000,10000,12000,28000,40000,58000,100000,ION_ALTITUDE]) {
    const point = [0,y,RUNWAY_Z], at = pose(point);
    toLocal(at.position).forEach((value,i) => near(value,point[i]));
    const next = pose([0,y+.1,RUNWAY_Z]);
    near(next.position.distanceTo(at.position),.1,.003);
    near(next.quaternion.angleTo(at.quaternion),0);
    if (y>=40000) near(at.position.length(),world.radius+y);
  }
});

test("mission, campaign and replay distances share the Shipyard threshold and northbound approach",() => {
  const launch = missionFlight(MISSIONS.find(m => m.id==="runway"));
  const home = missionFlight(MISSIONS.find(m => m.id==="return"));
  const tape = flightRecorder(launch,() => []);
  const threshold = [0,0,RUNWAY_Z];
  const approach = {...home,stage:"glide",distance:-1200,altitude:85,crossTrack:-3};
  const orbit = {...launch,stage:"orbit",altitude:150000,distance:810000,orbitTime:30,elapsed:32,speed:7700};
  for (const [flight,point] of [
    [launch,threshold],[journeyFlight(),threshold],
    [orbit,[0,150000,RUNWAY_Z-810000-2*7700*12]],
    [approach,[-3,85,RUNWAY_Z+1200]],
    [{...home,stage:"rollout",altitude:0,distance:RUNWAY},[0,0,RUNWAY_Z-RUNWAY]],
  ]) {
    const position = runwayPosition(flight);
    assert.deepEqual(position,point);
    const {position:earth} = pose(position);
    if (flight===orbit) near(earth.length(),world.radius+flight.altitude);
    else near(earth.distanceTo(shipyard.toEarth(point)),0);
  }
  Object.assign(launch,orbit,{result:"Docked"});
  tape.record();
  const replay = tape.review();
  replay.seek(replay.last);
  assert.deepEqual(runwayPosition(replay.frame.flight),runwayPosition(orbit));
  replay.seek(0);
  assert.deepEqual(runwayPosition(replay.frame.flight),threshold);
});

test("Earth keeps moving from undocking through the deorbit burn",() => {
  const flight = missionFlight(MISSIONS.find(m => m.id==="return"));
  for (let i=0;i<15;i++) flyReturn(flight,{forward:-1},.25);
  const before = runwayPosition(flight)[2];
  assert.equal(flight.stage,"undock");
  flyReturn(flight,{forward:-1},.25);
  assert.equal(flight.stage,"burn");
  const clear = runwayPosition(flight)[2];
  near(before-clear,7700*12*.25);
  flyReturn(flight,{forward:1},.25);
  near(clear-runwayPosition(flight)[2],before-clear);
});

test("an orbital lap carries the same Earth under the ship, including an antipode replay seek",() => {
  const period = 2*Math.PI*ION_RADIUS/ION_SPEED;
  const p = new Vector3(0,ION_ALTITUDE,0), v = new Vector3(.6*ION_SPEED,0,-.8*ION_SPEED);
  const start = pose(p.toArray()), zero = new Vector3();
  for (let i=1;i<=600;i++) {
    stepEarth(p,v,zero,period/600);
    const at = pose(p.toArray()), angle = 2*Math.PI*i/600;
    near(at.position.length(),ION_RADIUS);
    near(at.position.dot(start.position)/ION_RADIUS**2,Math.cos(angle));
    near(at.position.clone().normalize().distanceTo(new Vector3(0,1,0).applyQuaternion(at.quaternion)),0);
  }
  near(pose(p.toArray()).position.distanceTo(start.position),0,.001);
  const flight = createFlight(starter("tug"),{site:"orbit"});
  flight.position[2] = 50-Math.PI*world.radius;
  const clip = flightTape({flight,options:{}});
  flight.elapsed = .1;
  flight.position[2] *= -1;
  clip.record();
  const middle = pose(clip.at(.05).flight.position);
  near(middle.position.clone().normalize().dot(start.position.clone().normalize()),-1);
});

test("Alpine terrain stays fixed under the chase camera and stops the descending hull",() => {
  const up = onGlobe(46.58,9.31), height = world.height(up);
  assert.ok(height>1000);
  const f = createFlight(starter("explorer"),{site:"runway"});
  f.grounded = false;
  f.position = toLocal(new Vector3(...up).multiplyScalar(world.radius+height));
  setFlightSurface(f,floor);
  for (const clearance of [700,200,85,1,0]) {
    f.position[1] = height+clearance;
    near(floor(f),height);
  }
  const camera = new PerspectiveCamera();
  flightCamera(camera)(f,"orbit",760,430,{orbit:new Vector3(0,-1,.1).normalize()});
  assert.ok(camera.position.y+height>=floor(f,camera.position.x,camera.position.z)+.299);
  f.velocity[1] = -35;
  stepFlight(f);
  assert.equal(f.result,"Crashed");
  assert.ok(f.position[1]>height && f.position[1]<height+15);
});
