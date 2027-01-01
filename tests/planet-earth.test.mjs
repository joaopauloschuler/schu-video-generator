import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const THREE = await import("three");
const {EARTH, MARS, worldById} = await import("vidgen/planet-worlds");
const {advance, distance, headingVector, onGlobe} = await import("vidgen/planet-surface");
const {conditionsAt} = await import("vidgen/planet-environment");
const {surfacePoint} = await import("vidgen/planet-engine");
const {createClouds} = await import("../src/vidgen/data/web/modules/planet-clouds.js");
const {DECKS, shellSpan, deckHorizon} = await import("vidgen/space-clouds");
const {createVegetation} = await import("../src/vidgen/data/web/modules/planet-vegetation.js");
const {createTerrain} = await import("../src/vidgen/data/web/modules/planet-tiles.js");
const {createExpedition} = await import("../games/spacesimulator/mars-explorer-expedition.mjs");
hook.deregister();

const position = ({lat,lon}) => onGlobe(lat,lon);
const site = id => position(EARTH.sites.find(s => s.id === id));

test("Earth cirrus spans the high deck from below, inside and above, including the limb", t => {
  const {radius} = EARTH, {base,top} = DECKS.cirrus;
  const uniforms = {uRadius:{value:radius},uTime:{value:0}};
  const moon = worldById("exo-0-c2");
  const earth = createClouds(uniforms,EARTH), ocean = createClouds({uRadius:{value:moon.radius}},moon);
  t.after(() => { earth.dispose(); ocean.dispose(); });
  const {material} = earth.object;
  assert.deepEqual(material.uniforms.uCirrus.value.toArray(),[base,top]);
  assert.equal(material.uniforms.uTime,uniforms.uTime);
  assert.equal(earth.object.frustumCulled,false);
  assert.equal(ocean.object.geometry.parameters.radius,moon.radius+5300);
  assert.equal(ocean.object.material.uniforms.uCirrus,undefined);

  const span = (height,vertical) => shellSpan(radius,height,vertical,base,top);
  assert.deepEqual(span(5300,1),[4200,4800]);
  assert.deepEqual(span(9800,1),[0,300]);
  assert.deepEqual(span(9800,-1),[0,300]);
  assert.deepEqual(span(12000,-1),[1900,2500]);
  assert.equal(span(12000,1),null);
  const dip = deckHorizon(radius,12000,top).dip*Math.PI/180;
  assert.equal(span(12000,-Math.sin(dip-.0001)),null);
  assert.ok(span(12000,-Math.sin(dip+.0001)));
});

test("offline shores include the continents, oceans, the date line and polar ice", () => {
  assert.equal(worldById("earth"),EARTH);
  const out = {};
  for (const [lat,lon] of [[42,-93],[-9,-62],[22,10],[47,2],[28,80],[-24,134],[-83,75]]) {
    const up = onGlobe(lat,lon);
    assert.equal(EARTH.surface(up,out),out);
    assert.equal(out.depth,0);
    assert.ok(out.height > 0 && out.height < EARTH.relief);
    assert.equal(EARTH.height(up),out.height);
    assert.equal(EARTH.floor(up),out.height);
  }
  for (const [lat,lon] of [[0,-30],[30,-160],[-17,70],[0,180]]) {
    const up = onGlobe(lat,lon);
    EARTH.surface(up,out);
    assert.ok(EARTH.isLiquid(up) && out.b > out.g && out.depth > 1000);
    assert.equal(EARTH.floor(up),-out.depth);
    assert.equal(EARTH.height(up),0);
    assert.equal(out.grass+out.forest+out.rock+out.sand,0);
  }
  assert.ok(Math.abs(EARTH.depth(onGlobe(0,-180))-out.depth) < 1e-6);
  assert.equal(EARTH.surface(onGlobe(90,0)).ice,1);
  const dry = site("prairie");
  assert.equal(MARS.depth(dry),0);
  assert.equal(MARS.isLiquid(dry),false);
  assert.equal(MARS.floor(dry),MARS.height(dry));
});

test("the six landings share flight contacts, seeded biomes and the solar clock", () => {
  assert.equal(EARTH.sites.length,6);
  for (const s of EARTH.sites) {
    const up = position(s), g = EARTH.ground(up);
    assert.ok(g.slope < .05,s.name);
    assert.deepEqual(EARTH.withSeed(EARTH.seed).surface(up),EARTH.surface(up));
    for (const k of ["grass","forest","ice","sand","rock","r","g","b"]) assert.ok(g[k] >= 0 && g[k] <= 1);
    const game = createExpedition(() => null,EARTH);
    game.site = s;
    game.descend();
    game.step(32);
    assert.ok(distance(game.sample().up,up,EARTH.radius) < .001);
    game.deploy();
    assert.equal(game.mode,"rover");
    assert.ok(Math.abs(game.weather().hour-9) < .01);
  }
  assert.ok(EARTH.surface(site("sahara")).sand > .9);
  assert.ok(EARTH.surface(site("alps")).forest > .25);
  assert.ok(EARTH.surface(site("prairie")).grass > .8);
  assert.ok(EARTH.height(site("alps")) > EARTH.height(site("prairie"))+1000);
  assert.ok(conditionsAt(EARTH,site("antarctica")).temperatureC < -20);
  assert.notEqual(EARTH.withSeed(72).floor(site("coral")),EARTH.floor(site("coral")));
});

test("Amazon Bend leads across a navigable channel and back onto land", () => {
  const up = site("amazon"), forward = headingVector(up,0);
  const along = m => advance(up,forward,m,EARTH.radius).up;
  const water = EARTH.surface(along(600));
  assert.ok(water.river && water.depth > 5 && water.height === 0);
  assert.ok(!EARTH.isLiquid(up) && !EARTH.isLiquid(along(5500)));
  assert.equal(EARTH.ground(along(600)).slope,0);
});

test("fir sprays have seeded mipmapped openings and release their shared texture", () => {
  function sprays(seed) {
    const plants = createVegetation(EARTH.withSeed(seed));
    const {material,geometry} = plants.object.children[0], map = material.map;
    const {uv,position} = geometry.attributes;
    assert.equal(uv.count,position.count);
    let trunk = 0, highestRoot = 0;
    for (let i = 0; i < position.count; i += 3) {
      if (uv.getY(i+2)) highestRoot = Math.max(highestRoot,position.getY(i));
      else trunk = Math.max(trunk,position.getY(i),position.getY(i+1),position.getY(i+2));
    }
    assert.ok(highestRoot > 0 && highestRoot <= trunk);
    assert.equal(map.minFilter,THREE.LinearMipmapLinearFilter);
    const alpha = map.image.data.filter((_,i) => i%4 === 3);
    const open = alpha.filter(a => a < material.alphaTest*255).length;
    assert.ok(open > alpha.length*.12 && open < alpha.length*.6);
    let releases = 0;
    map.addEventListener("dispose",() => releases++);
    plants.dispose();
    assert.equal(releases,1);
    return alpha;
  }
  const fir = sprays(EARTH.seed);
  assert.deepEqual(sprays(EARTH.seed),fir);
  assert.notDeepEqual(sprays(EARTH.seed+1),fir);
});

test("camera-relative vegetation repeats on return and leaves the ocean clear", t => {
  const plants = createVegetation(EARTH);
  t.after(() => plants.dispose());
  function visit(id) {
    const up = site(id);
    plants.update(surfacePoint(up,4,EARTH),new THREE.Vector3(1,0,0));
    return plants.object.children.map(mesh => mesh.count);
  }
  const stand = visit("alps");
  assert.ok(stand[0] > 10 && stand[2] > 10 && stand[3] > 0);
  assert.ok(visit("coral").every(n => n === 0));
  assert.ok(visit("amazon")[1] > 0);
  assert.deepEqual(visit("alps"),stand);
});

for (const [id,index] of [["alps",0],["amazon",1]]) {
  test(`${id} trees and their shadows fade at fixed size across scatter cells`, t => {
    const plants = createVegetation(EARTH);
    t.after(() => plants.dispose());
    const up = site(id), sun = new THREE.Vector3(1,0,0), east = new THREE.Vector3(...headingVector(up,90));
    plants.update(surfacePoint(up,4,EARTH),sun);
    const trees = plants.object.children[index], shadow = plants.object.children[3];
    assert.ok(trees.count && trees.material.depthWrite && !trees.material.transparent);
    function instance(mesh,i) {
      const matrix = new THREE.Matrix4();
      mesh.getMatrixAt(i,matrix);
      const position = new THREE.Vector3().setFromMatrixPosition(matrix).add(plants.object.position);
      return {position,basis:matrix.elements.slice(0,12)};
    }
    const tree = instance(trees,0), patch = instance(shadow,0);
    const cells = new Set();
    function coverage(metres) {
      const eye = tree.position.clone().addScaledVector(east,metres);
      plants.update(eye,sun);
      cells.add(eye.setLength(EARTH.radius).toArray().map(v => Math.floor(v/142)).join());
      assert.equal(shadow.count,trees.count);
      for (let i = 0; i < trees.count; i++) {
        const current = instance(trees,i);
        if (current.position.distanceTo(tree.position) > .001) continue;
        assert.deepEqual(current.basis,tree.basis);
        const shade = instance(shadow,i);
        assert.ok(shade.position.distanceTo(patch.position) < .001);
        assert.deepEqual(shade.basis,patch.basis);
        const fade = trees.geometry.attributes.coverage.getX(i);
        assert.equal(shadow.geometry.attributes.coverage.getX(i),fade);
        return fade;
      }
      return 0;
    }
    const far = coverage(218), halfway = coverage(185);
    assert.ok(far > 0 && far < halfway && halfway < 1);
    assert.equal(coverage(80),1);
    assert.equal(coverage(24),1);
    const near = coverage(15);
    assert.ok(near > 0 && near < 1);
    assert.ok(cells.size > 1);
    assert.equal(coverage(11),0);
    assert.equal(coverage(228),0);
    assert.equal(coverage(185),halfway);
  });
}

test("the liquid mask follows the parent and child terrain samples through a tile split", t => {
  const material = new THREE.ShaderMaterial({uniforms:{uRange:{value:null}}});
  const terrain = createTerrain({...EARTH,material});
  t.after(() => { terrain.dispose(); material.dispose(); });
  const camera = new THREE.PerspectiveCamera(49,1.5,.04,5e7);
  camera.position.copy(surfacePoint(site("coral"),1e7,EARTH));
  camera.lookAt(0,0,0);
  terrain.update(camera,{budget:10});
  const near = terrain.object.children.find(tile => tile.name.split("/")[1] === "1");
  assert.ok(near);
  const {water} = near.geometry.attributes;
  assert.ok(water.array.some(x => x === 1));
  for (let y=0; y<17; y+=2) for (let x=0; x<17; x+=2) {
    const i = y*17+x;
    assert.equal(water.getX(i),water.getY(i));
  }
});
