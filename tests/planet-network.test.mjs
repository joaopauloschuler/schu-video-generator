import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {EARTH} = await import("vidgen/planet-worlds");
const {advance,distance} = await import("vidgen/planet-surface");
const {dot,cross} = await import("vidgen/space-camera");
const {earthCivilization} = await import("vidgen/planet-civilization");
const {buildHighways} = await import("vidgen/planet-network");
const {motorwaySigns} = await import("vidgen/planet-motorway-signs");
hook.deregister();

const graph = earthCivilization(), roads = buildHighways(EARTH,graph);
const link = (a,b) => graph.adjacency.get(a).find(n => n.to === b).edge;
const near = (a,b,epsilon = 1e-5) => assert.ok(Math.abs(a-b) < epsilon,`${a} ≈ ${b}`);

test("the spatial index covers every arc and end without surveying the terrain",() => {
  const fail = () => assert.fail("unexpected terrain query");
  const index = buildHighways({...EARTH,surface:fail,height:fail},graph);
  for (const edge of graph.edges) {
    const a = graph.byId.get(edge.a).up;
    for (const t of [0,.5,1]) {
      const p = advance(a,cross(edge.normal,a),edge.length*t,EARTH.radius);
      const eye = advance(p.up,edge.normal,9900,EARTH.radius).up;
      assert.ok(index.nearby(eye,10000).includes(edge));
      near(index.station(edge,eye),edge.length*t);
      assert.ok(index.locate(p.up).distance <= 50);
      if (t === .5) assert.equal(index.locate(p.up).edge,edge);
    }
  }
});

test("incident decks share the hub height and a level kilometre for turns",() => {
  for (const id of ["london","dezhnev"]) {
    const node = graph.byId.get(id), height = roads.hubHeight(node);
    assert.ok(height >= 30);
    for (const {edge,sign} of graph.adjacency.get(id)) {
      const road = roads.edgeRoad(edge), s = sign > 0 ? 0 : road.length;
      assert.equal(road.length,edge.length);
      assert.deepEqual(road.sample(s).up,node.up);
      for (const d of [0,500,1000]) {
        const p = road.sample(s+sign*d);
        assert.equal(p.height,height);
        assert.equal(p.grade,0);
        assert.equal(p.curve,0);
        assert.equal(p.structure,"pass");
        near(distance(p.up,node.up,EARTH.radius),d);
        near(dot(p.forward,cross(edge.normal,p.up)),1);
      }
    }
  }
});

test("lane and verge projections through the date line, rounded ends and cutoff",() => {
  const edge = link("kolyma","chukotka"), road = roads.edgeRoad(edge), out = {};
  let bends = 0;
  for (let s = 0; s < edge.length; s += 1701.2) {
    const p = road.sample(s);
    near(dot(p.up,p.forward),0,1e-12);
    near(dot(p.right,p.forward),0,1e-12);
    near(dot(p.right,road.sample(s+1).forward),p.curve,.000001);
    if (Math.abs(p.curve) > .00004) bends++;
    for (const offset of [-1800,-8.125,0,4.375,123,1800]) {
      const q = road.sample(s,offset).up;
      assert.equal(road.project(q,undefined,out),out);
      near(out.s,s);
      near(out.offset,offset);
      near(out.distance,Math.abs(offset));
      if (s > 4000 && s < edge.length-4000) {
        assert.equal(roads.project(q,out),out);
        assert.equal(out.edge,edge);
        near(out.s,s);
        near(out.offset,offset);
      }
    }
  }
  assert.ok(bends > 100);
  const p = road.sample(road.length);
  const past = advance(p.up,p.forward,95,EARTH.radius+p.height);
  near(road.project(past.up).distance,95);
  assert.equal(road.project(road.sample(22000,1800.01).up),null);
  assert.equal(road.project(p.up.map(v => -v)),null);
});

test("grades, portal cover and bridge clearance follow the terrain",() => {
  const road = roads.edgeRoad(link("kathmandu","kolkata"));
  let tunnel = false, valley = false, end = 0;
  for (const span of road.structures) {
    assert.equal(span.start,end);
    end = span.end;
    const s = (span.start+span.end)/2, p = road.sample(s);
    const raw = EARTH.height(p.up), ground = road.terrain(s,0,raw);
    assert.equal(p.structure,span.kind);
    if (span.kind === "tunnel") {
      assert.ok(ground-p.height >= 12);
      if (raw-p.height > 100) tunnel = true;
      near(road.terrain(span.start,0,raw),road.profile(span.start).height-.4);
    } else if (span.kind === "viaduct") {
      assert.ok(p.height-ground >= 12-1e-6);
      if (p.height-raw > 50) valley = true;
    } else near(ground,p.height-.4);
    assert.equal(road.terrain(s,1750,raw),raw);
  }
  assert.equal(end,road.length);
  assert.ok(tunnel && valley);
  for (let s = 0; s < road.length; s += 50) {
    const p = road.sample(s);
    assert.ok(Math.abs(p.grade) < .035 && Math.abs(p.curve) < 1/3500);
    assert.ok(p.limit >= 110 && p.height >= 30);
  }
});

test("the Bering crossing keeps water underneath and supports both service ramps",() => {
  const road = roads.edgeRoad(link("dezhnev","wales"));
  const p = road.sample(road.length/4);
  assert.equal(p.structure,"viaduct");
  assert.ok(EARTH.depth(p.up) > 0 && p.height >= 30);
  assert.equal(road.terrain(p.s,0,EARTH.height(p.up)),0);
  const j = road.junctions[0];
  assert.equal(j.stop.dry,false);
  assert.ok(j.stop.charge && j.stop.cafe);
  for (const dir of [-1,1]) {
    const parking = j.parking(dir);
    assert.equal(parking.structure,"pass");
    near(road.terrain(j.stop.s,parking.offset,0),parking.height-.4);
    const route = j.route(dir);
    assert.ok(route.arrival > 700 && route.length > 1500);
  }
  assert.ok(motorwaySigns(road).some(s => s.kind === "service"));
});

test("service spacing and road samples survive eviction from the survey cache",() => {
  const edge = link("london","amsterdam"), road = roads.edgeRoad(edge);
  assert.equal(roads.edgeRoad(edge),road);
  for (const e of graph.edges.slice().sort((a,b) => a.length-b.length).slice(0,10)) {
    const {stops} = roads.edgeRoad(e);
    for (let i = 1; i < stops.length; i++) assert.ok(stops[i].s-stops[i-1].s <= 150000);
  }
  const rebuilt = roads.edgeRoad(edge);
  assert.notEqual(rebuilt,road);
  assert.deepEqual(rebuilt.stops,road.stops);
  assert.deepEqual(rebuilt.structures,road.structures);
  assert.deepEqual(rebuilt.sample(7600),road.sample(7600));
  assert.ok(rebuilt.stops.some(stop => stop.dry));
});
