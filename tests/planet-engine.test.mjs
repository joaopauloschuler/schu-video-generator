import {test} from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";

const hooks = planetImports();
const THREE = await import("three");
const {surfacePoint, sunAt} = await import("vidgen/planet-engine");
const {createTerrain} = await import("../src/vidgen/data/web/modules/planet-tiles.js");
const {createPlanarReflection} = await import("vidgen/planet-water");
const {faceDirection, headingVector, marsHeight, marsSurface, MARS_RADIUS, MARS_SITES, onGlobe} =
  await import("vidgen/planet-surface");
const {air} = await import("vidgen/space-air");
const {createClouds} = await import("../src/vidgen/data/web/modules/planet-clouds.js");
const {vehicleLights} = await import("../src/vidgen/data/web/modules/planet-lamps.js");
const {airEnvironment,rigEnvironment} = await import("vidgen/space-craft");
const {lanes} = await import("vidgen/planet-motorway");
const {motorwayMaterial} = await import("vidgen/planet-motorway-material");
const {motorwayFleet} = await import("vidgen/planet-motorway-fleet");
hooks.deregister();

function fixture(t) {
  const material = new THREE.ShaderMaterial({uniforms: {uRange: {value: new THREE.Vector2()}}});
  const terrain = createTerrain({material, radius: MARS_RADIUS, relief: 40000,
    surface: (up, out) => marsSurface(up, 15, out)});
  const camera = new THREE.PerspectiveCamera(48, 16/9, .04, 5e7);
  const aim = (up, height) => {
    camera.position.copy(surfacePoint(up, height));
    camera.lookAt(0,0,0);
  };
  t.after(() => { terrain.dispose(); material.dispose(); });
  return {terrain, camera, aim, material};
}

test("body coordinates keep the requested clearance and sun bearing at a pole and a cube corner", () => {
  for (const up of [[0,1,0], faceDirection(0,1,1)]) {
    const foot = surfacePoint(up, .04, 37), sun = sunAt(up, 30, 68);
    assert.ok(Math.abs(foot.length()-MARS_RADIUS-marsHeight(up, 37)-.04) < 1e-8);
    assert.ok(Math.abs(sun.dot(foot.normalize())-.5) < 1e-12);
    assert.ok(Math.abs(sun.dot(new THREE.Vector3(...headingVector(up, 68)))-Math.sqrt(.75)) < 1e-12);
  }
});

test("incremental refinement retains a parent until its replacements exist and culls the far face", t => {
  const {terrain, camera, aim} = fixture(t);
  aim([1,0,0], 7e6);
  const initial = terrain.update(camera, {budget: 0});
  assert.equal(initial.cached, 6);
  assert.ok(initial.pending > 0);
  const front = terrain.object.getObjectByName("0/0/0/0");
  assert.ok(front);
  assert.equal(terrain.object.getObjectByName("1/0/0/0"), undefined);
  const first = terrain.update(camera, {budget: 1});
  assert.equal(first.built, 1);
  assert.equal(first.pending, initial.pending - 1);
  assert.equal(front.parent, terrain.object);
  const next = terrain.update(camera, {budget: 3});
  assert.equal(next.built, 3);
  assert.equal(front.parent, null);
  for (let i = 0; i < 4; i++) {
    assert.ok(terrain.object.getObjectByName(`0/1/${i%2}/${i>>1}`));
  }
  const low = front.geometry.attributes.position;
  const child = terrain.object.getObjectByName("0/1/0/0");
  const fine = child.geometry.attributes;
  const parentMask = front.geometry.attributes.cover;
  assert.equal(fine.cover.normalized,true);
  assert.ok(fine.cover.array instanceof Uint8Array);
  for (let k = 0; k < 4; k++) {
    const expected = (parentMask.getComponent(0,k)+parentMask.getComponent(1,k))*.5;
    assert.ok(Math.abs(fine.lowCover.getComponent(1,k)-expected) <= .5/255+1e-8);
    assert.equal(fine.cover.getComponent(0,k),parentMask.getComponent(0,k));
  }
  const read = (attr, i) => new THREE.Vector3(attr.getX(i), attr.getY(i), attr.getZ(i));
  const target = read(low, 0).lerp(read(low, 1), .5).add(front.position);
  const collapsed = read(fine.position, 1).add(read(fine.collapse, 1)).add(child.position);
  assert.ok(target.distanceTo(collapsed) < .25);
  assert.throws(() => terrain.update(camera, {budget: -1}), /budget/);
  camera.lookAt(camera.position.clone().multiplyScalar(2));
  assert.equal(terrain.update(camera, {settle: true}).visible, 0);
});

test("the natural material mask separates ice, sand and grass from water and graded sites", t => {
  const {camera,material,aim} = fixture(t);
  const terrain = createTerrain({material,radius:MARS_RADIUS,relief:1000,surface:([,y,z],out) => {
    Object.assign(out,{r:1,g:1,b:1,height:0,rock:0,ice:.25,sand:.5,grass:.75,graded:y>0,depth:z>0 ? 1 : 0});
  }});
  t.after(() => terrain.dispose());
  aim([1,0,0],7e6);
  terrain.update(camera,{budget:0});
  const {cover} = terrain.object.getObjectByName("0/0/0/0").geometry.attributes;
  assert.deepEqual(Array.from(cover.array.slice(0,3)),[64,128,191]);
  for (const i of [0,16,272,288]) {
    const [,y,z] = faceDirection(0,i%17/8-1,Math.floor(i/17)/8-1);
    assert.equal(cover.getW(i),Number(y<=0 && z<=0));
  }
});

test("tile-relative geometry meets at a three-face junction with fine spacing and skirts", t => {
  const {terrain, camera, aim} = fixture(t);
  const up = faceDirection(0,1,1), corner = surfacePoint(up);
  aim(up, 1.8);
  const stats = terrain.update(camera, {settle: true});
  assert.equal(stats.pending, 0);
  const faces = new Set(), p = new THREE.Vector3(), q = new THREE.Vector3();
  for (const tile of terrain.object.children) {
    const {position, normal} = tile.geometry.attributes;
    const row = Math.sqrt(position.count + 8) - 2; // n² grid + 4(n-1) skirt
    for (const i of [0, row-1, row*(row-1), row*row-1]) {
      p.fromBufferAttribute(position, i).add(tile.position);
      if (p.distanceTo(corner) > 1e-5) continue;
      faces.add(tile.name[0]);
      assert.ok(q.fromBufferAttribute(normal, i).dot(new THREE.Vector3(...up)) > .85);
      const j = i%row ? i-1 : i+1;
      assert.ok(p.distanceTo(q.fromBufferAttribute(position, j).add(tile.position)) < .5);
      const rim = [0, row*(row-1), row*row-1, row-1].indexOf(i);
      q.fromBufferAttribute(position, row*row + rim*(row-1)).add(tile.position);
      assert.ok(q.length() < p.length());
    }
  }
  assert.deepEqual(faces, new Set(["0", "3", "5"]));
});

test("a fine rim meets its coarser neighbour after the distance morph", t => {
  const {terrain, camera, material} = fixture(t);
  const site = MARS_SITES[0], up = onGlobe(site.lat, site.lon);
  camera.position.copy(surfacePoint(up, 1.7));
  camera.up.fromArray(up);
  const forward = new THREE.Vector3(...headingVector(up, site.heading));
  camera.lookAt(camera.position.clone().add(forward).addScaledVector(camera.up, -.1));
  terrain.update(camera, {settle: true});
  const range = material.uniforms.uRange.value;
  const tiles = new Map(terrain.object.children.map(tile => [tile.name, tile]));
  function vertex(tile, i) {
    const {position, collapse} = tile.geometry.attributes;
    const p = new THREE.Vector3().fromBufferAttribute(position, i).add(tile.position);
    const score = p.distanceTo(camera.position)*collapse.getW(i);
    return p.addScaledVector(new THREE.Vector3().fromBufferAttribute(collapse, i),
      THREE.MathUtils.smoothstep(score, range.x, range.y));
  }
  let checked = 0;
  for (const [key, fine] of tiles) {
    const [face, level, x, y] = key.split("/").map(Number);
    if (!(x%2)) continue;
    const coarse = tiles.get([face, level-1, (x+1)/2, y>>1].join("/"));
    if (!coarse) continue;
    const row = Math.sqrt(fine.geometry.attributes.position.count + 8) - 2;
    for (let i = 0; i < row; i++) {
      const a = vertex(fine, (i+1)*row-1).project(camera);
      if (Math.max(Math.abs(a.x), Math.abs(a.y), Math.abs(a.z)) > 1) continue;
      const j = (i + (y%2)*(row-1))/2;
      const b = vertex(coarse, Math.floor(j)*row).lerp(vertex(coarse, Math.ceil(j)*row), .5).project(camera);
      assert.ok(Math.hypot((a.x-b.x)*960, (a.y-b.y)*540) < .25, key);
      checked++;
    }
  }
  assert.ok(checked > 0);
});

test("a streamed landing converges to the settled selection without exceeding the per-frame budget", t => {
  const {terrain, camera, aim} = fixture(t);
  const up = faceDirection(4, .36, .23);
  aim(up, 6);
  let stats = terrain.update(camera);
  for (let frame = 0; stats.pending && frame < 96; frame++) {
    const next = terrain.update(camera, {budget: 7});
    assert.ok(next.built <= 7 && next.pending < stats.pending);
    stats = next;
  }
  assert.equal(stats.pending, 0);
  const before = terrain.object.children.map(tile => tile.name);
  assert.equal(terrain.update(camera, {settle: true}).built, 0);
  assert.deepEqual(terrain.object.children.map(tile => tile.name), before);
  terrain.object.updateMatrixWorld();
  const ray = new THREE.Raycaster(camera.position, new THREE.Vector3(...up).negate());
  const [ground] = ray.intersectObject(terrain.object);
  assert.ok(Math.abs(ground.distance - 6) < .025);
});

test("settled seeks repeat the same meshes, evict old geometry and release the last view", t => {
  const {terrain, camera, aim} = fixture(t);
  function seek(up) {
    aim(up, 8e6);
    const stats = terrain.update(camera, {settle: true});
    assert.equal(stats.pending, 0);
    assert.ok(stats.cached <= 896);
    return terrain.object.children.map(m => [m.name, m.geometry.attributes.position.getX(3)]);
  }
  const start = seek([1,0,0]);
  assert.equal(terrain.update(camera).built, 0);
  let disposed = 0;
  for (const mesh of terrain.object.children) mesh.geometry.addEventListener("dispose", () => disposed++);
  seek([-1,0,0]);
  assert.ok(disposed > 0);
  assert.deepEqual(seek([1,0,0]), start);
  terrain.dispose();
  assert.equal(disposed, start.length);
  assert.equal(terrain.object.children.length, 0);
});

function recordingRenderer() {
  let target = null, face = 0, level = 0;
  return {isWebGLRenderer:true,coordinateSystem:THREE.WebGLCoordinateSystem,autoClear:true,
    shadowMap:{autoUpdate:true},xr:{enabled:false},extensions:{has:name=>name==="EXT_color_buffer_float"},
    state:{buffers:{depth:{getReversed:()=>false}}},getRenderTarget:()=>target,getActiveCubeFace:()=>face,
    getActiveMipmapLevel:()=>level,setRenderTarget(next,f=0,l=0) { target=next; face=f; level=l; },faces:[],
    render(scene) { if (target?.isWebGLCubeRenderTarget) this.faces.push(scene); }};
}

test("standalone lighting preserves the active cube face and hands rotation back to a replacement map", t => {
  const renderer = recordingRenderer(), scene = new THREE.Scene();
  const sky = air(renderer,"earth",{sun:[0,0,1],quality:"fast",shadows:false});
  const reflections = airEnvironment(sky), target = new THREE.WebGLCubeRenderTarget(32);
  const replacement = new THREE.Texture(), original = scene.environmentRotation.set(.4,.2,0).clone();
  t.after(()=>{ reflections.dispose(); sky.dispose(); target.dispose(); replacement.dispose(); });
  renderer.setRenderTarget(target,4,2);
  renderer.autoClear = false;
  function checkTarget() {
    assert.equal(renderer.getRenderTarget(),target);
    assert.equal(renderer.getActiveCubeFace(),4);
    assert.equal(renderer.getActiveMipmapLevel(),2);
    assert.equal(renderer.autoClear,false);
  }
  reflections.update(scene);
  checkTarget();
  assert.ok(!scene.environmentRotation.equals(original));
  scene.environment = replacement;
  reflections.update(scene);
  assert.equal(scene.environment,replacement);
  assert.ok(scene.environmentRotation.equals(original));
  scene.environment = null;
  reflections.update(scene);
  scene.environment = replacement;
  const authored = scene.environmentRotation.set(.2,.6,.1).clone();
  reflections.detach();
  assert.ok(scene.environmentRotation.equals(authored));
  scene.environment = null;
  scene.add(new THREE.HemisphereLight());
  rigEnvironment(renderer,scene).dispose();
  checkTarget();
});

test("HDR sky follows the local horizon, shares one filtered texture and leaves the scene and lights intact", t => {
  const renderer = recordingRenderer(), scene = new THREE.Scene(), other = new THREE.Scene();
  const sky = air(renderer,"earth",{sun:[1,0,0],quality:"fast",exposure:"camera",ground:false,shadows:false});
  const reflections = sky.reflections = airEnvironment(sky);
  const road = motorwayMaterial({lanes,seed:16},sky);
  const fleet = motorwayFleet({worldId:"earth"},road);
  t.after(()=>{ fleet.dispose(); road.dispose(); sky.dispose(); });
  const {uRadiance,uRadianceRotation} = reflections.uniforms;
  const original = scene.environmentRotation.set(.1,.2,.3).clone();
  scene.add(sky.object,fleet.object);
  const radius = sky.model.radius;
  function observe(up,metres=5) {
    sky.update(0,{camera:up.map(x=>x*(radius+metres)),center:[0,0,0]});
    const map = sky.uniforms.uAirMap.value.clone();
    reflections.update(scene);
    assert.ok(sky.uniforms.uAirMap.value.equals(map));
    const y = new THREE.Vector3(0,1,0), local = new THREE.Vector3(...up);
    assert.ok(y.clone().applyEuler(scene.environmentRotation).distanceTo(local)<1e-6);
    assert.ok(local.applyMatrix3(uRadianceRotation.value).distanceTo(y)<1e-6);
  }
  observe([0,1,0]);
  const texture = scene.environment;
  assert.equal(texture.type,THREE.HalfFloatType);
  assert.equal(texture.mapping,THREE.CubeUVReflectionMapping);
  assert.equal(road.uniforms.uRadiance.value,texture);
  for (const mesh of fleet.object.children) {
    assert.equal(mesh.material.defines.REFLECTIONS,!mesh.material.transparent);
    if (!mesh.material.transparent) {
      assert.equal(mesh.material.uniforms.uRadiance,uRadiance);
      assert.ok(mesh.geometry.attributes.panel.array.some((v,i)=>i%4===3 && v===6));
    }
  }
  observe([0,0,1],6);
  assert.equal(renderer.faces.length,6);
  assert.ok(renderer.faces.every(s=>s!==scene && s.children.length===1 && s.children[0]!==sky.object));
  observe([1,0,0]);
  observe([-1,0,0]);
  observe([-1,0,0],400000);
  assert.equal(renderer.faces.length,24);
  assert.equal(scene.environment,texture);
  assert.equal(sky.material.uniforms.uGroundOn.value,0);
  assert.equal(renderer.getRenderTarget(),null);
  assert.equal(renderer.shadowMap.autoUpdate,true);
  other.environment = new THREE.Texture();
  const authored = other.environment;
  reflections.update(other);
  assert.equal(scene.environment,null);
  assert.ok(scene.environmentRotation.equals(original));
  assert.equal(other.environment,authored);
  let disposed = 0;
  texture.renderTarget.addEventListener("dispose",()=>disposed++);
  reflections.dispose();
  assert.equal(disposed,1);
  assert.equal(uRadiance.value,null);
});

test("authored vehicle lights bake once and release the HDR target on scene removal", () => {
  const renderer = recordingRenderer(), scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight(),new THREE.DirectionalLight(0xffffff,4));
  assert.equal(airEnvironment({renderer:{isWebGLRenderer:true}}),null);
  rigEnvironment({},scene);
  assert.equal(scene.environment,null);
  rigEnvironment(renderer,scene);
  const texture = scene.environment;
  rigEnvironment(renderer,scene);
  assert.equal(renderer.faces.length,6);
  assert.equal(scene.environment,texture);
  let disposed = 0;
  texture.renderTarget.addEventListener("dispose",()=>disposed++);
  scene.clear();
  assert.equal(disposed,1);
  assert.equal(scene.environment,null);
});

test("cirrus casts into the camera atmosphere with the visible deck's wind and altitude", t => {
  const renderer = recordingRenderer(), camera = new THREE.PerspectiveCamera();
  renderer.getDrawingBufferSize = size => size.set(160,90);
  const sky = air(renderer,"earth",{ground:false,quality:"fast",shadows:{share:.125,reach:48000}});
  const radius = sky.model.radius, data = new THREE.Texture();
  const uniforms = {...sky.uniforms,uTime:{value:90},uRadius:{value:radius},uSoil:{value:data}};
  const clouds = createClouds(uniforms,{id:"earth"},sky);
  t.after(()=>{ clouds.dispose(); sky.dispose(); data.dispose(); });
  const [caster] = sky.casters;
  assert.equal(caster.top,clouds.object.material.uniforms.uCirrus.value.y);
  for (const name of ["uTime","uRadius","uSoil","uCirrus"])
    assert.equal(caster.uniforms[name],clouds.object.material.uniforms[name]);
  const target = new THREE.WebGLCubeRenderTarget(32);
  t.after(()=>target.dispose());
  renderer.setRenderTarget(target,3,1);
  renderer.autoClear = false;
  camera.position.set(0,radius+32,0);
  sky.update(0,{camera,sun:[0,.2,1],center:[0,0,0]}).drawShadows();
  assert.equal(sky.uniforms.uAirShade.value.x,1);
  assert.equal(sky.uniforms.uAirShadow.value.image.width,20);
  assert.equal(renderer.getRenderTarget(),target);
  assert.equal(renderer.getActiveCubeFace(),3);
  assert.equal(renderer.getActiveMipmapLevel(),1);
  assert.equal(renderer.autoClear,false);
  sky.update(1,{camera,sun:[0,-1,0]}).drawShadows();
  assert.equal(sky.uniforms.uAirShade.value.x,0);
  camera.position.y += 200000;
  sky.update(2,{camera,sun:[0,1,0]}).drawShadows();
  assert.equal(sky.uniforms.uAirShade.value.x,0);
});

test("vehicle lights track their mount in metres, follow haze and reset between views",t => {
  const sky = air(recordingRenderer(),"earth",{shadows:false});
  const beams = vehicleLights(sky);
  const {uLampCount,uLamp,uLampAxis,uLampMist} = beams.uniforms;
  const mount = new THREE.Group(), eye = new THREE.Vector3(6371003,0,0);
  const vehicle = {object:mount,lamps:{mount,lamp:new THREE.Vector3(.61,.7,-2.3)}};
  t.after(()=>sky.dispose());
  mount.position.copy(eye).add(new THREE.Vector3(-2.4,0,-10));
  mount.rotation.z = -Math.PI/2;
  sky.uniforms.uAirMap.value.w = -.5;
  beams.update(eye,0,vehicle);
  const clear = uLampMist.value;
  beams.update(eye,.09,vehicle);
  assert.ok(uLampMist.value > 10*clear);
  assert.equal(uLampCount.value,2);
  assert.ok(Math.abs(uLamp.value[0].x+1.7) < 1e-7);
  assert.equal(uLamp.value[0].z,-12.3);
  assert.ok(uLampAxis.value[0].z < -.99 && uLampAxis.value[0].x < 0);
  for (const z of [-32,-15,-20]) beams.traffic(new THREE.Matrix4().makeTranslation(0,0,z),vehicle.lamps.lamp,false,1);
  assert.equal(uLampCount.value,4);
  assert.equal(uLamp.value[2].z,-17.3);
  assert.ok(uLamp.value[2].w > 0);
  beams.traffic(new THREE.Matrix4().makeTranslation(0,0,15),vehicle.lamps.lamp,false,1);
  assert.equal(uLamp.value[2].w,0);
  sky.uniforms.uAirMap.value.w = .7;
  beams.update(eye,.03,vehicle);
  assert.equal(uLampCount.value,0);
  vehicle.lamps.tunnel = true;
  beams.update(eye,.03,vehicle);
  assert.equal(uLampCount.value,2);
  beams.update(eye,.08);
  assert.equal(uLampCount.value,0);
  sky.state.height = 100000;
  beams.update(eye,.08,vehicle);
  assert.equal(uLampCount.value,0);
});

function planarRenderer() {
  const clear = new THREE.Color(0x345678);
  let alpha = .7;
  return Object.assign(recordingRenderer(),{
    domElement:{width:1280,height:720},autoClear:false,autoClearColor:false,autoClearDepth:false,
    getClearColor:c => c.copy(clear),getClearAlpha:() => alpha,
    setClearColor(c,a) { clear.set(c); alpha = a; },
  });
}

test("planar camera matches a banked off-axis lens over an Earth-size globe and clips the lake bed", () => {
  const radius = 6371000, up = new THREE.Vector3(1,1,1).normalize();
  const scene = new THREE.Scene(), rig = new THREE.Group(), renderer = planarRenderer();
  const camera = new THREE.PerspectiveCamera(51,16/9,.04,2e8);
  camera.setViewOffset(1480,820,40,85,1280,720);
  camera.position.y = 3;
  camera.lookAt(0,0,-11);
  camera.rotateZ(.35);
  rig.position.copy(up).multiplyScalar(radius);
  rig.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),up);
  rig.add(camera);
  scene.add(rig);
  const mirror = createPlanarReflection({radius});
  const {mirrorView,reflection,mirrorWeight} = mirror.uniforms;
  let draws = 0, target, disposed = false;
  renderer.render = (world,eye) => {
    draws++;
    assert.equal(world,scene);
    assert.equal(reflection.value,null);
    assert.ok(mirrorWeight.value < 0);
    target ??= renderer.getRenderTarget();
    assert.equal(renderer.getRenderTarget(),target);
    assert.equal(target.width,494);
    assert.ok(Math.abs(eye.position.length()-radius+3)<1e-7);
    const p = rig.localToWorld(new THREE.Vector3(2,0,-11));
    const a = p.clone().project(camera), b = p.clone().project(eye);
    assert.ok(Math.abs(a.x-b.x)<1e-7 && Math.abs(a.y+b.y)<1e-7);
    const ray = p.clone().sub(camera.getWorldPosition(new THREE.Vector3()));
    assert.ok(ray.applyMatrix4(mirrorView.value).distanceTo(b)<1e-7);
    assert.ok(p.clone().add(up).project(eye).z > -1 && p.sub(up).project(eye).z < -1);
    mirror.update(renderer,scene,eye,() => true);
  };
  mirror.update(renderer,scene,camera,() => true);
  assert.equal(mirrorWeight.value,1);
  assert.equal(reflection.value,target.texture);
  mirror.update(renderer,scene,camera,() => true);
  assert.equal(draws,2);
  target.addEventListener("dispose",() => disposed = true);
  mirror.dispose();
  assert.ok(disposed);
  assert.equal(reflection.value,null);
});

test("planar pass skips dry, underwater, high and sky views and restores state on failure", () => {
  const scene = new THREE.Scene(), renderer = planarRenderer(), camera = new THREE.PerspectiveCamera();
  const water = new THREE.Mesh(), overlay = new THREE.Mesh(), boat = new THREE.Mesh(), foam = new THREE.Mesh();
  overlay.userData.overlay = true;
  foam.material.transparent = true;
  const sun = new THREE.DirectionalLight();
  sun.castShadow = true;
  scene.add(water,overlay,foam,boat,sun);
  scene.background = new THREE.Color(0xdefabc);
  const shade = {value:new THREE.Vector4()}, lamps = {value:2};
  const sky = {uniforms:{uAirShade:shade},lamps:{uniforms:{uLampCount:lamps}},drawShadows() { shade.value.x = 1; }};
  const previous = new THREE.WebGLCubeRenderTarget(32);
  renderer.setRenderTarget(previous,3,2);
  renderer.shadowMap.needsUpdate = renderer.xr.enabled = true;
  const mirror = createPlanarReflection({level:-1.65,sky});
  let draws = 0;
  renderer.render = () => {
    draws++;
    assert.ok(!water.visible && !overlay.visible && !foam.visible && boat.visible);
    assert.ok(!shade.value.x && !lamps.value);
    assert.equal(sun.castShadow,false);
    assert.ok(renderer.autoClearColor && renderer.autoClearDepth);
    assert.ok(!renderer.shadowMap.needsUpdate && !renderer.shadowMap.autoUpdate && !renderer.xr.enabled);
    throw new Error("interrupted");
  };
  const draw = () => mirror.update(renderer,scene,camera,() => true,water);
  camera.position.y = -2;
  draw();
  camera.position.y = 300;
  draw();
  camera.position.y = 0;
  camera.lookAt(0,2,0);
  draw();
  camera.lookAt(0,-1.65,-5);
  mirror.update(renderer,scene,camera,() => false,water);
  mirror.update({isWebGLRenderer:true},scene,camera,() => true,water);
  assert.equal(draws,0);
  assert.throws(draw,/interrupted/);
  assert.ok(water.visible && overlay.visible && foam.visible && boat.visible);
  assert.equal(sun.castShadow,true);
  assert.equal(scene.background.getHex(),0xdefabc);
  assert.equal(shade.value.x,1);
  assert.equal(lamps.value,2);
  assert.equal(renderer.getRenderTarget(),previous);
  assert.equal(renderer.getActiveCubeFace(),3);
  assert.equal(renderer.getActiveMipmapLevel(),2);
  assert.equal(renderer.getClearColor(new THREE.Color()).getHex(),0x345678);
  assert.equal(renderer.getClearAlpha(),.7);
  assert.ok(!renderer.autoClearColor && !renderer.autoClearDepth);
  assert.ok(!renderer.autoClear && renderer.shadowMap.needsUpdate && renderer.shadowMap.autoUpdate && renderer.xr.enabled);
  assert.equal(mirror.uniforms.mirrorWeight.value,0);
  mirror.dispose();
  previous.dispose();
});

test("planar lake can start across a beach and reverts to sky when it freezes", () => {
  const scene = new THREE.Scene(), renderer = planarRenderer(), camera = new THREE.PerspectiveCamera();
  const mirror = createPlanarReflection({level:-1.65});
  camera.position.y = .35;
  const wet = p => p.z < -50 && p.z > -110;
  mirror.update(renderer,scene,camera,wet);
  assert.equal(mirror.uniforms.mirrorWeight.value,1);
  mirror.update(renderer,scene,camera,() => false);
  assert.equal(mirror.uniforms.mirrorWeight.value,0);
  mirror.dispose();
});
