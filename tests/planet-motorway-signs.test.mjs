import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {Vector3,PerspectiveCamera} = await import("three");
const {EARTH,MARS} = await import("vidgen/planet-worlds");
const {createMotorway} = await import("vidgen/planet-motorway");
const {createMotorwayView} = await import("vidgen/planet-motorway-view");
const {motorwaySigns} = await import("vidgen/planet-motorway-signs");
const {SIGN} = await import("vidgen/planet-motorway-material");
const {roadChunk} = await import("vidgen/planet-motorway-mesh");
hook.deregister();

const road = createMotorway(EARTH), signs = motorwaySigns(road);

test("all exits and services give advance notice and point at the split from both sides",() => {
  for (const j of road.junctions) for (const direction of [-1,1]) {
    const {name,kind,number,cafe,charge} = j.stop;
    const boards = signs.filter(p => p.name === name && p.direction === direction && p.kind === kind);
    assert.ok(boards.some(p => p.distance === 0));
    assert.ok(boards.some(p => p.distance >= 400 && p.distance <= 500));
    for (const board of boards) {
      assert.equal(board.s+direction*board.distance,j.exitS(direction));
      assert.equal(board.destination,direction === 1 ? "Osttal" : "Mont Brume");
      assert.equal(board.number,number);
      assert.equal(board.cafe,cafe);
      assert.equal(board.charge,charge);
      assert.equal(board.route,"A7");
      assert.ok(!["viaduct","tunnel"].includes(road.profile(board.s).structure));
    }
  }
  assert.ok(signs.every((p,i) => !i || p.s >= signs[i-1].s));
});

test("speed discs follow each zone in travel order and stay outside bores",() => {
  for (const direction of [-1,1]) {
    const discs = signs.filter(p => p.kind === "limit" && p.direction === direction);
    assert.deepEqual(discs.map(p => p.limit),road.limits.map(p => p.limit));
    discs.forEach(({s,portal},i) => {
      const {start,end} = road.limits[i], entry = direction === 1 ? start : end;
      assert.ok(Math.abs(s-entry) <= (entry === 0 || entry === road.length ? 100 : 5));
      assert.equal(portal,road.profile(entry+direction).structure === "tunnel");
    });
  }
  for (const sign of signs) {
    assert.notEqual(road.profile(sign.s).structure,"tunnel");
    assert.ok(road.junctions.every(j => !j.gaps.some(g =>
      sign.direction === g.side && sign.s >= g.start && sign.s < g.end)));
  }
});

test("boards face approaching traffic and leave the outer lane clear above chase height",() => {
  const opening = signs.find(p => p.s > road.showcase && p.direction === 1);
  assert.equal(opening.name,"Valnera Viaduct");
  assert.ok(opening.s-road.showcase < 40);
  const portals = signs.filter(p => p.name === "Monte Ferro");
  assert.deepEqual(portals.map(p => [p.direction,p.length]),[[1,700],[-1,700]]);
  for (const sign of [opening,...portals,...signs.filter(p => p.name === "Valnera" && !p.distance)]) {
    const {s,direction} = sign;
    const mesh = roadChunk(road,s-2,s+2,0,null,[],[sign]);
    const {tint,position,road:coords} = mesh.geometry.attributes;
    const vertex = i => new Vector3().fromBufferAttribute(position,i);
    let faces = 0;
    for (let i = 0; i < tint.count; i += 4) {
      if (tint.getW(i) !== SIGN) continue;
      const a = vertex(i), normal = vertex(i+1).sub(a).cross(vertex(i+3).sub(a)).normalize();
      assert.ok(normal.dot(new Vector3(...road.sample(s).forward))*direction < -.99);
      assert.ok(coords.getY(i) > (sign.kind === "tunnel" ? 9.8 : 5.8));
      assert.ok(direction*coords.getX(i) > 0);
      faces++;
    }
    assert.equal(faces,sign.kind === "tunnel" ? 1 : 2);
    mesh.geometry.dispose();
  }
});

test("distinct routes can omit stops or provide their own road numbers and services",() => {
  const spec = {center:{lat:0,lon:0},heading:90,number:"M2",length:6000};
  const world = {...MARS,height:() => 50};
  const plain = motorwaySigns(createMotorway(world,spec));
  assert.deepEqual(plain.map(p => p.kind),["limit","limit"]);
  const stops = [{s:3000,name:"Mesa",kind:"service",charge:true,cafe:false}];
  const boards = motorwaySigns(createMotorway(world,{...spec,stops}),[{side:1,start:1730,end:1750}]);
  const services = boards.filter(p => p.kind === "service");
  assert.equal(services.length,6);
  assert.ok(services.some(p => p.direction === 1 && p.distance === 400));
  assert.ok(services.every(p => p.route === "M2" && p.name === "Mesa" && p.charge && !p.cafe));
});

test("a visible section paints once and releases the texture on eviction",t => {
  const labels = [];
  const context = {beginPath() {},roundRect() {},fill() {},translate() {},fillText(text) { labels.push(text); }};
  globalThis.document = {createElement:() => ({getContext:() => context})};
  t.after(() => { delete globalThis.document; });
  const view = createMotorwayView(road), camera = new PerspectiveCamera();
  const seek = s => {
    const p = road.sample(s);
    camera.position.fromArray(p.up).multiplyScalar(road.radius+p.height+3);
    view.update(camera);
  };
  seek(246600);
  const mesh = view.object.getObjectByName("motorway/246480/0");
  assert.equal(view.material.uniforms.uSigns.value,null);
  mesh.onBeforeRender();
  mesh.onBeforeRender();
  assert.deepEqual(labels.sort(),[120,130]);
  const texture = view.material.uniforms.uSigns.value;
  let disposed = 0;
  texture.addEventListener("dispose",() => disposed++);
  seek(320000);
  assert.equal(view.material.uniforms.uSigns.value,null);
  view.dispose();
  assert.equal(disposed,1);
});
