import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const THREE = await import("three");
const {EARTH} = await import("vidgen/planet-worlds");
const {distance} = await import("vidgen/planet-surface");
const {earthCivilization} = await import("vidgen/planet-civilization");
const {buildHighways} = await import("vidgen/planet-network");
const {hubMesh} = await import("vidgen/planet-network-hub-mesh");
const {streetClearance,settledWorld} = await import("vidgen/planet-settlements");
const {terminal} = await import("../games/spacesimulator/mars-explorer-aircraft.mjs");
const {dot} = await import("vidgen/space-camera");
hook.deregister();

const graph = earthCivilization(), network = buildHighways(EARTH,graph);
const near = (a,b,eps = .00001) => assert.ok(Math.abs(a-b) < eps,`${a} ≈ ${b}`);
const hubAt = id => network.hub(graph.byId.get(id));
const targets = ["city","airport","spaceport"];

test("planning junctions needs no road survey and leaves all three arrival sites dry",() => {
  const index = buildHighways({...EARTH,surface:() => assert.fail("surveyed an edge")},graph);
  for (const node of graph.nodes) {
    const hub = index.hub(node);
    assert.equal(index.hub(node),hub);
    assert.equal(hub.height,index.hubHeight(node));
    assert.equal(hub.arms.length,graph.adjacency.get(node.id).length+Number(!!hub.town));
    if (node.kind !== "city") {
      assert.equal(hub.town,null);
      assert.equal(hub.route(hub.arms[0].edge,"city"),undefined);
      continue;
    }
    const {town} = hub;
    assert.equal(town.site.id,node.id);
    const metres = distance(node.up,town.up,EARTH.radius);
    assert.ok(metres > 1000 && metres < 1400);
    for (const {x,z} of [{x:0,z:0},town.airport,town.runway,town.spaceport])
      assert.ok(!EARTH.isLiquid(town.pose(x,z).up));
  }
});

function joins(p,{edge,sign},direction) {
  const road = network.edgeRoad(edge);
  const s = sign > 0 ? network.trim : edge.length-network.trim;
  const q = road.sample(s,sign*direction*road.lanes.centers.at(-1));
  near(distance(p.up,q.up,EARTH.radius),0);
  near(p.height,q.height);
  near(dot(p.forward,q.forward),direction*sign);
  near(dot(p.right,q.right),direction*sign);
  near(p.grade,0);
  near(p.curve,0);
  near(p.limit,q.limit);
  near(p.speed,p.limit/3.6);
}

test("any approach joins every departure, including the opposite lane on the same arm",() => {
  const junction = count => graph.nodes.find(n =>
    n.kind === "junction" && graph.adjacency.get(n.id).length === count);
  for (const node of [junction(3),junction(4),graph.byId.get("london"),graph.byId.get("dezhnev")]) {
    const hub = network.hub(node), links = graph.adjacency.get(node.id);
    for (const a of links) for (const b of links) {
      const path = hub.route(a.edge,b.edge);
      joins(path.sample(0),a,-1);
      joins(path.sample(path.length),b,1);
      let ring = false;
      for (let m = 0; m < path.length; m += 7) {
        const p = path.sample(m), q = path.sample(m+2);
        near(distance(p.up,q.up,EARTH.radius+hub.height),Math.min(path.length-m,2),.01);
        assert.ok(Math.abs(p.curve) < .055 && Math.abs(p.grade) < .001);
        assert.ok(p.speed > 0 && p.speed*3.6 <= p.limit+.001 && p.speed**2 <= q.speed**2+8.001);
        const d = distance(node.up,p.up,EARTH.radius+hub.height);
        assert.ok(d > hub.ring-.02);
        if (d < hub.ring+.02) ring = true;
        const out = {depth:81,grass:1,forest:1};
        near(hub.foundation(p.up,0,out),hub.height-.4);
        assert.ok(out.graded && !out.depth && !out.forest && !out.grass);
      }
      assert.ok(ring);
    }
  }
});

test("a parked rover starts its next drive in place, with boarding access and clear streets",() => {
  const hub = hubAt("kathmandu"), {town} = hub;
  const world = settledWorld({...EARTH,height:up => hub.foundation(up,EARTH.height(up))},[town]);
  const links = graph.adjacency.get(hub.node.id);
  for (const target of targets) {
    const entry = hub.route(links[0].edge,target), stop = entry.sample(entry.length);
    joins(entry.sample(0),links[0],-1);
    if (target !== "city") assert.deepEqual(terminal({...stop,world,rate:1}),{town,dock:target});
    for (const to of [...links.map(l => l.edge),...targets]) {
      const exit = hub.route(target,to), start = exit.sample(0);
      near(distance(start.up,stop.up,EARTH.radius),0);
      near(dot(start.forward,stop.forward),1);
      near(start.height,stop.height);
      if (typeof to !== "string") joins(exit.sample(exit.length),links.find(l => l.edge === to),1);
    }
    const path = hub.route(target,target);
    for (let m = 0; m < path.length; m += 9) {
      const p = path.sample(m), q = path.sample(m+9);
      assert.equal(streetClearance(world,p.up,q.up),1);
      const clearance = p.height-world.height(p.up);
      assert.ok(clearance > 0 && clearance < .41,`${target} at ${m} m clearance ${clearance}`);
      assert.ok(Math.abs(p.curve) < .18 && Math.abs(p.grade) < .065);
    }
  }
});

test("the rendered deck supports the turning lane and feeder without intervening barriers",() => {
  const hub = hubAt("london");
  const material = new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
  const mesh = hubMesh(hub,0,material);
  mesh.updateMatrixWorld();
  const path = hub.route(hub.arms[0].edge,"city");
  for (let m = 1; m < path.length-180; m += 23) {
    const p = path.sample(m), up = new THREE.Vector3(...p.up);
    const eye = up.clone().multiplyScalar(EARTH.radius+p.height+3);
    const ray = new THREE.Raycaster(eye,up.negate(),0,3.1);
    const hit = ray.intersectObject(mesh)[0];
    assert.ok(hit,`lane at ${m} m`);
    near(hit.distance,3,.04);
  }
  const far = hubMesh(hub,2,material);
  assert.ok(far.geometry.attributes.position.count < mesh.geometry.attributes.position.count/3);
  mesh.geometry.dispose();
  far.geometry.dispose();
  material.dispose();
});
