import test from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hook = planetImports();
const THREE = await import("three");
const {surfaceMap,surfaceMaterial} = await import("vidgen/surface-maps");
const {lanes} = await import("vidgen/planet-motorway");
const {motorwayMaterial} = await import("vidgen/planet-motorway-material");
const {motorwayFleet} = await import("vidgen/planet-motorway-fleet");
const {launchpad,runway} = await import("vidgen/planet-airfield");
const {RUNWAY,RUNWAY_WIDTH,RUNWAY_LEAD_IN} = await import("vidgen/planet-shipyard");
const {craft,platingMaps} = await import("vidgen/space-craft");
const {createRoadCar,createRover,createRacer} = await import("vidgen/space-rover");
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
  for (const {material,geometry} of fleet.object.children.slice(0,3)) {
    assert.equal(material.uniforms.uLacquer.value,surfaceMap("lacquer"));
    const {occlusion,panel}=geometry.attributes;
    assert.equal(occlusion.count,panel.count);
    assert.ok(occlusion.array.some((x,i)=>panel.getW(i)===1 && x>0));
  }
  assert.ok(!fleet.object.children[3].geometry.attributes.occlusion);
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

test("plate grooves and pavement joints share the roughness UVs and spare open faces",()=>{
  const {orm} = platingMaps(64,{tiles:2,pillow:0,rivets:false,specks:0});
  const at = x=>orm[4*(16*64+x)];
  assert.ok(at(0)<at(1) && at(1)<at(2));
  assert.equal(at(2),255);
  const deck = surfaceMaterial("concrete"), {data,width} = deck.aoMap.image;
  assert.equal(deck.aoMap,deck.roughnessMap);
  assert.ok(data[4*width]<data[4*(width+1)]);
  deck.dispose();
});

test("craft joint masks leave paint, windows and direct light separate",()=>{
  const ship=craft("probe",{detail:"far"}), {paint,window,glass}=ship.materials;
  assert.equal(paint.aoMap,paint.roughnessMap);
  assert.equal(paint.aoMap.channel,0);
  for (const m of [window,glass]) {
    assert.equal(m.aoMap,null);
    assert.ok(!m.defines.VERTEX_OCCLUSION);
  }
  const meshes=ship.object.getObjectsByProperty("isMesh",true).filter(m=>m.material.defines?.VERTEX_OCCLUSION);
  assert.ok(meshes.some(m=>m.geometry.attributes.occlusion.array.some(x=>x>0)));
  const shader={...THREE.ShaderLib.standard,defines:meshes[0].material.defines,uniforms:{}};
  meshes[0].material.onBeforeCompile(shader);
  assert.match(shader.fragmentShader,/indirectDiffuse \*= vAmbientVisibility/);
  assert.doesNotMatch(shader.fragmentShader,/\.direct\w+ .*= .*vAmbientVisibility/);
  ship.dispose();
});

test("the wheel arches receive local shade while the roof, decals, lamps and glass stay clear",t=>{
  canvas(t);
  const glow=new THREE.Texture(), car=createRoadCar({glow});
  t.after(()=>{car.dispose(); glow.dispose();});
  const body=car.object.getObjectByName("Hatchback");
  const [paint]=mappedMeshes(body,"lacquer");
  const {position,normal,occlusion}=paint.geometry.attributes;
  assert.ok(occlusion.normalized && occlusion.array instanceof Uint8Array);
  let arch=0,roof=0;
  for (let i=0;i<position.count;i++) {
    const y=position.getY(i), z=Math.abs(position.getZ(i));
    if (Math.hypot(y+.13,z-1.32)<.41 && Math.abs(position.getX(i))>.7)
      arch=Math.max(arch,occlusion.getX(i));
    if (y>1.03 && normal.getY(i)>.9) {
      assert.equal(occlusion.getX(i),0);
      roof++;
    }
  }
  assert.ok(arch>.2 && roof>0);
  const [trim]=mappedMeshes(body,"alloy");
  assert.ok(trim.geometry.attributes.occlusion);
  assert.ok(trim.material.metalness>.75 && paint.material.metalness<.1);
  for (const m of body.children) if (m!==paint && m!==trim) assert.ok(!m.geometry.attributes.occlusion);
  const wheels=car.object.getObjectsByProperty("name","Road tyre");
  for (const wheel of wheels) assert.equal(mappedMeshes(wheel,"alloy")[0].material,trim.material);
  const mask=wheels[0].children[0].geometry.attributes.occlusion;
  const before=mask.array.slice();
  car.update(10,{speed:30,steer:.8});
  assert.ok(wheels.every(w=>w.children[0].geometry.attributes.occlusion===mask));
  assert.deepEqual(mask.array,before);
  for (const build of [createRacer,createRover]) for (const offworld of [true,false]) {
    const rover=build({glow,offworld});
    assert.ok(rover.object.children[0].children.some(mesh=>mesh.geometry.attributes.occlusion));
    rover.dispose();
  }
});

test("hatchback panels face out across the arches and both beams start on the lit lenses",t=>{
  canvas(t);
  const glow=new THREE.Texture(), car=createRoadCar({glow});
  t.after(()=>{car.dispose(); glow.dispose();});
  const {mount,lamp}=car.lamps;
  const p=new THREE.Vector3(), a=p.clone(), b=p.clone(), c=p.clone(), normal=p.clone();
  const lamps=new Set(), axle=Math.abs(car.wheels[0].z);
  for (const {geometry,material} of mount.children) {
    const {position}=geometry.attributes;
    for (let i=0;i<position.count;i++) {
      p.fromBufferAttribute(position,i);
      if (material.isMeshBasicMaterial && !material.map && p.z<0) {
        const side=Math.sign(p.x);
        if (p.setX(Math.abs(p.x)).distanceTo(lamp)<1e-5) lamps.add(side);
      }
      if (Math.abs(p.x)>.6) {
        const clearance=Math.hypot(p.y+mount.position.y-car.radius,Math.abs(p.z)-axle)-car.radius;
        assert.ok(clearance>.03);
      }
    }
  }
  assert.equal(lamps.size,2);
  const wheel=car.wheels[0].wheel;
  for (const {geometry} of [...mount.children,...wheel.children]) {
    const {index,attributes}=geometry;
    for (let i=0;i<index.count;i+=3) {
      normal.set(0,0,0);
      for (const [k,point] of [a,b,c].entries()) {
        const j=index.getX(i+k);
        point.fromBufferAttribute(attributes.position,j);
        normal.add(p.fromBufferAttribute(attributes.normal,j));
      }
      assert.ok(b.sub(a).cross(c.sub(a)).dot(normal)>0,"zero area or folded panel");
    }
  }
  const rubber=wheel.children[0].geometry.attributes.position;
  let radius=0, sidewall=0;
  for (let i=0;i<rubber.count;i++) {
    p.fromBufferAttribute(rubber,i);
    const r=Math.hypot(p.y,p.z);
    radius=Math.max(radius,r);
    if (r<car.radius-.02) sidewall=Math.max(sidewall,Math.abs(p.x));
  }
  assert.ok(Math.abs(radius-car.radius)<1e-6 && sidewall>.1);
});
