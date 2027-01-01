import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const {surfaceMap} = await import("vidgen/surface-maps");
const {EARTH} = await import("vidgen/planet-worlds");
const {earthCivilization} = await import("vidgen/planet-civilization");
const {buildHighways} = await import("vidgen/planet-network");
const {settlementPlan,streetClearance,settledWorld} = await import("vidgen/planet-settlements");
const {latLon} = await import("vidgen/planet-surface");
const {cityView} = await import("../games/spacesimulator/mars-explorer-towns.mjs");
const {PAD,RUNWAY,RUNWAY_Z} = await import("vidgen/planet-shipyard");
const {Scene,PerspectiveCamera,Vector3,Raycaster} = await import("three");
hook.deregister();

const graph = earthCivilization(), network = buildHighways(EARTH,graph);
const townAt = id => network.hub(graph.byId.get(id)).town;

test("all cities have distinct streets, parks, business districts and a landmark",() => {
  const plans = new Set(), landmarks = new Set();
  for (const node of graph.cities) {
    const town = townAt(node.id);
    assert.equal(town.city,node);
    plans.add(JSON.stringify(town.roads));
    for (const use of ["park","office","housing",node.district])
      assert.ok(town.districts.some(d => d.use === use));
    const square = town.blocks.filter(b => b.landmark);
    assert.equal(square.length,1);
    landmarks.add(square[0].landmark);
    for (const b of town.blocks) {
      assert.ok(town.buildings.includes(b));
      assert.ok(town.zones.some(([l,r,s,t]) => b.x-b.width/2 >= l && b.x+b.width/2 <= r &&
        b.z-b.depth/2 >= s && b.z+b.depth/2 <= t));
      assert.ok(Math.abs(b.x+10)-b.width/2 > 9);
      if (b.z+b.depth/2 > 410) assert.ok(b.x+b.width/2 < -95);
    }
  }
  assert.equal(plans.size,100);
  assert.ok(landmarks.size >= 12);
  const tokyo = townAt("tokyo");
  assert.ok(tokyo.blocks.length > 2*townAt("anchorage").blocks.length);
  assert.deepEqual(buildHighways(EARTH,graph).hub(tokyo.city).town.blocks,tokyo.blocks);
});

test("buildings clear the full street widths and west-side homes collide on graded ground",() => {
  for (const node of graph.cities) {
    const town = townAt(node.id);
    const world = settledWorld(EARTH,[town]);
    for (const {points,width} of town.roads) {
      const path = points.map(([x,z]) => town.pose(x,z).up);
      for (let i = 1; i < path.length; i++)
        assert.equal(streetClearance(world,path[i-1],path[i],width/2),1,node.id+" "+points[i]);
    }
    const outer = town.blocks.reduce((a,b) => a.x < b.x ? a : b);
    const end = town.pose(outer.x,outer.z).up;
    assert.ok(world.surface(end).graded);
    assert.ok(streetClearance(world,town.pose(-380,outer.z).up,end) < 1);
  }
});

test("the city viewer batches and culls details, then releases instances and lit windows",t => {
  const context = {fillRect() {},fillText() {},translate() {},rotate() {},beginPath() {},arc() {},stroke() {},
    createLinearGradient:() => ({addColorStop() {}})};
  globalThis.document = {createElement:() => context.canvas = {getContext:() => context}};
  t.after(() => { delete globalThis.document; });
  const scene = new Scene(), camera = new PerspectiveCamera(), town = townAt("london");
  const settlements = [town], view = cityView(scene,{settlements});
  camera.position.copy(town.origin);
  view(camera);
  const city = scene.children[0], instances = city.children.filter(m => m.isInstancedMesh);
  const facade = city.children.find(m => m.material?.emissiveMap).material;
  const windows = facade.emissiveMap;
  assert.equal(facade.roughnessMap,surfaceMap("masonry"));
  const street = city.children.find(m => m.material?.roughnessMap === surfaceMap("asphalt"));
  assert.equal(street.geometry.attributes.uv.getX(1)*street.material.map.repeat.x,1);
  const field = city.getObjectByName("Runway 36"), stand = field.getObjectByName("Pad 01");
  assert.equal(city.getObjectsByProperty("name","Runway 36").length,1);
  city.updateMatrixWorld();
  // Check the actual batched surfaces at the town strip, lights, hangar and tower.
  for (const [x,z] of [[-10,900],[12,600],[84,572],[102,509],[-10,485]]) {
    const eye = city.localToWorld(new Vector3(x,100,-z));
    assert.equal(new Raycaster(eye,town.normal.clone().negate(),0,101).intersectObject(city).length,0);
  }
  const start = town.shipyard.toEarth([0,0,RUNWAY_Z]);
  assert.ok(field.getWorldPosition(new Vector3()).distanceTo(start) < 1e-6);
  const hit = (d,x) => {
    const eye = town.shipyard.toEarth([x,100,RUNWAY_Z-d]);
    return new Raycaster(eye,town.normal.clone().negate(),0,101).intersectObject(city)[0];
  };
  for (const [d,x] of [[2000,0],[3500,-23.9],[4800,23.9],[RUNWAY-1,0],[RUNWAY-1,4]]) {
    assert.ok(Math.abs(hit(d,x).distance-100)<.06);
  }
  assert.equal(hit(RUNWAY+1,0),undefined);
  camera.position.copy(town.shipyard.toEarth([0,500,RUNWAY_Z-RUNWAY-19000]));
  view(camera);
  assert.equal(scene.getObjectByName("Runway 36"),field);
  camera.position.copy(town.origin);
  view(camera);
  const deck = stand.children.find(m => m.geometry.type === "CircleGeometry");
  assert.equal(deck.geometry.parameters.radius,PAD.radius);
  assert.equal(deck.material.roughnessMap,surfaceMap("concrete"));
  const contact = town.shipyard.toEarth([PAD.x,PAD.height,PAD.z]);
  assert.ok(deck.getWorldPosition(new Vector3()).distanceTo(contact) < 1e-6);
  let released = 0, meshes = 0;
  for (const resource of [...instances,windows,deck.material.map]) resource.addEventListener("dispose",() => released++);
  city.traverse(m => {
    if (!m.geometry) return;
    meshes++;
    assert.ok(m.geometry.attributes.position.array.every(Number.isFinite));
    if (m.isInstancedMesh) assert.ok(m.instanceMatrix.array.every(Number.isFinite));
  });
  assert.ok(meshes < 32 && instances.length > 3 && instances.every(m => m.visible));
  camera.position.addScaledVector(town.normal,4000);
  view(camera);
  assert.ok(instances.some(m => !m.visible) && instances.some(m => m.visible));
  // All four outposts are closer than the city centre or either threshold.
  for (const [along,across] of [[1100,-1250],[2800,-1250],[4500,-1250],[2800,-2650]]) {
    const [lat,lon] = latLon(town.shipyard.runwayPose(along,across).up);
    settlements.push(settlementPlan(EARTH,{lat,lon,heading:0,level:1,name:"Outpost "+settlements.length}));
  }
  camera.position.copy(town.shipyard.toEarth([0,10,RUNWAY_Z-2800]));
  view(camera);
  assert.equal(scene.children.length,4);
  assert.equal(scene.getObjectByName("Runway 36"),field);
  camera.position.copy(town.origin).addScaledVector(town.normal,24000);
  view(camera);
  assert.equal(scene.children.length,0);
  assert.equal(released,instances.length+2);
});
