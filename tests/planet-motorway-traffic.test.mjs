import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {Matrix4,Vector3,PerspectiveCamera} = await import("three");
const {createMotorwayView} = await import("vidgen/planet-motorway-view");
const {EARTH,MARS,MOON} = await import("vidgen/planet-worlds");
const {motorwayFleet} = await import("vidgen/planet-motorway-fleet");
const {motorwayMaterial} = await import("vidgen/planet-motorway-material");
const {createMotorway,motorwayFor} = await import("vidgen/planet-motorway");
const {trafficCapacity} = await import("vidgen/planet-motorway-traffic");
const {atStop,continueDrive,driveDeck,driveMotorway,motorwayTrip,readTrip,remaining,requestLane,
  selectExit,setTraffic} = await import("../games/spacesimulator/mars-explorer-motorway.mjs");
hook.deregister();

const road = createMotorway(EARTH);

function drive(direction = 1,s = road.showcase) {
  const trip = motorwayTrip(road,s,direction);
  const rover = {speed:110/3.6,cruise:true,odometer:0,travel:0};
  function step(dt,stick) {
    driveMotorway(road,trip,rover,dt,stick);
  }
  return {rover,trip,step};
}

function place(trip,metres,lane,kmh,kind = "car") {
  const {direction,traffic} = trip;
  const car = {id:++traffic.serial,s:trip.s+direction*metres,direction,lane,kind,kmh,
    speed:kmh/3.6,offset:direction*road.lanes.centers[lane],lateral:0,braking:false};
  traffic.cars.push(car);
  return car;
}

function checkGaps(trip) {
  const cars = trip.traffic.cars;
  assert.ok(cars.length <= trafficCapacity);
  const player = trip.navigation?.metres == null ? trip : road.project(driveDeck(road,trip).up);
  const half = car => car.kind === "lorry" ? 6.2 : 2.7;
  for (let i = 0; i < cars.length; i++) {
    const car = cars[i];
    assert.ok(car.speed >= 0 && car.speed*3.6 <= road.profile(car.s).limit+.001);
    for (let j = -1; j < i; j++) {
      const other = j < 0 ? player : cars[j];
      if (!other || Math.abs(other.offset-car.offset) > 2.9) continue;
      const gap = Math.abs(other.s-car.s)-half(car)-half(other);
      assert.ok(gap >= 5,`gap ${gap} at ${car.s}, car ${car.id} and ${other.id ?? 'player'}`);
    }
  }
}

for (const direction of [1,-1]) {
  test("traffic in both directions throughout a 500 km drive, direction "+direction,() => {
    const {trip,rover,step} = drive(direction,direction === 1 ? 0 : road.length);
    rover.speed = 0;
    trip.cruiseKmh = 130;
    let passes = 0, following = 0, oncoming = 0;
    for (let t = 0; t < 22000 && remaining(road,trip); t += 3) {
      const behind = trip.traffic.cars.filter(c => c.direction === direction && direction*(c.s-trip.s)<0);
      step(3);
      if (behind.some(c => direction*(c.s-trip.s)>0)) passes++;
      if (trip.following) following++;
      if (trip.traffic.cars.some(c => c.direction === -direction && Math.abs(c.s-trip.s) < 60)) oncoming++;
      assert.ok(rover.speed*3.6 <= road.profile(trip.s).limit+.001);
      checkGaps(trip);
    }
    assert.equal(remaining(road,trip),0);
    assert.ok(passes > 0 && following > 0 && oncoming > 0);
    assert.equal(rover.speed,0);
  });

  test("blind spot, adaptive following and overtaking a slower vehicle, direction "+direction,() => {
    const {trip,rover,step} = drive(direction);
    trip.traffic.cars.length = 0;
    const passing = place(trip,4,0,129);
    const lead = place(trip,83,1,99,"estate");
    assert.ok(!requestLane(road,trip,rover,0));
    assert.equal(trip.lane,1);
    assert.ok(trip.blocked > 0);
    step(16);
    assert.ok(direction*(passing.s-trip.s) > 45);
    assert.ok(trip.following && rover.speed < trip.cruiseKmh/3.6);
    assert.ok(requestLane(road,trip,rover,0));
    for (let i = 0; i < 45; i++) {
      step(1);
      checkGaps(trip);
    }
    assert.ok(direction*(trip.s-lead.s) > 0);
    assert.equal(trip.lane,0);
  });
}

test("holding either steering key makes a safe gap even with traffic matching cruise",() => {
  for (const direction of [1,-1]) for (const lane of [0,1]) {
    const {trip,rover,step} = drive(direction);
    trip.traffic.cars.length = 0;
    trip.lane = 1-lane;
    trip.offset = direction*road.lanes.centers[trip.lane];
    place(trip,0,lane,110);
    const stick = {right:lane ? 1 : -1};
    step(.1,stick);
    assert.ok(trip.blocked > 0 && trip.lane !== lane);
    for (let i = 0; i < 150; i++) {
      step(.1,stick);
      checkGaps(trip);
    }
    assert.ok(rover.cruise && trip.lane === lane && !trip.blocked);
    assert.ok(Math.abs(trip.offset-direction*road.lanes.centers[lane]) < .01);
  }
});

test("a released steering key cannot commit a delayed lane change",() => {
  const {trip,step} = drive();
  step(.1,{right:-1});
  assert.ok(trip.blocked > 0);
  step(20);
  assert.equal(trip.lane,1);
  assert.equal(trip.blocked,0);
});

test("a stationary driver still sees new traffic and passing vehicles",() => {
  const {trip,rover,step} = drive();
  const serial = trip.traffic.serial;
  step(5,{forward:-1});
  const stopped = trip.s;
  const passed = new Set();
  for (let i = 0; i < 240; i++) {
    step(.5);
    checkGaps(trip);
    for (const car of trip.traffic.cars) {
      if (car.direction > 0 && car.s > trip.s && car.id > serial) passed.add(car.id);
    }
  }
  assert.equal(stopped,trip.s);
  assert.equal(rover.speed,0);
  assert.ok(passed.size > 0);
  step(5,{forward:1});
  assert.ok(rover.speed > 0);
});

test("a paused snapshot resumes deterministically, corrupt car data regenerates and a clear road stays clear",() => {
  const {trip,rover,step} = drive();
  step(20);
  const save = JSON.parse(JSON.stringify({...trip,speed:rover.speed,cruise:rover.cruise}));
  const resume = readTrip(road,save), copy = {...rover};
  step(18);
  driveMotorway(road,resume,copy,18);
  assert.deepEqual(resume.traffic,trip.traffic);
  assert.equal(resume.s,trip.s);
  save.traffic.cars[0].speed = -7;
  assert.ok(readTrip(road,save).traffic.cars.every(c => c.speed >= 0));
  setTraffic(road,trip,false);
  step(20);
  assert.equal(rover.speed,trip.cruiseKmh/3.6);
  assert.equal(readTrip(road,{...trip,speed:rover.speed}).traffic,false);
});

test("late guidance finds a gap, takes the slip and rejoins safely",() => {
  for (const dir of [1,-1]) for (const lead of [-15,3]) {
    const junction = road.junctions.find(j => j.stop.s === 250000);
    const {trip,rover,step} = drive(dir,junction.exitS(dir)-dir*245);
    rover.speed = 130/3.6;
    trip.cruiseKmh = 130;
    trip.traffic.cars.length = 0;
    place(trip,lead,1,129);
    trip.lane = 0;
    trip.offset = dir*road.lanes.centers[0];
    assert.ok(selectExit(road,trip,rover,junction.stop.s,"service"));
    assert.equal(trip.lane,0);
    for (let i = 0; i < 900 && !atStop(road,trip); i++) {
      const speed = rover.speed;
      step(.2);
      assert.ok(speed-rover.speed < 1.1);
      checkGaps(trip);
    }
    assert.ok(atStop(road,trip));
    assert.ok(continueDrive(road,trip,rover));
    for (let i = 0; i < 900 && trip.navigation; i++) {
      const speed = rover.speed;
      step(.2);
      assert.ok(speed-rover.speed < 1.1);
      checkGaps(trip);
    }
    assert.ok(!trip.navigation);
    assert.equal(trip.lane,1);
  }
});

test("traffic changes lanes to pass a lorry, then returns right",() => {
  const {trip,step} = drive();
  trip.traffic.cars.length = 0;
  const passing = place(trip,130,1,130), truck = place(trip,225,1,85,"lorry");
  let overtook = false;
  for (let t = 0; t < 35; t += .5) {
    step(.5);
    if (Math.abs(passing.s-truck.s) < 5 && truck.offset-passing.offset > 3) overtook = true;
    checkGaps(trip);
  }
  assert.ok(overtook && passing.lane === 1 && passing.s > truck.s);
});

test("a fast rear approach blocks a lane change and an emergency stop cannot cause a pileup",() => {
  const {trip,rover,step} = drive();
  trip.traffic.cars.length = 0;
  rover.speed = 16;
  place(trip,-110,0,130);
  place(trip,-75,1,119);
  assert.ok(!requestLane(road,trip,rover,0));
  rover.speed = 0;
  rover.cruise = false;
  const seen = new Set(trip.traffic.cars.map(c => c.id));
  for (let t = 0; t < 30; t += .2) {
    step(.2);
    checkGaps(trip);
    for (const car of trip.traffic.cars) {
      if (!seen.has(car.id)) assert.ok(Math.abs(car.s-trip.s) > 500);
      seen.add(car.id);
    }
  }
});

test("visible vehicles face the direction of travel on the deck and disappear in clear mode",() => {
  const view = createMotorwayView(road), camera = new PerspectiveCamera();
  for (const s of [246900,248150]) {
    const trip = motorwayTrip(road,s);
    const deck = road.sample(s);
    camera.position.fromArray(deck.up).multiplyScalar(road.radius+deck.height+4);
    view.update(camera,{traffic:trip.traffic});
    const directions = new Set();
    view.object.traverse(mesh => {
      if (!mesh.isInstancedMesh || mesh.material.transparent) return;
      for (let i = 0; i < mesh.count; i++) {
        const frame = new Matrix4();
        mesh.getMatrixAt(i,frame);
        const contact = new Vector3().setFromMatrixPosition(frame).add(mesh.parent.position);
        const height = contact.length()-road.radius, hit = road.project(contact.normalize().toArray());
        const direction = Math.sign(hit.offset);
        const forward = new Vector3(...road.sample(hit.s).forward).multiplyScalar(direction);
        assert.ok(new Vector3(0,0,-1).transformDirection(frame).dot(forward) > .99);
        assert.ok(Math.abs(height-hit.height) < .01);
        directions.add(direction);
      }
    });
    assert.equal(directions.size,2);
    setTraffic(road,trip,false);
    view.update(camera,{traffic:trip.traffic});
    assert.ok(!view.object.getObjectByProperty("isInstancedMesh",true));
  }
  view.dispose();
});

test("planetary traffic keeps the lane envelope, working lights and four fleet batches", t => {
  for (const route of [road,motorwayFor(MARS),motorwayFor(MOON)]) {
    const material = motorwayMaterial(route), fleet = motorwayFleet(route,material);
    t.after(() => { fleet.dispose(); material.dispose(); });
    const {traffic} = motorwayTrip(route,route.showcase);
    const deck = route.sample(route.showcase);
    traffic.cars[0].braking = true;
    fleet.update(new Vector3(...deck.up).multiplyScalar(route.radius+deck.height+4),traffic.cars);
    const batches = fleet.object.children;
    assert.equal(batches.length,4);
    assert.ok(batches[3].material.transparent && batches[3].count > 0);
    for (const {geometry,count} of batches.slice(0,3)) {
      const {position,panel,lights} = geometry.attributes;
      assert.ok(count > 0 && position.count <= 7200);
      const truck = lights.getZ(0);
      geometry.computeBoundingBox();
      const {min,max} = geometry.boundingBox;
      assert.ok(Math.abs(min.y) < .001 && max.y < 4);
      assert.ok(Math.max(-min.x,max.x) < route.lanes.laneWidth/2);
      assert.ok(Math.max(-min.z,max.z) < (truck ? 6.4 : 2.8));
      const surfaces = new Set();
      for (let i=0;i<panel.count;i++) surfaces.add(panel.getW(i));
      assert.ok(surfaces.has(3) && surfaces.has(4));
      assert.equal(surfaces.has(5),route !== road);
    }
    assert.equal(batches[0].geometry.attributes.lights.getY(0),1);
  }
});
