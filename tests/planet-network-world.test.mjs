import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {EARTH} = await import("vidgen/planet-worlds");
const {createEarth} = await import("vidgen/planet-network-world");
const {createMotorwayView} = await import("vidgen/planet-motorway-view");
const {PerspectiveCamera} = await import("three");
const {createSettlements} = await import("../games/spacesimulator/mars-explorer-settlements.mjs");
const {headingVector,onGlobe} = await import("vidgen/planet-surface");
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
