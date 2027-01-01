import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {Box3,PerspectiveCamera,Vector3} = await import("three");
const {EARTH,MARS,MOON,worldById} = await import("vidgen/planet-worlds");
const {createPlanetRover} = await import("vidgen/planet-rover");
const {createMotorway,motorwayFor} = await import("vidgen/planet-motorway");
const {motorwayWorld} = await import("vidgen/planet-motorway-view");
const {createExpedition} = await import("../games/spacesimulator/mars-explorer-expedition.mjs");
const {arrivalURL,departurePad} = await import("../games/spacesimulator/mars-explorer-route.mjs");
const {adjustCruise,atStop,continueDrive,driveDeck,driveMotorway,plannedRoute,readTrip,remaining,selectExit,setTraffic,upcomingTurns} = await import("../games/spacesimulator/mars-explorer-motorway.mjs");
const {createSettlements} = await import("../games/spacesimulator/mars-explorer-settlements.mjs");
const {chaseMotorway,deckHeight,motorwayPanel} = await import("../games/spacesimulator/mars-explorer-motorway-view.mjs");
hook.deregister();

const road = createMotorway(EARTH), world = motorwayWorld(EARTH,road);
const near = (a,b,eps = 1e-5) => assert.ok(Math.abs(a-b) < eps,`${a} ≈ ${b}`);
function expedition(planet = world) {
  const data = new Map();
  const storage = () => ({getItem:k => data.get(k),setItem:(k,v) => data.set(k,v),removeItem:k => data.delete(k)});
  const load = arrival => createExpedition(storage,planet,{arrival});
  return {game:load(),data,load};
}

for (const base of [MARS,MOON,worldById("exo-12-b1")]) {
  test(base.name+" drives end to end via charging, spaceport and town roads",() => {
    const road = motorwayFor(base);
    const book = createSettlements(base,() => null,road);
    if (base === MOON) {
      assert.equal(book.towns[0].site.id,"crisium");
      assert.ok(book.towns[0].airport);
    }
    const {game,load} = expedition(book.world);
    game.descend();
    game.step(32);
    game.deploy();
    const original = game.rover;
    for (const direction of [1,-1]) {
      assert.ok(game.startMotorway(direction > 0 ? 0 : road.length,direction));
      const {rover,motorway:trip} = game;
      assert.ok(trip.traffic.cars.length);
      setTraffic(road,trip,false);
      const turns = upcomingTurns(road,{direction,s:road.showcase});
      for (const target of direction > 0 ? ["service","spaceport"] : ["city"]) {
        const {junction} = turns.find(t => t.junction.targets.includes(target));
        assert.ok(selectExit(road,trip,rover,junction.stop.s,target));
        game.step(road.length/20);
        assert.ok(atStop(road,trip));
        assert.deepEqual(load().savedMotorway.navigation,trip.navigation);
        if (target === "service") {
          assert.ok(game.serviceBreak("charge") && game.serviceBreak("cafe"));
        } else if (target === "spaceport") {
          assert.equal(departurePad(game).town,junction.town);
          assert.equal(junction.targets.includes("airport"),!!base.climate.pressureKPa);
          if (!base.climate.pressureKPa) {
            game.boardPlane();
            assert.equal(game.mode,"motorway");
          }
        }
        assert.ok(continueDrive(road,trip,rover));
        for (let i = 0; trip.navigation && i < 150; i++) game.step(4);
        assert.ok(!trip.navigation);
      }
      game.step(road.length/20);
      near(remaining(road,trip),0);
      near(road.project(rover.up).offset,direction*road.lanes.centers.at(-1));
      assert.equal(rover.speed,0);
      game.leaveMotorway();
      assert.equal(game.rover,original);
      assert.equal(load().mode,"rover");
    }
  });
}

for (const direction of [1,-1]) {
  test("cruise the full 500 km within every limit, stop clear of terminal, direction "+direction,() => {
    const {game} = expedition();
    game.startMotorway(direction > 0 ? 0 : road.length,direction);
    setTraffic(road,game.motorway,false);
    const {rover,motorway:trip} = game;
    assert.equal(trip.cruiseKmh,110);
    assert.ok(rover.cruise && rover.racer);
    adjustCruise(trip,rover,20);
    let maxSpeed = 0;
    for (let t = 0; t < 17000 && remaining(road,trip); t += 2) {
      driveMotorway(road,trip,rover,2);
      assert.ok(rover.speed*3.6 <= road.profile(trip.s).limit+.001);
      maxSpeed = Math.max(maxSpeed,rover.speed);
      near(road.project(rover.up).offset,direction*road.lanes.centers[1]);
    }
    near(maxSpeed*3.6,130);
    near(remaining(road,trip),0);
    near(rover.odometer,road.length-8,.001);
    game.step(4,{forward:1});
    assert.equal(rover.speed,0);
    assert.equal(rover.cruise,false);
  });
}

test("smooth lane changes in driver coordinates, manual brakes, coasting and cruise",() => {
  const {game} = expedition();
  for (const dir of [-1,1]) {
    game.startMotorway(road.showcase,dir);
    setTraffic(road,game.motorway,false);
    const {rover,motorway:trip} = game;
    near(rover.speed*3.6,110);
    game.step(.6,{right:-1});
    assert.ok(trip.offset*dir > 5 && trip.offset*dir < 8);
    game.step(10);
    near(trip.offset*dir,road.lanes.centers[0]);
    game.step(10,{right:1});
    near(trip.offset*dir,road.lanes.centers[1]);
    game.step(5,{forward:-1});
    assert.equal(rover.cruise,false);
    assert.equal(rover.speed,0);
    game.step(3,{forward:1});
    const speed = rover.speed;
    game.step(.5);
    assert.ok(rover.speed > 0 && rover.speed < speed);
    adjustCruise(trip,rover,-10);
    game.step(10);
    near(rover.speed*3.6,100);
  }
});

test("resume a lane change and a free drive without replacing the original rover or pending arrival",() => {
  const {game,load,data} = expedition();
  game.descend();
  game.step(32);
  game.deploy();
  game.step(.5,{forward:1}); // Start the A7 before the rover's next autosave.
  const original = game.rover;
  assert.ok(original.odometer > 0);
  game.startMotorway();
  const [[key,stored]] = data;
  setTraffic(road,game.motorway,false);
  game.step(1.3,{right:-1});
  const loaded = load();
  assert.equal(loaded.mode,"rover");
  near(loaded.rover.odometer,original.odometer);
  loaded.startMotorway(undefined,1,true);
  near(loaded.motorway.offset,game.motorway.offset);
  assert.equal(loaded.motorway.traffic,false);
  near(loaded.rover.speed,game.rover.speed);
  game.leaveMotorway();
  assert.equal(original,game.rover);
  loaded.step(5,{forward:-1});
  loaded.freeDrive();
  assert.equal(loaded.mode,"racer");
  assert.ok(road.project(loaded.rover.up).offset > road.lanes.barrier);
  loaded.step(2,{forward:1});
  const resumed = load(true);
  resumed.startMotorway(undefined,1,true);
  assert.equal(resumed.mode,"racer");
  near(road.project(resumed.rover.up).s,road.project(loaded.rover.up).s);
  resumed.rejoinMotorway();
  assert.equal(resumed.mode,"motorway");
  resumed.leaveMotorway();
  assert.equal(resumed.mode,"orbit");
  assert.ok(resumed.previousSite);
  assert.equal(data.get(key),stored);
  const href = "https://example.org/?world=earth&motorway=alpine";
  assert.ok(!arrivalURL(href,EARTH,MOON).searchParams.has("motorway"));
});

test("verge free drive stops at the guardrail and keeps new towns off the deck",() => {
  const {game} = expedition();
  game.startMotorway();
  game.step(5,{forward:-1});
  game.freeDrive();
  const {rover,motorway:trip} = game;
  rover.forward = road.sample(trip.s,23).right.map(v => -v);
  game.step(2,{forward:1});
  assert.ok(road.project(rover.up).offset > road.lanes.barrier);
  assert.equal(rover.speed,0);
  const edge = road.sample(trip.s,road.lanes.barrier+3.005);
  rover.up = edge.up;
  rover.forward = edge.right.map(v => -v);
  game.step(.5,{forward:1});
  assert.equal(rover.speed,0);
  game.step(.5,{forward:-1});
  assert.ok(road.project(rover.up).offset > edge.offset+1);
  const book = createSettlements(EARTH,() => null,road);
  assert.ok(book.found("Test",rover).error);
  const site = EARTH.sites.find(s => s.id === "prairie");
  assert.ok(book.world.sites.includes(site));
});

test("verge parking stays clear of slip roads on both sides of a junction",() => {
  const {game} = expedition();
  for (const station of [245000,250000]) for (const direction of [-1,1]) {
    for (const offset of [-588,588]) {
      game.startMotorway(station+offset,direction);
      game.freeDrive();
      assert.equal(game.mode,"motorway");
    }
  }
});

test("route picker resumes from orbit and leaves a free drive after rejoining",t => {
  const {game} = expedition();
  const elements = new Map();
  function element() {
    return {children:[],append(...items) { this.children.push(...items); },
      showModal() { this.open = true; },close() { this.open = false; }};
  }
  const get = id => {
    if (!elements.has(id)) elements.set(id,element());
    return elements.get(id);
  };
  globalThis.document = {getElementById:get,createElement:element};
  globalThis.location = {href:"https://example.org/?world=earth"};
  globalThis.history = {replaceState(state,title,url) { location.href = url.href; }};
  t.after(() => { delete globalThis.document; delete globalThis.location; delete globalThis.history; });
  const panel = motorwayPanel(road,game,{release() {},refresh() {},focus() {}});
  panel.modeChanged();
  assert.equal(get("motorway").hidden,false);
  get("motorway").onclick();
  get("drive-starts").children[0].onclick();
  assert.equal(game.mode,"motorway");
  panel.open();
  assert.deepEqual(game.savedMotorway.traffic,game.motorway.traffic);
  const traffic = get("road-traffic");
  assert.ok(traffic.checked);
  traffic.checked = false;
  traffic.onchange();
  assert.equal(game.savedMotorway.traffic,false);
  get("free-drive").onclick();
  assert.equal(game.mode,"racer");
  game.rejoinMotorway();
  panel.open();
  assert.ok(panel.paused && !get("leave-drive").hidden);
  get("leave-drive").onclick();
  assert.equal(game.mode,"orbit");
  assert.ok(!panel.paused && !location.href.includes("motorway"));
  panel.open();
  get("continue-drive").onclick();
  assert.equal(game.mode,"motorway");
  assert.equal(game.motorway.traffic,false);
});

test("a bad trip or unavailable storage leaves the quick drive usable",() => {
  const {game,load,data} = expedition();
  game.startMotorway();
  const [[key,stored]] = data, bad = JSON.parse(stored);
  bad.motorway.offset = 0;
  data.set(key,JSON.stringify(bad));
  assert.ok(!load().savedMotorway);
  const denied = createExpedition(() => { throw Error("blocked"); },world);
  denied.startMotorway();
  denied.step(1);
  assert.ok(denied.motorway.s > road.showcase);
  assert.equal(denied.persist(),false);
  denied.leaveMotorway();
  assert.equal(denied.mode,"orbit");
});

test("wheels touch the deck, the chase stays in the bore and free drive cannot start on a span",t => {
  const gradient = {addColorStop() {}};
  const ctx = {canvas:{},fillRect() {},fillText() {},createLinearGradient:() => gradient,createRadialGradient:() => gradient};
  globalThis.document = {createElement:() => ({getContext:() => ctx})};
  t.after(() => {delete globalThis.document;});
  const {game} = expedition(), model = createPlanetRover(world,{roadCar:true});
  const body = new Box3().setFromObject(model.object.getObjectByName("Hatchback"));
  const size = body.getSize(new Vector3());
  assert.ok(size.x < 2.35 && size.z > 4 && size.z < 4.6);
  assert.ok(body.min.y > .1 && body.max.y > 1.4 && body.max.y < 1.7);
  const wheels = model.object.getObjectsByProperty("name","Road tyre");
  assert.equal(wheels.length,4);
  const tyre = wheels[0].children[0].geometry;
  let disposed = 0;
  tyre.addEventListener("dispose",() => disposed++);
  for (const s of [246900,248150]) for (const dir of [1,-1]) {
    game.startMotorway(s,dir);
    const {rover,motorway:trip} = game;
    game.freeDrive();
    assert.equal(game.mode,"motorway");
    game.step(12,{right:-1});
    model.update({...rover,steer:.5,driveHeight:up => road.project(up).height});
    for (const tire of wheels) {
      near(tire.rotation.x,-rover.travel/.33);
      near(tire.rotation.y,tire.position.z < 0 ? -.205 : 0);
      const foot = tire.position.clone();
      foot.y -= .33;
      tire.parent.localToWorld(foot);
      near(foot.length(),road.radius+road.project(foot.normalize().toArray()).height);
    }
    for (const aspect of [.5,1.8]) for (const yaw of [-.4,.4]) {
      const camera = new PerspectiveCamera(49,aspect,.04,5e7);
      chaseMotorway(camera,road,trip,{yaw,pitch:.4,zoom:.82});
      const hit = road.project(camera.position.clone().normalize().toArray());
      const rise = camera.position.length()-road.radius-hit.height;
      assert.ok(hit.offset*dir > 2 && hit.offset*dir < 11 && rise > 2 && rise < 5.1);
      assert.ok(camera.getWorldDirection(new Vector3()).dot(new Vector3(...rover.forward)) > .85);
    }
  }
  model.dispose();
  assert.equal(disposed,1);
});

test("turnoffs are ordered by the split, with notice for a lane change and safe cancellation",() => {
  const {game} = expedition();
  for (const direction of [-1,1]) {
    game.startMotorway(road.showcase,direction);
    const {rover,motorway:trip} = game;
    const first = upcomingTurns(road,trip)[0], station = first.junction.stop.s;
    near(first.distance,direction*(first.junction.route(direction).exitS-trip.s));
    const select = target => selectExit(road,trip,rover,station,target);
    assert.ok(!select("invalid"));
    const target = direction === 1 ? "service" : "city";
    assert.ok(select(target));
    assert.ok(selectExit(road,trip,rover,null));
    trip.s = first.junction.exitS(direction)-direction*120;
    assert.ok(!select(target));
    game.step(12);
    assert.ok(!plannedRoute(road,trip));
    assert.ok((trip.s-first.junction.exitS(direction))*direction > 0);
  }
});

for (const [target,station,direction,back] of [
  ["service",250000,1,1],["city",254000,-1,1],["airport",245000,1,-1],["spaceport",254000,1,1],
]) {
  test(target+" via the slip and merge, including save, reload and boarding",() => {
    const {game,load} = expedition();
    const junction = road.junctions.find(j => j.stop.s === station);
    game.startMotorway(junction.exitS(direction)-direction*1450,direction);
    setTraffic(road,game.motorway,false);
    const {motorway:trip,rover} = game;
    adjustCruise(trip,rover,20);
    game.step(17,{right:-1});
    assert.ok(selectExit(road,trip,rover,station,target));
    const path = plannedRoute(road,trip);
    const departure = trip.s, before = rover.odometer;
    function checkSave() {
      game.persist();
      const restored = load();
      restored.startMotorway(undefined,1,true);
      assert.deepEqual(restored.motorway.navigation,trip.navigation);
      near(restored.rover.speed,rover.speed);
      near(new Vector3(...restored.rover.up).distanceTo(new Vector3(...rover.up))*world.radius,0);
    }
    checkSave();
    game.step(42,{right:-1});
    assert.equal(trip.lane,1);
    assert.ok(trip.navigation.metres > 0 && trip.navigation.metres < path.arrival);
    assert.ok(!selectExit(road,trip,rover,null));
    checkSave();
    game.step(8,{forward:-1});
    assert.equal(rover.speed,0);
    const halted = trip.navigation.metres;
    game.step(1,{right:1});
    near(trip.navigation.metres,halted);
    game.boardPlane();
    game.freeDrive();
    assert.equal(game.mode,"motorway");
    rover.cruise = true;

    function follow() {
      let crossed = false;
      const camera = new PerspectiveCamera(49,1.6,.04,5e7);
      for (let i = 0; i < 3000 && trip.navigation && !atStop(road,trip); i++) {
        const up = new Vector3(...rover.up), travel = rover.travel, speed = rover.speed;
        driveMotorway(road,trip,rover,.2,{right:-1});
        const deck = driveDeck(road,trip);
        near(up.distanceTo(new Vector3(...rover.up))*(world.radius+deck.height),rover.travel-travel,.035);
        assert.ok(rover.speed*3.6 <= deck.limit+.001);
        assert.ok(speed-rover.speed < .9,`${speed} -> ${rover.speed} at ${trip.navigation.metres-path.arrival} m`);
        if (!crossed && Math.abs(road.project(rover.up)?.offset) < 10 && trip.navigation?.metres > 600) {
          crossed = true;
          chaseMotorway(camera,road,trip);
          near(deckHeight(road,trip)(rover.up),deck.height);
          assert.ok(deck.height > world.height(rover.up)+6);
          assert.ok(camera.position.length() > world.radius+deck.height+2);
        }
      }
      return crossed;
    }
    const bridge = follow();
    assert.equal(bridge,target !== "service" && junction.stop.side !== direction);
    assert.ok(atStop(road,trip));
    checkSave();
    near(rover.odometer-before,Math.abs(path.exitS-departure)+path.arrival,.001);
    game.step(5,{forward:1});
    assert.equal(rover.speed,0);
    assert.equal(rover.cruise,false);
    if (target === "spaceport") assert.equal(departurePad(game).town,junction.town);
    if (target === "airport") {
      game.boardPlane();
      assert.equal(game.plane.dock,target);
      const resumed = load();
      resumed.startMotorway(undefined,1,true);
      assert.equal(resumed.plane.dock,target);
      game.drive("racer");
    } else game.freeDrive();
    assert.equal(game.mode,"racer");
    game.rejoinMotorway();
    assert.ok(atStop(road,game.motorway));
    const restoredTrip = game.motorway;
    if (!junction.town) assert.ok(!continueDrive(road,restoredTrip,rover,-direction));
    assert.ok(continueDrive(road,restoredTrip,rover,back));
    const loop = plannedRoute(road,restoredTrip);
    game.step(15);
    game.persist();
    const resumed = load();
    resumed.startMotorway(undefined,1,true);
    near(resumed.motorway.navigation.metres,restoredTrip.navigation.metres);
    const toMerge = loop.length-restoredTrip.navigation.metres, travel = rover.travel;
    resumed.step(520);
    assert.ok(!resumed.motorway.navigation);
    assert.equal(resumed.motorway.direction,back);
    near(resumed.rover.travel-travel,toMerge+back*(resumed.motorway.s-loop.joinS),.001);
    near(resumed.motorway.offset,back*road.lanes.centers.at(-1));
  });
}

test("reject malformed route saves before sampling an invalid leg",() => {
  const {game} = expedition();
  game.startMotorway();
  const {motorway,rover} = game;
  selectExit(road,motorway,rover,250000,"service");
  setTraffic(road,motorway,false);
  game.step(110);
  const good = {...motorway,speed:rover.speed};
  assert.ok(readTrip(road,good));
  for (const patch of [{target:"airport"},{target:undefined},{metres:-1},{metres:1e12},
    {metres:null},{station:254000},{returnDirection:-1},{returning:true}])
    assert.ok(!readTrip(road,{...good,navigation:{...good.navigation,...patch}}),JSON.stringify(patch));
});

test("battery covers a 500 km cruise, with auxiliary power after depletion",() => {
  const {game} = expedition();
  game.startMotorway(0,1);
  setTraffic(road,game.motorway,false);
  game.step(18000);
  assert.equal(remaining(road,game.motorway),0);
  near(game.motorway.battery,1-game.rover.odometer/560000);
  game.startMotorway();
  const trip = game.motorway;
  for (const battery of [NaN,null,-.01,1.1]) assert.ok(!readTrip(road,{...trip,speed:0,battery}));
  assert.equal(readTrip(road,{...trip,speed:0,battery:undefined}).battery,1);
  trip.battery = .00001;
  game.step(20);
  assert.equal(trip.battery,0);
  near(game.rover.speed*3.6,70);
});

test("free drive keeps the A7 car on reserve and the rover on its own power",() => {
  const {game} = expedition();
  game.startMotorway();
  game.step(5,{forward:-1});
  game.freeDrive();
  const battery = game.motorway.battery;
  game.drive("rover");
  game.step(2,{forward:1});
  assert.equal(game.motorway.battery,battery);
  game.drive("racer");
  game.motorway.battery = 0;
  game.step(3,{forward:1});
  near(game.rover.speed*3.6,70);
});

test("charge and café visits require parking and resume with their time and view",() => {
  const {game,load} = expedition();
  game.startMotorway();
  const {motorway:trip,rover} = game;
  assert.ok(selectExit(road,trip,rover,250000,"service"));
  const initial = trip.battery;
  assert.ok(!game.serviceBreak("charge"));
  assert.ok(!game.serviceBreak("cafe"));
  game.step(245);
  assert.ok(atStop(road,trip));
  assert.ok(trip.battery > 0 && trip.battery < initial);
  const camera = new PerspectiveCamera(49,1.7,.04,5e7);
  chaseMotorway(camera,road,trip);
  const bay = camera.position.clone();
  const hour = game.weather().hour, missing = 1-trip.battery;
  assert.ok(game.serviceBreak("charge"));
  near(game.weather().hour,hour+.75*missing);
  assert.equal(trip.battery,1);
  assert.ok(!game.serviceBreak("charge"));
  assert.ok(game.serviceBreak("cafe"));
  near(game.weather().hour,18.5);
  const resumed = load();
  resumed.startMotorway(undefined,1,true);
  near(resumed.weather().hour,18.5);
  assert.equal(resumed.motorway.battery,1);
  chaseMotorway(camera,road,resumed.motorway);
  assert.ok(camera.position.distanceTo(bay) > 12);
  assert.ok(resumed.serviceBreak("cafe"));
  chaseMotorway(camera,road,resumed.motorway);
  near(camera.position.distanceTo(bay),0);
  assert.ok(resumed.serviceBreak("cafe"));
  near(resumed.weather().hour,8);
  assert.ok(continueDrive(road,resumed.motorway,resumed.rover));
  assert.ok(!resumed.serviceBreak("cafe"));
  resumed.step(20);
  assert.ok(resumed.motorway.battery < 1);
});

test("free driving stops at chargers and terraces on either carriageway",() => {
  const {game} = expedition(), j = road.junctions.find(j => j.stop.s === 250000);
  for (const dir of [-1,1]) for (const along of [0,j.chargers[0].along]) {
    game.startMotorway(j.exitS(dir)-dir*360,dir);
    assert.ok(selectExit(road,game.motorway,game.rover,j.stop.s,"service"));
    game.step(200);
    game.freeDrive();
    assert.ok(!game.serviceBreak("charge"));
    const point = j.parking(dir,along,5.5), before = game.motorway.battery;
    game.rover.up = point.up;
    game.rover.forward = point.right;
    game.step(2,{forward:1});
    const x = dir*(road.project(game.rover.up).offset-j.parking(dir).offset);
    assert.ok(along ? x > 5.5 && x < 6 : x > 9 && x < 10);
    assert.equal(game.rover.speed,0);
    game.rejoinMotorway();
    assert.ok(game.motorway.battery < before);
  }
});
