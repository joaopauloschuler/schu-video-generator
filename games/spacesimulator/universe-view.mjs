import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { createShip } from './yard-ship.mjs';
import { flightCamera } from './yard-camera.mjs';
import { viewport } from './yard-viewport.mjs';
import { bounds } from './yard-spatial.mjs';
import { createSky } from './universe-sky.mjs';
import { crossing, HOME, portraitYaw } from './universe-bearing.mjs';

function seal() {
  const canvas = document.createElement('canvas');
  canvas.width=canvas.height=256;
  const g = canvas.getContext('2d');
  g.translate(128,128);
  g.fillStyle='#14253a';
  g.fillRect(-128,-128,256,256);
  g.lineWidth=6;
  g.strokeStyle='#99c0d4';
  g.beginPath(); g.arc(0,0,118,0,Math.PI*2); g.stroke();
  g.strokeStyle='#6afff7';
  g.beginPath(); g.arc(0,-32,51,0,Math.PI*2); g.stroke();
  g.fillStyle='#6afff7';
  g.fill(new Path2D('M-68 13 29-75 10-30 56-30Z'));
  g.fillStyle='white';
  g.font='bold 48px Arial';
  g.textAlign='center';
  g.fillText('SCHU',0,77);
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  return new THREE.Mesh(new THREE.CircleGeometry(.50,32),new THREE.MeshStandardMaterial({
    map,emissiveMap:map,emissive:0x7e9cab,
  }));
}

function beacon(color) {
  const canvas = document.createElement('canvas');
  canvas.width=canvas.height=64;
  const g = canvas.getContext('2d'), light = g.createRadialGradient(32,32,0,32,32,32);
  light.addColorStop(0,'#fff');
  light.addColorStop(.12,'#fffd');
  light.addColorStop(.28,'#fff4');
  light.addColorStop(1,'#fff0');
  g.fillStyle = light;
  g.fillRect(0,0,64,64);
  return new THREE.Sprite(new THREE.SpriteMaterial({
    map:new THREE.CanvasTexture(canvas),color,depthWrite:false,blending:THREE.AdditiveBlending,
  }));
}

function exterior(scene,ship,renderer) {
  let lighting, system;
  const nameplate = seal(), red = beacon(0xff5440), green = beacon(0x59faff);
  const key = new THREE.DirectionalLight(0xffdfae,4.6);
  const bounce = new THREE.DirectionalLight(0x84baff,2.08);
  const rim = new THREE.DirectionalLight(0x91e7ff,2.9);
  bounce.position.set(.8,.41,1);
  rim.position.set(-.35,-.12,-1);
  key.castShadow = true;
  key.shadow.autoUpdate = false;
  key.shadow.mapSize.set(1024,1024);
  key.shadow.bias = -.0004;
  scene.add(key,key.target,bounce,rim,new THREE.HemisphereLight(0xcceaff,0x709bd9,.95));
  const box = new THREE.Box3(), middle = new THREE.Vector3(), attitude = new THREE.Quaternion();
  let blueprint, radius, damage;
  const lamps = [];
  function outfit(bp) {
    blueprint = bp;
    lamps.length=0;
    box.copy(bounds(bp));
    radius = box.getSize(middle).length()*.56;
    Object.assign(key.shadow.camera,{near:radius,far:radius*4,left:-radius,right:radius,top:radius,bottom:-radius});
    key.shadow.normalBias = radius*.0014;
    key.shadow.camera.updateProjectionMatrix();
    ship.object.traverse(node => {
      if (node.isMesh && node.material.isMeshStandardMaterial) node.castShadow=node.receiveShadow=true;
    });
    for (const part of bp.parts) {
      const group = ship.parts.get(part.id);
      const shell = group.children[0];
      if (part.type==='deuterium') {
        const badge = nameplate.clone();
        badge.position.z=.793;
        shell.add(badge);
      }
      if (part.type==='solar' || part.type==='sail') {
        const side = part.at[0]<0 ? -1 : 1;
        const lamp = (side<0 ? red : green).clone();
        lamp.position.set(.773*side,.095,part.type==='solar' ? .76 : .12);
        lamps.push(lamp);
        shell.add(lamp);
      }
    }
    key.shadow.needsUpdate=true;
  }
  return function update(v,input) {
    const f = v.flight;
    ship.update(f,input);
    ship.object.position.setScalar(0);
    if (blueprint!==f.blueprint) outfit(f.blueprint);
    const health = Object.values(f.health).reduce((a,b) => a+b,0);
    if (!attitude.equals(ship.object.quaternion) || health!==damage) {
      key.shadow.needsUpdate = true;
      attitude.copy(ship.object.quaternion);
      damage=health;
      box.getCenter(middle).applyQuaternion(attitude);
      key.target.position.copy(middle);
      key.position.set(-.75,1,-.14).setLength(2.5*radius).add(middle);
    }
    const {here,stream} = crossing(v);
    key.color.setHex(here==='proxima' || here==='ember' ? 0xff9b69 : 0xffdfae);
    rim.intensity = 2.9+stream*3;
    if (here!==system) {
      lighting?.dispose();
      lighting=rigEnvironment(renderer,scene);
      system=here;
    }
    for (const lamp of lamps) lamp.scale.setScalar(.52+.54*Math.sin(f.elapsed*2.6)**18);
  };
}

/** One persistent rig and drawing buffer. All exterior positions in metres,
 * relative to the current flight's grid origin. */
export function createView(canvas,v) {
  const renderer = new THREE.WebGLRenderer({ canvas,antialias:true });
  renderer.shadowMap.enabled=true;
  renderer.shadowMap.type=THREE.PCFShadowMap;
  const sky = createSky(renderer);
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(44,1,.08,4000);
  const ship = createShip(v.flight.blueprint), aim = flightCamera(camera);
  scene.add(ship.object);
  const update = exterior(scene,ship,renderer);
  const manual = new THREE.PerspectiveCamera();
  manual.position.copy(HOME);
  const orbit = new OrbitControls(manual,canvas);
  orbit.enablePan = false;
  orbit.minDistance=.27;
  orbit.maxDistance=5;
  const direction = new THREE.Vector3();
  let lens='orbit', active=true;
  function enable(value) {
    active=value;
    orbit.enabled = active && lens==='orbit';
    canvas.classList.toggle('orbit',orbit.enabled);
  }
  function setLens(next) {
    lens=next;
    enable(active);
  }
  function render(v,near,camera,{ local=false,approach=false,view }={}) {
    sky.draw(v,camera,local,approach,1,view);
    renderer.clearDepth();
    const clear = renderer.autoClear;
    renderer.autoClear=false;
    try { renderer.render(near,camera); }
    finally { renderer.autoClear=clear; }
  }
  return {
    scene,camera,renderer,ship,orbit,sky,canvas,enable,setLens,update,render,
    get lens() { return lens; },
    home() { manual.position.copy(HOME); orbit.update(); setLens('orbit'); },
    zoom(factor) { manual.position.multiplyScalar(1/factor); orbit.update(); },
    resize() { return viewport(renderer); },
    draw(v,width,height,bottom,top) {
      const phone = width<710;
      const floor = Math.max(height*.115,bottom);
      const ceiling = Math.max(top,Math.min(height*.34,floor+height*.11));
      const drift = Math.sin(v.flight.elapsed*.145);
      direction.copy(manual.position).applyAxisAngle(THREE.Object3D.DEFAULT_UP,portraitYaw(width/height));
      if (!matchMedia('(prefers-reduced-motion: reduce)').matches) direction.y += drift*.013*direction.length();
      aim(v.flight,lens,width,height,{
        orbit:direction.multiplyScalar(phone ? .97 : .94),
        top:ceiling, bottom:floor, right:width*(phone ? .02 : .10),
      });
      render(v,scene,camera);
    },
  };
}
