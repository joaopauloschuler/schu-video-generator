import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {EARTH,MARS,MOON,TITAN,ENCELADUS,destination} = await import("vidgen/planet-worlds");
const {createEarth,createNetworkWorld} = await import("vidgen/planet-network-world");
const {createMotorwayView,motorwayWorld} = await import("vidgen/planet-motorway-view");
const {PerspectiveCamera} = await import("three");
const {createSettlements} = await import("../games/spacesimulator/mars-explorer-settlements.mjs");
const {createExpedition} = await import("../games/spacesimulator/mars-explorer-expedition.mjs");
const {settlementPlan} = await import("vidgen/planet-settlements");
const {distance,headingVector,onGlobe} = await import("vidgen/planet-surface");
hook.deregister();

let samples = 0;
const world = createEarth({...EARTH,surface(...args) { samples++; return EARTH.surface(...args); }});
const {network,graph,motorway} = world;
const edgeRoad = (a,b) => network.edgeRoad(graph.adjacency.get(a).find(n => n.to === b).edge);
const near = (a,b) => assert.ok(Math.abs(a-b) < .00001,`${a} ≈ ${b}`);

test("orbital lights and coarse tiles use the graph without surveying distant roads",() => {
  const map = world.earthMap();
  assert.ok(map.pixels.some((n,i) => i%4 === 3 && n === 0));
  assert.notEqual(map.pixels,EARTH.earthMap().pixels);
  for (const node of graph.cities) {
    assert.ok(world.settlements.includes(network.hub(node).town));
    assert.equal(world.coarseSurface(node.up,{}).onRoute,0);
  }
  assert.equal(samples,graph.cities.length);
});

test("one Earth grades the city, feeder, hub, bridge islands and submarine footings",() => {
  const hub = network.hub(graph.byId.get("london")), {town} = hub;
  for (const up of [hub.node.up,town.pose(-10,-540).up,town.up]) {
    const ground = world.surface(up);
    near(ground.height,hub.height-.4);
    near(ground.height,world.height(up));
    assert.ok(ground.graded && !ground.grass && !ground.forest);
  }
  const road = edgeRoad("dezhnev","wales"), p = road.sample(road.length/4);
  const water = world.surface(p.up);
  assert.ok(water.depth > 0 && world.isLiquid(p.up));
  assert.equal(water.height,0);
  assert.equal(world.depth(p.up),EARTH.depth(p.up));
  near(road.footing(p.s),world.floor(p.up));
  near(water.aboveDeck,-p.height);
  const parking = road.junctions[0].parking(1);
  assert.ok(!world.isLiquid(parking.up));
  near(world.height(parking.up),parking.height-.4);
});

test("A7 stays at grade over the Paris–Rome tunnel and portals retain the offset mask",() => {
  const deck = motorway.sample(58618.40896,-11);
  const crossing = network.project(deck.up), road = crossing.road;
  assert.equal(road.id,"paris~rome");
  assert.equal(road.profile(crossing.s).structure,"tunnel");
  assert.ok(world.height(deck.up) > crossing.height+80);
  near(world.height(deck.up),deck.height-.4);
  near(world.surface(deck.up).roadOffset,-11);
  const portal = road.sample(road.section(crossing.s).start+10,7);
  const terrain = world.surface(portal.up);
  near(terrain.roadOffset,7);
  near(terrain.aboveDeck,world.height(portal.up)-portal.height);
  assert.ok(terrain.onRoute && terrain.aboveDeck > 0 && terrain.aboveDeck < 10);
});

test("the view bounds, trims and releases streamed hub, service and A7 geometry",() => {
  const view = createMotorwayView(motorway,{network}), camera = new PerspectiveCamera();
  const seek = ({up,height}) => {
    camera.position.fromArray(up).multiplyScalar(world.radius+height+3);
    const stats = view.update(camera);
    assert.ok(stats.cached <= 160 && stats.visible > 0);
    assert.equal(view.update(camera).built,0);
    for (const mesh of view.object.children) assert.ok(mesh.geometry.attributes.position.array.every(Number.isFinite));
  };
  const hub = network.hub(graph.byId.get("london"));
  seek(hub.sample(0));
  assert.ok(view.object.getObjectByName("hub/london/0"));
  const {edge} = graph.adjacency.get("london").find(link => link.sign === 1);
  assert.ok(view.object.getObjectByName(edge.id+"/motorway/"+network.trim+"/1"));
  const meshes = new Set(view.object.children);
  for (const mesh of meshes) mesh.geometry.addEventListener("dispose",() => meshes.delete(mesh));
  const sea = edgeRoad("dezhnev","wales");
  seek(sea.junctions[0].parking(1));
  assert.ok(view.object.children.some(mesh => mesh.name.startsWith(sea.id+"/junction/")));
  seek(motorway.sample(58618));
  assert.ok(view.object.children.some(mesh => mesh.name.startsWith("motorway/")));
  assert.ok(view.object.children.some(mesh => mesh.name.startsWith("paris~rome/motorway/")));
  view.dispose();
  assert.equal(meshes.size,0);
});

test("permanent sites preserve older player records, including a shared name",() => {
  let data = JSON.stringify([{...EARTH.sites.find(site => site.id === "sahara"),level:1,name:"London"}]);
  const storage = () => ({getItem:() => data,setItem:(_,v) => { data = v; }});
  const book = createSettlements(EARTH,storage,motorway);
  assert.equal(book.towns.filter(t => t.site.name === "London").length,2);
  const original = book.towns.find(t => t.site.name === "London" && !t.city);
  assert.equal(book.grow(original).town.site.level,2);
  assert.equal(JSON.parse(data)[0].level,2);
  const up = onGlobe(39,-98);
  assert.match(book.found("London",{up,forward:headingVector(up,0)}).error,/different settlement name/);
  assert.ok(book.found("Ranch",{up,forward:headingVector(up,0)}).town);
  assert.deepEqual(JSON.parse(data).map(site => site.name),["London","Ranch"]);
  assert.ok(book.world.surface(up).graded);
});

test("established routes retain their identities and giants and flooded worlds have no roads",() => {
  assert.equal(createNetworkWorld(destination("jupiter")),null);
  assert.ok(!createNetworkWorld({...TITAN,floor:() => -50}).network);
  for (const [base,id] of [[MARS,"marineris"],[MOON,"hadley"],[destination("exo-12-e"),"frontier"]]) {
    const w = createNetworkWorld(base);
    assert.equal(w.motorway.id,id);
    assert.ok(w.network && !w.shipyard && !w.earthMap);
    assert.ok(w.motorway.towns.every(t => w.settlements.includes(t)));
    assert.ok(!w.network.locate(w.motorway.sample(w.motorway.showcase).up));
    for (const site of base.sites) assert.equal(w.network.locate(onGlobe(site.lat,site.lon)),null);
  }
});

test("dry basins keep signed elevations and the full lane and verge projection below datum",() => {
  const w = createNetworkWorld(MARS), {network,graph} = w;
  const city = graph.cities.find(c => MARS.height(c.up) < -2000);
  near(network.hubHeight(city),MARS.height(city.up)+.4);
  const {edge,sign} = graph.adjacency.get(city.id)[0], road = network.edgeRoad(edge);
  near(road.profile(sign === 1 ? 750 : edge.length-750).height,network.hubHeight(city));
  const s = sign === 1 ? 10000 : edge.length-10000;
  for (const offset of [-1800,-8.125,8.125,1800]) {
    const p = road.sample(s,offset);
    assert.ok(p.height < -1000);
    near(road.project(p.up).offset,offset);
    near(network.project(p.up).offset,offset);
  }
  assert.equal(network.project(road.sample(s,1801).up),null);
  const tunnel = road.structures.find(span => span.kind === "tunnel");
  const deck = road.sample((tunnel.start+tunnel.end)/2);
  assert.ok(w.surface(deck.up).aboveDeck >= 12);
});

test("small moon feeders meet the town plane and airless hubs offer only city and spaceport",() => {
  const w = createNetworkWorld(ENCELADUS);
  const city = w.graph.cities[0], hub = w.network.hub(city), edge = hub.arms[0].edge;
  assert.deepEqual(hub.targets,["city","spaceport"]);
  assert.ok(!hub.town.airport && !hub.route(edge,"airport"));
  const j = w.motorway.junctions.find(j => j.town);
  assert.deepEqual(j.targets,hub.targets);
  for (const path of [hub.route(edge,"spaceport"),j.route(1,"spaceport")]) {
    for (let s = 0; s < path.length; s += 9) {
      const p = path.sample(s);
      assert.ok(p.height > w.height(p.up),s+" m");
      assert.ok(Math.abs(p.grade) < .067);
    }
  }
  const bare = motorwayWorld(ENCELADUS,null,w.settlements,w.network);
  assert.ok(bare.surface(city.up).graded);
  const view = createMotorwayView(null,{network:w.network}), camera = new PerspectiveCamera();
  camera.position.fromArray(city.up).multiplyScalar(w.radius+hub.height+4);
  assert.ok(view.update(camera).visible > 0);
  assert.ok(view.object.getObjectByName("hub/"+city.id+"/0"));
  view.dispose();
});

test("a seeded ocean moon keeps the crossing wet, the town sites dry and the drive connected",() => {
  const base = destination("exo-0-c2"), w = createNetworkWorld(base), {network,graph} = w;
  for (const town of w.settlements) {
    assert.ok(!base.isLiquid(town.up));
    for (const {x,z} of [town.runway,town.spaceport]) assert.ok(!base.isLiquid(town.pose(x,z).up));
  }
  const edge = graph.edges.find(e => e.waterFraction > .8 &&
    graph.byId.get(e.a).kind === "city" && graph.byId.get(e.b).kind === "city");
  const road = network.edgeRoad(edge);
  assert.equal(road.worldId,base.id);
  const spans = road.structures.map(s => road.sample((s.start+s.end)/2));
  const p = spans.find(p => p.structure === "viaduct" && base.isLiquid(p.up));
  assert.ok(p.height >= 30 && w.isLiquid(p.up));
  near(road.footing(p.s),w.floor(p.up));
  const game = createExpedition(() => ({getItem() {},setItem() {}}),w);
  assert.ok(game.startJourney({from:edge.a,to:edge.b,target:"spaceport",rate:5000,traffic:false}));
  for (let i = 0; i < 100 && !game.journey.arrived; i++) game.step(.2);
  assert.ok(game.journey.arrived);
  near(game.journey.metres,game.journey.length);
  const {town} = network.hub(graph.byId.get(edge.b)), {x,z} = town.spaceport;
  assert.ok(distance(game.rover.up,town.pose(x,z).up,w.radius) < town.spaceport.radius);
});

test("the builder keeps saved sites and new towns outside both reserves keep the same addresses",() => {
  const w = createNetworkWorld(ENCELADUS), {center,heading} = w.motorway;
  const saved = settlementPlan(ENCELADUS,{...center,heading,id:"mine",name:"Mine"});
  assert.ok(w.townConflict(saved.up) && w.townConflict(w.graph.cities[0].up));
  const towns = [saved], restored = createNetworkWorld(ENCELADUS,{towns});
  assert.equal(restored.settlements,towns);
  assert.equal(restored.settlements[0],saved);
  assert.ok(!restored.townConflict(saved.up));
  assert.notDeepEqual(restored.motorway.center,center);
  const other = settlementPlan(ENCELADUS,ENCELADUS.sites[0]);
  assert.ok(!restored.townConflict(other.up));
  const rebuilt = createNetworkWorld(ENCELADUS,{towns:[saved,other]});
  assert.deepEqual(rebuilt.motorway.center,restored.motorway.center);
  assert.deepEqual(rebuilt.graph.nodes,restored.graph.nodes);
});
