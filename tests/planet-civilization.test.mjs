import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {EARTH} = await import("vidgen/planet-worlds");
const {distance,onGlobe,offsetDirection,headingVector,advance} = await import("vidgen/planet-surface");
const {cross,dot,scale,unit} = await import("vidgen/space-camera");
const {earthCivilization,arcIntersection} = await import("vidgen/planet-civilization");
hook.deregister();

const {cities,nodes,edges,byId,adjacency,lap,route} = earthCivilization();
const point = id => byId.get(id).up;
const length = (a,b) => distance(a,b,EARTH.radius);
const hop = (a,b) => adjacency.get(a).find(link => link.to === b);

test("100 named cities retain their geographic anchors and have dry space for a settlement",() => {
  assert.equal(cities.length,100);
  assert.equal(byId.size,nodes.length);
  assert.equal(new Set(cities.map(c => c.region)).size,6);
  assert.equal(new Set(cities.map(c => c.seed)).size,100);
  for (const id of ["london","sao-paulo","rio-de-janeiro","tokyo","cairo"]) {
    assert.equal(byId.get(id).kind,"city");
  }
  for (const city of cities) {
    assert.match(city.id,/^[a-z]+(-[a-z]+)*$/);
    assert.ok(city.name && city.architecture && city.climate && city.district);
    assert.ok(city.population > 0 && city.importance >= 1 && city.importance <= 5);
    assert.ok(length(city.up,onGlobe(city.sourceLat,city.sourceLon)) <= 30000.001,city.name);
    const forward = headingVector(city.up,city.heading);
    for (const {edge,sign} of adjacency.get(city.id)) {
      assert.ok(sign*dot(forward,cross(edge.normal,city.up)) <= Math.SQRT1_2+1e-9,city.name);
    }
    for (let x = -5000; x <= 5000; x += 1000) {
      for (let y = -5000; y <= 5000; y += 1000) {
        if (Math.hypot(x,y) > 5000) continue;
        assert.ok(!EARTH.isLiquid(offsetDirection(city.up,x,y,EARTH.radius)),city.name);
      }
    }
    for (let s = 0; s <= 4000; s += 125) {
      assert.ok(!EARTH.isLiquid(advance(city.up,forward,s,EARTH.radius).up),city.name);
    }
  }
});

test("rebuilding preserves addresses, and a new terrain seed changes city seeds",() => {
  const rebuilt = earthCivilization(EARTH.withSeed(EARTH.seed+1));
  assert.deepEqual(rebuilt.edges,edges);
  assert.deepEqual(rebuilt.nodes.map(n => n.id),nodes.map(n => n.id));
  assert.ok(cities.every(c => c.seed !== rebuilt.byId.get(c.id).seed));
  assert.deepEqual(rebuilt.lap(),lap());
});

test("all links are reversible, unique, and have space for a hub and an alternative route",() => {
  assert.equal(new Set(edges.map(e => e.id)).size,edges.length);
  assert.ok(edges.some(e => e.waterFraction > .5));
  assert.ok(edges.some(e => e.relief > .3));
  for (const edge of edges) {
    const {a,b} = edge;
    assert.deepEqual(hop(a,b),{edge,to:b,sign:1});
    assert.deepEqual(hop(b,a),{edge,to:a,sign:-1});
    assert.equal(length(point(a),point(b)),edge.length);
    assert.ok(edge.length > 20000 && edge.length < Math.PI*EARTH.radius);
    assert.ok(edge.construction >= edge.cost && edge.cost >= edge.length);
    const visited = new Set([a]);
    for (const id of visited) {
      for (const link of adjacency.get(id)) if (link.edge !== edge) visited.add(link.to);
    }
    assert.equal(visited.size,nodes.length,edge.id);
  }
  for (const {id,kind} of nodes) {
    const exits = adjacency.get(id);
    assert.ok(exits.length >= 2 && exits.length <= 4,id);
    if (kind === "junction") assert.ok(exits.length === 3 || exits.length === 4,id);
    for (const a of exits) for (const b of exits) if (a !== b) {
      assert.ok(a.sign*b.sign*dot(a.edge.normal,b.edge.normal) <= Math.cos(Math.PI/6),id);
    }
  }
});

test("city spurs meet both halves of a motorway at a three-arm junction",() => {
  const tees = nodes.filter(n => n.kind === "junction" && adjacency.get(n.id).length === 3);
  const sizes = new Set();
  for (const {id} of tees) {
    const links = adjacency.get(id);
    const spur = links.find(link => links.every(other => other === link ||
      Math.abs(dot(link.edge.normal,other.edge.normal)) < 1e-10));
    assert.ok(spur,id);
    const city = byId.get(spur.to);
    assert.equal(city.kind,"city");
    sizes.add(city.importance);
    const [a,b] = links.filter(link => link !== spur);
    assert.equal(a.edge.corridor,b.edge.corridor);
    assert.equal(a.sign,-b.sign);
    assert.equal(hop(a.to,b.to),undefined);
    assert.ok(Math.abs(a.edge.length+b.edge.length-length(point(a.to),point(b.to))) < .001);
    assert.deepEqual(route(a.to,b.to),[a.to,id,b.to]);
    assert.deepEqual(route(b.to,a.to),[b.to,id,a.to]);
  }
  assert.ok(sizes.size > 1);
});

test("Houston reaches Mexico City in either direction without detouring through Dallas",() => {
  const path = route("houston","mexico-city");
  assert.equal(path.length,3);
  const [,id] = path;
  assert.equal(byId.get(id).kind,"junction");
  assert.deepEqual(route("mexico-city","houston"),path.slice().reverse());
  assert.ok(hop("houston",id).edge.cost < hop("houston","dallas").edge.cost+hop("dallas",id).edge.cost);
});

test("crossing minor arcs intersect across the date line and exclude shared endpoints",() => {
  const a = onGlobe(0,178), b = onGlobe(0,-176);
  const c = onGlobe(14,180), d = onGlobe(-11,180);
  assert.ok(length(arcIntersection(a,b,c,d),onGlobe(0,180)) < .001);
  assert.equal(arcIntersection(a,b,onGlobe(14,0),onGlobe(-11,0)),null);
  assert.equal(arcIntersection(a,b,b,c),null);
  assert.equal(arcIntersection(a,b,b,a),null);
});

test("no two motorways cross without an explicit junction",() => {
  assert.ok(nodes.some(n => n.kind === "junction"));
  const contains = (edge,p) => length(point(edge.a),p)+length(p,point(edge.b)) < edge.length+.001;
  edges.forEach((edge,i) => {
    for (const other of edges.slice(i+1)) {
      if ([edge.a,edge.b].some(id => id === other.a || id === other.b)) continue;
      const intersection = unit(cross(edge.normal,other.normal));
      for (const p of [intersection,scale(intersection,-1)]) {
        assert.ok(!contains(edge,p) || !contains(other,p),edge.id+" crosses "+other.id);
      }
    }
  });
});

test("weighted routes attain the minimum cost from London to every node",() => {
  const costs = new Map([["london",0]]);
  for (let n = 0; n < nodes.length; n++) {
    for (const [id,links] of adjacency) for (const {to,edge} of links) {
      const cost = costs.get(id)+edge.cost;
      if (cost < (costs.get(to) ?? Infinity)) costs.set(to,cost);
    }
  }
  for (const {id} of nodes) {
    const path = route("london",id);
    assert.equal(path[0],"london");
    assert.equal(path.at(-1),id);
    let cost = 0;
    for (let i = 1; i < path.length; i++) cost += hop(path[i-1],path[i]).edge.cost;
    assert.ok(Math.abs(cost-costs.get(id)) < .001,id);
  }
  assert.deepEqual(route("london","unknown"),[]);
});

test("both world laps wind once, with real connections at each sea crossing",() => {
  assert.deepEqual(lap(-1),lap().reverse());
  for (const sign of [-1,1]) {
    const path = lap(sign);
    assert.equal(path[0],"london");
    assert.equal(path.at(-1),"london");
    assert.equal(new Set(path).size,path.length-1);
    for (const id of ["novosibirsk","chukotka","dezhnev","wales","anchorage",
      "newfoundland","greenland","iceland","faroe"]) assert.ok(path.includes(id));
    let longitude = 0;
    for (let i = 1; i < path.length; i++) {
      const a = path[i-1], b = path[i];
      assert.equal(hop(a,b).sign,sign);
      longitude += (byId.get(b).lon-byId.get(a).lon+540)%360-180;
    }
    assert.ok(Math.abs(longitude-sign*360) < 1e-8);
  }
  assert.equal(hop("gibraltar","tangier").edge.corridor,"Strait of Gibraltar");
  assert.equal(hop("panama-city","darien").edge.corridor,"Pan-American");
  assert.equal(hop("timor","darwin").edge.corridor,"Sunda");
});
