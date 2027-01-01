import {test} from "node:test";
import assert from "node:assert/strict";
import {planetImports} from "./planet-imports.mjs";
import {motionSetting} from "../games/spacesimulator/motion-setting.mjs";

const hook = planetImports();
const THREE = await import("three");
const {createPlanetMotion} = await import("vidgen/planet-motion");
const {shutterTimes,shutterSeconds} = await import("vidgen/three-finish");
const {displayMode} = await import("vidgen/space-air");
hook.deregister();

test("live shutter agrees with offline sample times and stays fixed across refresh rates", () => {
  const times = shutterTimes(0,60,5,180);
  assert.equal(times.at(-1),0);
  assert.equal((Math.max(...times)-Math.min(...times))*5/4,shutterSeconds(60));
  assert.equal(shutterSeconds(60),1/120);
  assert.deepEqual(shutterTimes(1,60,5,0),[1]);
});

function drive(supported=true) {
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(49,1.5,.04,2e8);
  const object = new THREE.Group(), wheel = new THREE.Group(), skin = new THREE.MeshStandardMaterial();
  const panel = new THREE.Mesh(new THREE.BoxGeometry(),skin), rim = panel.clone();
  wheel.add(rim);
  wheel.position.set(1,.33,0);
  object.add(panel,wheel);
  scene.add(object);
  const vehicle = {object,wheels:[{wheel}],radius:.33}, speed = 110/3.6;
  const gl = {getContextAttributes:() => ({}),FRAMEBUFFER_COMPLETE:1,checkFramebufferStatus:()=>1};
  let target = null, draws = 0, bindings = 0, uniforms, released = 0;
  const renderer = {
    capabilities:{logarithmicDepthBuffer:true},xr:{},extensions:{has:()=>supported},
    getContext:() => gl,getDrawingBufferSize:v=>v.set(240,160),
    getRenderTarget:()=>target,
    setRenderTarget(rt) {
      if (rt && !bindings++) rt.addEventListener("dispose",() => released++);
      target = rt;
    },
    render(root) {
      if (root!==scene) {
        assert.equal(target,null);
        uniforms = root.material.uniforms;
        return;
      }
      draws++;
      camera.updateMatrixWorld();
      scene.updateMatrixWorld();
      if (!target) return;
      assert.equal(displayMode(renderer),2);
      for (const mesh of [panel,rim]) {
        skin.onBeforeRender(renderer,scene,camera,mesh.geometry,mesh);
        assert.equal(skin.blendAlpha,mesh===panel ? 0 : 1/8);
      }
    },
  };
  const motion = createPlanetMotion(renderer);
  function frame(dt,options={}) {
    camera.position.z = 6371000-speed*dt;
    object.position.copy(camera.position);
    object.position.z -= 10;
    const before = skin.onBeforeRender, count = draws;
    uniforms = null;
    motion.render(scene,camera,{vehicle,speed,seconds:dt,...options});
    assert.equal(draws,count+1);
    assert.equal(skin.blending,THREE.NormalBlending);
    assert.equal(skin.onBeforeRender,before);
    assert.equal(target,null);
    return uniforms;
  }
  return {camera,frame,motion,skin,get bindings(){return bindings;},get released(){return released;}};
}

test("Earth-scale camera translation, signed traffic and wheel rotation use metres per exposure", () => {
  for (const fps of [25,60,120]) {
    const d = drive();
    d.camera.setViewOffset(300,200,7,12,300,200);
    assert.equal(d.frame(0),null);
    const u = d.frame(1/fps,{direction:-1});
    assert.ok(Math.abs(u.uTravel.value.z+110/3.6/120)<1e-8);
    assert.equal(u.uRoad.value.z,1/120);
    assert.equal(u.uLens.value.z,d.camera.projectionMatrix.elements[8]);
    assert.equal(u.uCount.value,1);
    assert.deepEqual(u.uHub.value[0].toArray(),[1,.33,-10,.33]);
    assert.ok(Math.abs(u.uSpin.value[0].x-110/3.6/120/.33)<1e-8);
    assert.equal(d.frame(2/fps,{vehicle:null}),null);
    assert.equal(d.released,1);
  }
});

test("no pass when disabled, stopped, paused, seeking, turning abruptly or missing float buffers", () => {
  const d = drive();
  d.frame(0,{vehicle:null});
  d.frame(.02);
  d.frame(.04,{speed:0});
  d.frame(.04);
  d.frame(.06,{cut:true});
  d.camera.rotateY(1);
  d.frame(.08);
  d.frame(1);
  d.frame(0);
  assert.equal(d.bindings,0);
  const low = drive(false);
  low.frame(0);
  low.frame(.02);
  assert.equal(low.bindings,0);
});

test("a failed draw restores paint, callbacks and canvas target", () => {
  const d = drive();
  const fail = () => { throw Error("interrupted"); };
  d.skin.onBeforeRender = fail;
  d.frame(0);
  assert.throws(() => d.frame(.02),/interrupted/);
  assert.equal(d.skin.onBeforeRender,fail);
  assert.equal(d.skin.blending,THREE.NormalBlending);
  d.skin.onBeforeRender = () => {};
  assert.ok(d.frame(.04));
  d.motion.dispose();
  assert.equal(d.released,1);
});

test("one opt-in preference synchronises route and pause controls and respects reduced motion", () => {
  const reduced = {matches:false,addEventListener(type,fn) { this.notify = fn; }};
  const controls = Array.from({length:3},() => ({setAttribute(k,v) {this[k]=v;}}));
  const data = new Map(), storage = () => ({getItem:key=>data.get(key),setItem:(key,value)=>data.set(key,value)});
  const on = motionSetting(controls,reduced,storage);
  assert.equal(on(),false);
  controls[1].onclick();
  assert.ok(on() && controls.every(b => b["aria-pressed"]==="true" && !b.hidden));
  assert.equal(motionSetting([],reduced,storage)(),true);
  reduced.matches = true;
  assert.equal(motionSetting([],reduced,storage)(),false);
  const denied = motionSetting(controls,reduced,()=>{throw Error("blocked");});
  controls[0].onclick();
  assert.equal(denied(),true);
  reduced.notify({matches:true});
  assert.equal(denied(),false);
});
