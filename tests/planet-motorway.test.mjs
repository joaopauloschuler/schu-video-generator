import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {EARTH,MARS,MOON,worldById} = await import("vidgen/planet-worlds");
const {advance,distance,latLon,onGlobe} = await import("vidgen/planet-surface");
const {createMotorway,motorwayFor} = await import("vidgen/planet-motorway");
const {motorwaySigns} = await import("vidgen/planet-motorway-signs");
hook.deregister();

const road = motorwayFor(EARTH);
const dot = (u,v) => u[0]*v[0]+u[1]*v[1]+u[2]*v[2];
const near = (a,b,tolerance = .00001) => assert.ok(Math.abs(a-b) < tolerance,`${a} ≈ ${b}`);

test("regional drives follow their terrain without moving landing sites",() => {
  for (const [base,number] of [[MARS,"M4"],[MOON,"L1"],[worldById("exo-12-e"),"X8"]]) {
    const road = motorwayFor(base);
    assert.equal(road.number,number);
    assert.equal(road.seed,base.seed);
    for (const site of base.sites) assert.equal(road.project(onGlobe(site.lat,site.lon)),null);
    const signs = motorwaySigns(road);
    assert.ok(signs.every(s => s.route === number));
    for (const {start,end,name,kind} of road.features) {
      const p = road.sample((start+end)/2);
      assert.ok(start > road.showcase && p.structure === kind);
      assert.equal(signs.filter(s => s.name === name).length,2);
      if (base === MOON || base === MARS)
        assert.equal(p.height > base.height(p.up),kind === "viaduct");
    }
    for (let s = 0; s <= road.length; s += 50) {
      const p = road.sample(s);
      near(road.project(p.up).s,s);
      assert.ok(Math.abs(p.grade) <= .04 && Math.abs(p.curve) < 1/900);
    }
  }
});

test("only dry basalt and dune exoplanets get a seeded road",() => {
  for (const id of ["mercury","io","titan","exo-12-b","exo-12-c","exo-12-d"])
    assert.equal(motorwayFor(worldById(id)),null);
  const drive = id => motorwayFor(worldById(id)).sample(1234);
  assert.deepEqual(drive("exo-12-e"),drive("exo-12-e"));
  assert.notDeepEqual(drive("exo-12-e"),drive("exo-0-c"));
});

test("survey the 500 km Alpine centreline in 3D, including altitude, grades and bends",() => {
  const {radius,length} = road;
  let last = road.sample(0), total = 0, low = Infinity, high = -Infinity;
  let left = 0, right = 0;
  for (let s = 10; s <= length; s += 10) {
    const p = road.sample(s);
    const arc = distance(last.up,p.up,radius+(last.height+p.height)/2);
    const span = Math.hypot(arc,p.height-last.height);
    assert.ok(Math.abs(span-10) < .0001);
    total += span;
    assert.ok(Math.abs(p.grade) <= .04 && Math.abs(p.grade-last.grade) <= .001);
    assert.ok(Math.abs(p.curve) < 1/900 && Math.abs(p.curve-last.curve) < .00002);
    assert.ok(Math.abs(dot(p.forward,last.right)/10-p.curve) < .00001);
    assert.ok(Math.abs(dot(p.up,p.forward)) < 1e-10);
    assert.ok(Math.abs(dot(p.up,p.up)-1) < 1e-10);
    if (p.curve < -1/5000) left++;
    if (p.curve > 1/5000) right++;
    low = Math.min(low,p.height);
    high = Math.max(high,p.height);
    last = p;
  }
  near(total,500000,.2);
  assert.ok(left > 1000 && right > 1000 && high-low > 1000);
  const alps = EARTH.sites.find(s => s.id === "alps");
  assert.ok(distance(road.sample(length/2).up,onGlobe(alps.lat,alps.lon),radius) < 15000);
  assert.ok(distance(road.sample(0).up,last.up,radius) > 470000);
});

test("project both carriageways, verges and the wider corridor with or without a recent hint",() => {
  const out = {};
  for (const s of [0,.1,road.length,...Array.from({length:500},(_,i) => i*999.75)]) {
    for (const offset of [-1750,-180,-8.125,0,4.375,14,310,1750]) {
      const p = road.sample(s,offset);
      const hit = road.project(p.up,offset < 0 ? s-20 : undefined,out);
      assert.equal(hit,out);
      near(hit.s,s);
      near(hit.offset,offset);
      near(hit.distance,Math.abs(offset),.0001);
    }
  }
  const p = road.sample(0);
  const before = advance(p.up,p.forward,-95,road.radius+p.height);
  const hit = road.project(before.up,road.length);
  near(hit.s,0);
  near(hit.distance,95);
  assert.equal(road.project(road.sample(45000,2000).up),null);
  assert.equal(road.project(p.up.map(x => -x)),null);
});

test("the projection radius is 1800 deck metres above and below datum",() => {
  const basin = createMotorway({...MARS,height:() => -5000},
    {center:{lat:0,lon:0},heading:90,length:20000});
  for (const route of [road,basin]) {
    const s = route.length/2;
    near(route.project(route.sample(s,1799.9).up).distance,1799.9);
    near(route.project(route.sample(s,-1800).up).distance,1800);
    assert.equal(route.project(route.sample(s,1800.1).up),null);
  }
});

test("normal ground supports both shoulders, while viaducts and tunnels have separate decks",() => {
  const lengths = {};
  let previous = 0;
  for (const {start,end,kind} of road.structures) {
    assert.equal(start,previous);
    assert.ok(end > start);
    previous = end;
    lengths[kind] = (lengths[kind] ?? 0)+end-start;
    for (const s of [start+40,(start+end)/2,end-40]) {
      const p = road.profile(s);
      assert.equal(p.structure,kind);
      for (const offset of [-road.lanes.edge,0,road.lanes.edge]) {
        const bed = road.terrain(s,offset,EARTH.height(road.sample(s,offset).up));
        if (kind === "viaduct") assert.ok(p.height-bed > 8 && p.height-bed < 70);
        else if (kind === "tunnel") assert.ok(bed-p.height > 12 && bed-p.height < 110);
        else near(bed,p.height-.4);
      }
      assert.equal(road.terrain(s,1750,83),83);
    }
  }
  assert.equal(previous,road.length);
  for (const kind of ["viaduct","tunnel","cut","pass","embankment"]) assert.ok(lengths[kind] > 5000);
  assert.ok(lengths.tunnel+lengths.viaduct < road.length*.2);
});

test("lane cross-section and access reservations allow two directions of travel",() => {
  const {lanes,stops,limits,showcase} = road;
  assert.equal(lanes.centers.length,2);
  assert.equal(lanes.centers[0]-lanes.laneWidth/2,lanes.median/2+lanes.inner);
  assert.equal(lanes.centers[1]-lanes.centers[0],lanes.laneWidth);
  assert.equal(lanes.centers[1]+lanes.laneWidth/2+lanes.shoulder,lanes.edge);
  assert.ok(lanes.barrier > lanes.edge && lanes.shoulder >= 2.5);
  assert.equal(stops[0].s,0);
  assert.equal(stops.at(-1).s,road.length);
  for (const stop of stops) {
    assert.ok(stop.name && Math.abs(stop.side) === 1);
    for (let d = -1200; d < 1200; d += 100) assert.equal(road.profile(stop.s+d).structure,"pass");
  }
  const nearby = stops.filter(stop => Math.abs(stop.s-showcase) < 8000);
  assert.equal(nearby.filter(stop => stop.kind === "exit").length,2);
  assert.ok(nearby.some(stop => stop.cafe && stop.charge && stop.s > showcase));
  assert.deepEqual(road.structures.filter(p => p.start >= showcase && p.start < showcase+2000)
    .map(p => p.kind),["viaduct","pass","tunnel"]);
  assert.deepEqual(new Set(limits.map(p => p.limit)),new Set([110,120,130]));
  for (const {start,limit} of limits) assert.equal(road.profile(start).limit,limit);
});

test("custom seeded route on Mars crosses the date line and follows the selected terrain",() => {
  const spec = {center:{lat:3,lon:180},heading:90,length:20030,seed:27};
  const a = createMotorway(MARS,spec), b = createMotorway(MARS,spec);
  const c = createMotorway(MARS,{...spec,seed:28});
  assert.deepEqual(a.sample(3500),b.sample(3500));
  assert.notDeepEqual(a.sample(3500).up,c.sample(3500).up);
  assert.ok(latLon(a.sample(0).up)[1] > 179 && latLon(a.sample(a.length).up)[1] < -179);
  const center = a.sample(a.length/2);
  near(distance(center.up,onGlobe(3,180),MARS.radius),0);
  near(a.project(a.sample(903.3,-4).up).s,903.3);
  const flat = createMotorway({...MARS,height:() => 135},spec);
  near(flat.sample(1000).height,135);
  assert.notEqual(center.height,135);
});
