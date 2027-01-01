import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const THREE = await import("three");
const {surfaceMap} = await import("vidgen/surface-maps");
const {lanes} = await import("vidgen/planet-motorway");
const {motorwayMaterial} = await import("vidgen/planet-motorway-material");
const {motorwayFleet} = await import("vidgen/planet-motorway-fleet");
const {launchpad,runway} = await import("vidgen/planet-airfield");
const {RUNWAY,RUNWAY_WIDTH,RUNWAY_LEAD_IN} = await import("vidgen/planet-shipyard");
const {createRoadCar} = await import("vidgen/space-rover");
const {createSurveyROV} = await import("vidgen/space-rov");
const {createAerostat} = await import("vidgen/planet-aerostat");
const {partsKit} = await import("../games/spacesimulator/yard-parts.mjs");
const {createFloatplane} = await import("../games/spacesimulator/titan-floatplane.mjs");
hook.deregister();

function canvas(t) {
  const ctx = {fillRect(){},fillText(){},beginPath(){},arc(){},stroke(){},rotate(){},translate(){},
    createLinearGradient:()=>({addColorStop(){}})};
  globalThis.document = {createElement:() => ctx.canvas = {getContext:() => ctx}};
  t.after(()=>{delete globalThis.document;});
}

test("roughness is coherent linear data with mipmaps and a shared tile per finish",()=>{
  for (const kind of ["asphalt","concrete","masonry","lacquer","alloy","frost"]) {
    const map = surfaceMap(kind);
    assert.equal(map,surfaceMap(kind));
    assert.equal(map.colorSpace,THREE.NoColorSpace);
    assert.equal(map.wrapS,THREE.RepeatWrapping);
    assert.equal(map.wrapT,THREE.RepeatWrapping);
    assert.ok(map.generateMipmaps && map.minFilter === THREE.LinearMipmapLinearFilter);
    const {data,width} = map.image;
    let near = 0, far = 0;
    for (let i=1;i<data.length;i+=4) {
      near += Math.abs(data[i]-data[(i+4)%data.length]);
      far += Math.abs(data[i]-data[(i+width*2)%data.length]);
    }
    assert.ok(near>0 && far>near*1.25,kind);
  }
});

test("a route owns its seeded road surface while instanced cars share the lacquer tile",()=>{
  const build = seed => motorwayMaterial({seed,lanes});
  const a = build(27), b = build(27), c = build(28);
  const map = a.uniforms.uGrain.value;
  assert.deepEqual(map.image.data,b.uniforms.uGrain.value.image.data);
  assert.notDeepEqual(map.image.data,c.uniforms.uGrain.value.image.data);
  const fleet = motorwayFleet({worldId:"earth"},a);
  for (const {material} of fleet.object.children.slice(0,3))
    assert.equal(material.uniforms.uLacquer.value,surfaceMap("lacquer"));
  let releases = 0;
  map.addEventListener("dispose",()=>releases++);
  fleet.dispose();
  assert.equal(releases,0);
  for (const material of [a,b,c]) material.dispose();
  assert.equal(releases,1);
});

test("Runway 36 and Pad 01 have metre-scaled roughness and separate colour artwork",t=>{
  canvas(t);
  const field = runway({terrain:false,buildings:false});
  const {geometry,material} = field.children[0];
  const {uv} = geometry.attributes;
  assert.equal(material.roughnessMap,surfaceMap("asphalt"));
  assert.equal(material.map.colorSpace,THREE.SRGBColorSpace);
  assert.equal(uv.getY(0),RUNWAY+RUNWAY_LEAD_IN);
  assert.equal(uv.getX(1),RUNWAY_WIDTH);
  assert.equal(uv.getX(1)*material.map.repeat.x,1);
  assert.ok(field.children.slice(1).every(mesh=>!mesh.material.roughnessMap));
  const [base,deck] = launchpad().children;
  assert.equal(base.material.roughnessMap,surfaceMap("concrete"));
  assert.equal(deck.material.roughnessMap,base.material.roughnessMap);
  assert.equal(deck.material.map.colorSpace,THREE.SRGBColorSpace);
});

function mappedMeshes(root,kind) {
  const meshes = [];
  root.traverse(node=>{
    if (node.material?.roughnessMap !== surfaceMap(kind)) return;
    const {position,uv} = node.geometry.attributes;
    assert.equal(position.count,uv.count);
    assert.ok(uv.array.every(Number.isFinite) && uv.array.some(x=>x!==0));
    meshes.push(node);
  });
  assert.ok(meshes.length>0,kind);
  return meshes;
}

test("merged car, airframe, floatplane, laboratory and submersible retain finish UVs",t=>{
  canvas(t);
  const glow = new THREE.Texture(), car = createRoadCar({glow}), kit = partsKit(), rov = createSurveyROV({glow});
  t.after(()=>{car.dispose(); kit.dispose(); rov.dispose(); glow.dispose();});
  const body = car.object.getObjectByName("Hatchback");
  const [paint] = mappedMeshes(body,"lacquer");
  assert.equal(paint.material.normalMap,null);
  assert.ok(body.children.some(m=>m.material.isMeshStandardMaterial && !m.material.roughnessMap));
  for (const key of ["gliderWing","longRoot"]) mappedMeshes(kit.get(key),"lacquer");
  const scene = new THREE.Scene();
  createFloatplane(scene,glow);
  mappedMeshes(scene,"lacquer");
  mappedMeshes(createAerostat(),"lacquer");
  mappedMeshes(rov.object,"alloy");
});
