import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const THREE = await import("three");
const {EARTH,MOON} = await import("vidgen/planet-worlds");
const {distance,headingVector,onGlobe,advance} = await import("vidgen/planet-surface");
const {streetClearance} = await import("vidgen/planet-settlements");
const {createMotorway,motorwayFor} = await import("vidgen/planet-motorway");
const {motorwayWorld} = await import("vidgen/planet-motorway-view");
const {junctionMesh} = await import("vidgen/planet-motorway-access");
const {roadChunk} = await import("vidgen/planet-motorway-mesh");
const {createSettlements} = await import("../games/spacesimulator/mars-explorer-settlements.mjs");
const {terminal} = await import("../games/spacesimulator/mars-explorer-aircraft.mjs");
const {departurePad} = await import("../games/spacesimulator/mars-explorer-route.mjs");
hook.deregister();

const road = createMotorway(EARTH), world = motorwayWorld(EARTH,road);
const directions = [-1,1], {radius} = road;
const near = (a,b,eps = .00001) => assert.ok(Math.abs(a-b) < eps,`${a} ≈ ${b}`);
const vec = a => new THREE.Vector3(...a);

function joins(p,s,direction) {
  const deck = road.sample(s,direction*road.lanes.centers.at(-1));
  near(distance(p.up,deck.up,radius),0);
  near(p.height,deck.height);
  near(p.grade,direction*deck.grade);
  near(vec(p.forward).dot(vec(deck.forward)),direction);
}

test("both carriageways have continuous departures and merges at every exit and service",() => {
  assert.deepEqual(road.junctions.map(j => j.stop),road.stops.filter(p => p.kind !== "terminal"));
  for (const j of road.junctions) for (const dir of directions) {
    const path = j.route(dir);
    assert.ok(path.arrival > 0 && path.arrival < path.length);
    joins(path.sample(0),path.exitS,dir);
    joins(path.sample(path.length),path.joinS,dir);
    if (j.town) {
      const other = j.route(dir,"city",-dir);
      joins(other.sample(other.length),other.joinS,-dir);
      assert.deepEqual(other.sample(other.arrival),path.sample(path.arrival));
    } else {
      assert.equal(j.route(dir,"service",-dir),undefined);
      near(distance(path.sample(path.arrival).up,j.parking(dir,0,5.5).up,radius),0);
      for (const x of [-50,0,50]) {
        const site = j.parking(dir,x,28);
        near(site.height-world.height(site.up),.4);
        assert.ok(world.surface(site.up).graded);
      }
    }
    for (let m = 0; m < path.length; m += 15) {
      const p = path.sample(m), q = path.sample(m+2), surface = world.surface(p.up);
      assert.ok(surface.graded && !surface.depth && !surface.forest && !surface.grass);
      near(surface.height,world.height(p.up));
      assert.ok(p.height > surface.height && p.height-surface.height < 9);
      assert.ok(Math.abs(p.grade) < .067 && Math.abs(p.curve) < .18);
      near(vec(p.up).dot(vec(p.forward)),0);
      assert.ok(p.speed > 0 && p.speed*3.6 <= p.limit+.001);
      assert.ok(p.speed**2 <= q.speed**2+8.001);
      near(distance(p.up,q.up,radius+p.height),Math.min(2,path.length-m),.025);
    }
  }
});

test("both transport routes use live streets and arrive in boarding range",() => {
  for (const j of road.junctions.filter(j => j.town)) {
    assert.ok(world.sites.includes(j.town.site));
    for (const target of ["airport","spaceport"]) {
      const path = j.route(-j.stop.side,target);
      const rover = {world,rate:1,...path.sample(path.arrival)};
      assert.deepEqual(terminal(rover),{town:j.town,dock:target});
      if (target === "spaceport") assert.equal(departurePad({rover}).town,j.town);
      let previous = path.sample(0);
      for (let d = 12; d < path.length; d += 12) {
        const p = path.sample(d);
        assert.equal(streetClearance(world,previous.up,p.up),1);
        assert.ok(p.height >= world.height(p.up) && Math.abs(p.grade) < .067);
        previous = p;
      }
    }
  }
});

test("the visible pavement carries the route through the split, bridge and service bay",() => {
  const material = new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
  for (const station of [245000,250000]) {
    const j = road.junctions.find(j => j.stop.s === station);
    const meshes = [junctionMesh(road,j,0,material)];
    for (const k of directions) {
      const s = station+k*690;
      meshes.push(roadChunk(road,s-120,s+120,0,material,j.gaps));
    }
    for (const mesh of meshes) mesh.updateMatrixWorld();
    for (const dir of directions) {
      const path = j.route(dir);
      for (let m = 1; m < path.length; m += 57) {
        const p = path.sample(m);
        if (j.town && j.town.local(p.up).z > -175) continue;
        const top = vec(p.up).multiplyScalar(radius+p.height+1.2);
        const ray = new THREE.Raycaster(top,vec(p.up).negate(),0,1.3);
        const hit = ray.intersectObjects(meshes)[0];
        assert.ok(hit,`${station} ramp at ${m} m`);
        near(hit.distance,1.2,.067);
      }
    }
    for (const mesh of meshes) mesh.geometry.dispose();
  }
  material.dispose();
});

test("terminal aprons stay level and permanent towns never enter the player's save",() => {
  for (const dir of directions) {
    const p = road.sample(dir === 1 ? road.length : 0);
    const apron = advance(p.up,p.forward,dir*28,radius+p.height);
    near(world.height(apron.up),p.height-.4);
    assert.ok(world.surface(apron.up).graded);
  }
  let data;
  const storage = () => ({getItem:() => data,setItem:(_,value) => { data = value; }});
  const book = createSettlements(EARTH,storage,road);
  assert.equal(book.towns[0].site.id,"prairie");
  const {lat,lon} = EARTH.sites.find(s => s.id === "sahara");
  const up = onGlobe(lat,lon);
  const {town} = book.found("Dunes",{up,forward:headingVector(up,0)});
  assert.deepEqual(JSON.parse(data),[town.site]);
  const restored = createSettlements(EARTH,storage,road);
  assert.equal(restored.towns.length,restored.world.graph.cities.length+road.towns.length+2);
  assert.ok(restored.world.sites.some(site => site.id === town.site.id));
  assert.ok(road.towns.every(t => restored.world.settlements.includes(t)));
});

test("the compact landing menu shows a motorway town selected from the directory",async t => {
  const options = [], picker = {add(option) { options.push(option); }};
  const element = {append() {},setAttribute() {},focus() {},querySelector() { return {}; }};
  globalThis.document = {getElementById:id => id === "site" ? picker : element,createElement:() => ({...element})};
  globalThis.Option = class {
    constructor(text,value) { Object.assign(this,{text,value}); }
  };
  const hook = planetImports();
  t.after(() => { hook.deregister(); delete globalThis.document; delete globalThis.Option; });
  const {targetPanel} = await import("../games/spacesimulator/mars-explorer-targeting.mjs");
  const choose = targetPanel(EARTH,{},{change() {}});
  const site = road.towns[0].site;
  choose(site);
  const selected = options.find(o => o.value === picker.value);
  assert.equal(selected?.text,site.name);
  assert.equal(selected.hidden,false);
  choose(EARTH.sites[0]);
  assert.equal(picker.value,EARTH.sites[0].id);
  assert.equal(selected.hidden,true);
});

test("the lunar café entrances separate both parking bays from the counters",() => {
  const road = motorwayFor(MOON), stop = road.junctions.find(j => j.stop.cafe);
  const material = new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
  const mesh = junctionMesh(road,stop,0,material);
  mesh.updateMatrixWorld();
  for (const dir of directions) {
    const p = stop.parking(dir);
    const eye = vec(p.up).multiplyScalar(road.radius+p.height+1.75);
    const hit = new THREE.Raycaster(eye,vec(p.right)).intersectObject(mesh)[0];
    assert.ok(hit.distance > 12 && hit.distance < 13);
  }
  mesh.geometry.dispose();
  material.dispose();
});

test("paired service buildings leave the bay clear and release their shared atlas",t => {
  const labels = [];
  const ctx = {beginPath() {},roundRect() {},fill() {},translate() {},fillText(name) { labels.push(name); }};
  globalThis.document = {createElement:() => ({getContext:() => ctx})};
  t.after(() => { delete globalThis.document; });
  const material = {uniforms:{uSigns:{value:null}}};
  const services = road.junctions.filter(j => !j.town);
  assert.equal(services.length,7);
  for (const j of services) for (const dir of directions) {
    const path = j.route(dir);
    for (let delta = -30; delta <= 30; delta++) {
      const hit = road.project(path.sample(path.arrival+delta).up);
      assert.ok(j.parkingClearance(hit.s,hit.offset) > 0);
    }
  }
  const j = services[3], mesh = junctionMesh(road,j,0,material);
  const {position} = mesh.geometry.attributes;
  assert.ok(position.count < 90000);
  mesh.onBeforeRender();
  const atlas = material.uniforms.uSigns.value;
  let disposed = 0;
  atlas.addEventListener("dispose",() => disposed++);
  mesh.onBeforeRender();
  assert.equal(labels.filter(s => s === "Café "+j.stop.name).length,2);
  mesh.geometry.dispose();
  assert.equal(material.uniforms.uSigns.value,null);
  assert.equal(disposed,1);
});
