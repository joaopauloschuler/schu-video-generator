import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {EARTH,MOON,MARS,IO,TITAN,ENCELADUS} = await import("vidgen/planet-worlds");
const {advance,headingVector,latLon,onGlobe} = await import("vidgen/planet-surface");
const {settlementPlan,settledWorld,streetClearance} = await import("vidgen/planet-settlements");
const {surfacePoint} = await import("vidgen/planet-engine");
const {createCity} = await import("vidgen/planet-city");
const {createSettlements} = await import("../games/spacesimulator/mars-explorer-settlements.mjs");
const {createExpedition} = await import("../games/spacesimulator/mars-explorer-expedition.mjs");
const {townPanel} = await import("../games/spacesimulator/mars-explorer-towns.mjs");
hook.deregister();

const near = (a,b,tolerance = .00001) => assert.ok(Math.abs(a-b) < tolerance,`${a} ≈ ${b}`);
const pose = ({lat,lon,heading}) => {
  const up = onGlobe(lat,lon);
  return {up,forward:headingVector(up,heading)};
};
const playerTowns = book => book.towns.filter(t => t.site.id.startsWith("town-"));
function memory() {
  const data = new Map();
  return () => ({
    getItem:k => data.get(k) ?? null, setItem:(k,v) => data.set(k,v), removeItem:k => data.delete(k),
  });
}

test("a normal deployment starts on the circuit and drives directly to the airport",() => {
  for (const base of [EARTH,MOON]) {
    const storage = memory();
    const {world,starter,towns:[town]} = createSettlements(base,storage);
    const game = createExpedition(storage,world);
    game.site = starter;
    game.descend();
    game.step(32);
    game.deploy();
    const {x,z} = town.local(game.rover.up);
    near(x,-10,.05);
    near(z,-7,.05);
    assert.deepEqual(town.loop[0],town.loop.at(-1));
    game.step(21.41,{forward:1});
    const at = town.local(game.rover.up);
    near(at.z,town.airport.z,3);
    near(at.x,town.airport.x,.1);
    assert.ok(town.runway.length >= 1000);
    assert.ok(town.spaceport.z > town.runway.z+town.runway.length);
    assert.equal(town.local(town.up.map(n => -n)),null);
  }
});

test("road grades, runway and pad meet the same terrain at the poles and across the date line",() => {
  for (const [base,lat] of [[EARTH,39],[MOON,90],[ENCELADUS,-89.9]]) {
    const town = settlementPlan(base,{lat,lon:base === EARTH ? -99 : 180,heading:75});
    const world = settledWorld(base,[town]);
    for (const [x,z] of [...town.roads.flatMap(r => r.points),[-10,1420],[170,2500],[216,3290]]) {
      const {up} = town.pose(x,z);
      const local = town.local(up);
      near(local.x,x);
      near(local.z,z);
      const p = surfacePoint(up,0,world).sub(town.origin);
      near(p.dot(town.normal),town.grade(z));
      near(p.dot(town.right),x);
      near(p.dot(town.forward),z);
      near(world.height(up),world.ground(up).height);
      assert.ok(world.surface(up).graded);
    }
    const away = town.pose(1100,400).up;
    assert.equal(world.height(away),base.height(away));
  }
});

test("new foundations leave London's runway clear without dropping a saved outpost",() => {
  const storage = memory(), book = createSettlements(EARTH,storage);
  const site = book.world.shipyard.runwayPose(2100,-31);
  assert.match(book.found("New outpost",site).error,/Runway 36/);
  const [lat,lon] = latLon(site.up);
  const record = {name:"Old outpost",level:1,lat,lon,heading:0};
  storage().setItem("schu.earth-explorer.settlements.v1",JSON.stringify([record]));
  const restored = createSettlements(EARTH,storage), [town] = playerTowns(restored);
  near(town.site.lat,lat);
  near(town.site.lon,lon);
  assert.match(restored.grow(town).error,/Runway 36/);
});

test("found, grow and revisit a named settlement independently of rover saves and other worlds",() => {
  const storage = memory();
  const book = createSettlements(MARS,storage);
  const first = book.found("  Ares 1  ",pose(MARS.sites[0])).town;
  assert.equal(first.site.name,"Ares 1");
  assert.equal(first.airport,null);
  assert.ok(book.found("Clash",first.pose(100,0)).error);
  assert.ok(book.found("ARES 1",pose(MARS.sites[2])).error);
  assert.match(book.grow(first,[first.pose(79,18).up]).error,/vehicle/);
  const next = book.grow(first).town;
  assert.ok(next.airport && !next.spaceport && next.blocks.length > first.blocks.length);
  const town = book.grow(next).town;
  assert.ok(town.spaceport && book.grow(town).error);
  assert.ok(book.found("Outpost",pose(MARS.sites[2])).town);
  assert.equal(playerTowns(createSettlements(MOON,storage)).length,0);
  const flight = createExpedition(storage,book.world);
  flight.site = town.site;
  flight.descend();
  flight.step(32);
  flight.deploy();
  const orphan = createExpedition(storage,MARS);
  assert.equal(orphan.mode,"rover");
  assert.equal(orphan.site.id,"pin");
  const resume = createSettlements(MARS,storage);
  const trip = createExpedition(storage,resume.world);
  assert.equal(trip.mode,"rover");
  assert.equal(trip.site.name,"Ares 1");
  trip.board();
  trip.launch();
  trip.restart();
  const saved = playerTowns(createSettlements(MARS,storage));
  assert.equal(saved.length,2);
  assert.deepEqual(saved[0].site,town.site);
  assert.equal(saved[1].site.level,1);
});

test("expanding an older outpost cannot invalidate a rotated neighbour on reload",() => {
  const storage = memory();
  const book = createSettlements(MARS,storage);
  const first = book.found("First",pose(MARS.sites[0])).town;
  const second = book.found("Second",first.pose(1100,2760,45)).town;
  assert.match(book.grow(first).error,/space between settlements/);
  assert.deepEqual(playerTowns(createSettlements(MARS,storage)).map(t => t.site),[first.site,second.site]);
});

test("an older lunar outpost takes priority over a generated road and remains the only player record",() => {
  const storage = memory(), book = createSettlements(ENCELADUS,storage);
  const {center,heading} = book.world.motorway, site = {...center,heading,level:1,name:"Old Base"};
  assert.match(book.found(site.name,pose(site)).error,/motorway/);
  const key = "schu.enceladus-explorer.settlements.v1";
  storage().setItem(key,JSON.stringify([site]));
  const restored = createSettlements(ENCELADUS,storage);
  assert.equal(restored.towns,restored.world.settlements);
  assert.notDeepEqual(restored.world.motorway.center,center);
  const town = restored.grow(restored.towns[0]).town;
  assert.equal(town.site.level,2);
  assert.deepEqual(JSON.parse(storage().getItem(key)),[town.site]);
});

test("reject seas, live vents and corrupt records, and keep a playable session without storage",() => {
  for (const [world,id] of [[EARTH,"coral"],[TITAN,"ligeia"],[IO,"pele"]]) {
    const book = createSettlements(world,memory());
    assert.ok(book.found("Unsafe",pose(world.sites.find(s => s.id === id))).error);
  }
  const earth = createSettlements(EARTH,memory());
  const flight = createExpedition(memory(),earth.world);
  flight.site = EARTH.sites.find(s => s.id === "sahara");
  flight.descend();
  flight.step(32);
  flight.deploy();
  assert.ok(earth.found("Dune City",flight.rover,[flight.rover.up,flight.sample().up]).town);
  const record = {...MARS.sites[0],name:"Aurora",level:2};
  const data = [null,{...record,name:"<tag>"},{...record,level:9},{...record,lon:365},
    {...record,heading:null},record,record];
  const book = createSettlements(MARS,() => ({getItem:() => JSON.stringify(data)}));
  assert.equal(playerTowns(book).length,1);
  assert.equal(book.towns[0].site.name,"Aurora");
  const denied = createSettlements(MARS,() => { throw Error("blocked"); });
  assert.ok(denied.found("New Base",pose(MARS.sites[0])).town);
  assert.equal(denied.saved,false);
  assert.equal(denied.world.sites.at(-1).name,"New Base");
});

test("the Earth city and lunar base build and release finite mesh data",t => {
  const context = {fillRect() {},fillText() {},createLinearGradient:() => ({addColorStop() {}})};
  globalThis.document = {createElement:() => {
    context.canvas = {getContext:() => context};
    return context.canvas;
  }};
  t.after(() => {delete globalThis.document;});
  for (const world of [EARTH,MOON]) {
    const town = createSettlements(world,memory()).towns[0];
    const city = createCity(world,town);
    assert.ok(city.object.children.length >= 2);
    city.object.traverse(obj => {
      if (obj.geometry) assert.ok(obj.geometry.attributes.position.array.every(Number.isFinite));
    });
    city.dispose();
    assert.equal(city.object.children.length,0);
  }
});

test("building clearance stops a turning rover but leaves the full circuit unobstructed",() => {
  const {world,towns:[town]} = createSettlements(EARTH,memory());
  for (const road of town.roads) {
    const path = road.points.map(([x,z]) => town.pose(x,z).up);
    for (let i = 1; i < path.length; i++) assert.equal(streetClearance(world,path[i-1],path[i]),1);
  }
  const flight = createExpedition(memory(),world);
  flight.site = town.site;
  flight.descend();
  flight.step(32);
  flight.deploy();
  Object.assign(flight.rover,town.pose(-10,66,90),{rate:20});
  flight.step(.5,{forward:1});
  assert.equal(flight.rover.speed,0);
  near(town.local(flight.rover.up).x,11.95,.01);
  flight.step(1,{forward:-1});
  assert.ok(flight.rover.speed < 0);
});

test("a high-warp crossing on a small moon stops at the first building's margin",() => {
  const town = settlementPlan(ENCELADUS,ENCELADUS.sites[0]);
  const world = settledWorld(ENCELADUS,[town]);
  const {up,forward} = town.pose(-20000,66,90);
  const travel = 32*5000*.16;
  const end = advance(up,forward,travel,world.radius);
  const fraction = streetClearance(world,up,end.up);
  const hit = advance(up,forward,travel*fraction,world.radius);
  near(town.local(hit.up).x,-69);
});

test("the settlement panel builds at the lander, expands, retargets and selects a return flight",t => {
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id,{
      showModal() {},close() {},replaceChildren(...list) { this.options = list; this.selectedIndex = list.length ? 0 : -1; },
      get value() { return this.options?.[this.selectedIndex]?.value ?? this.text; },
      set value(id) {
        if (this.options) this.selectedIndex = this.options.findIndex(option => option.value === id);
        else this.text = id;
      },
    });
    return elements.get(id);
  };
  globalThis.document = {getElementById:get};
  globalThis.Option = class { constructor(text,value) { this.value = value; } };
  t.after(() => {delete globalThis.document; delete globalThis.Option;});
  const storage = memory(), book = createSettlements(MARS,storage);
  const flight = createExpedition(storage,book.world);
  const ui = townPanel(book,flight,{open() {},close() {},locationText() {},rebuild() {},
    choose(site) { flight.site = site; }});
  flight.descend();
  flight.step(32);
  get("settlements").onclick();
  assert.equal(get("found").hidden,false);
  get("town-name").value = "Borealis";
  get("found").onsubmit({preventDefault() {}});
  assert.equal(get("grow").hidden,false);
  get("grow").onclick();
  get("grow").onclick();
  assert.equal(get("grow").hidden,true);
  flight.deploy();
  get("settlements").onclick();
  assert.equal(get("bearings").hidden,false);
  get("route").onclick({target:{dataset:{target:"spaceport"},textContent:"Spaceport"}});
  near(playerTowns(book)[0].local(ui.beacon.up).z,3260);
  flight.restart();
  get("settlements").onclick();
  assert.equal(get("visit-town").hidden,false);
  get("town").value = playerTowns(book)[0].site.id;
  get("visit-town").onclick();
  assert.equal(flight.site.name,"Borealis");
});
