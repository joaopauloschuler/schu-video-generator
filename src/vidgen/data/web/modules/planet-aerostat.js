import * as THREE from "three";
import {rigEnvironment} from "vidgen/space-craft";
import {surfaceMaterial} from "./surface-maps.js";
import {plane} from "vidgen/space-plane";
import {bake,light,part,rod,span} from "vidgen/space-fittings";
import {tangentFrame} from "vidgen/planet-surface";
import {clamp,rng,smoothstep} from "vidgen/music-time";

const vec = v => new THREE.Vector3(...v);
const {sin,cos,PI} = Math;

/** Create a drifting laboratory. The origin is the sailplane's berth. */
export function createAerostat() {
  const base = new THREE.Group();
  const paint = color => surfaceMaterial("lacquer",{color,roughness:.61,metalness:.18});
  const steel = paint(0x405069),white = paint(0xf2e8d9),gold = paint(0xec6527);
  const mint = light(0x61fff1),amber = light(0xffd883);
  const box = (material,w,h,d,x,y,z)=>part(base,new THREE.BoxGeometry(w,h,d),material,x,y,z);
  rod(base,steel,21,2,0,-2,0);
  rod(base,white,20,.18,0,-1,0);
  for (const r of [9,19]) {
    part(base,new THREE.TorusGeometry(r,.38,6,64),mint,0,-.88,0).rotation.x = PI/2;
  }
  box(steel,16,4,46,0,-4,24);
  for (const sign of [-1,1]) {
    for (let i=0;i<11;i++) box(amber,.55,.3,1,sign*5,-.85,i*3-14);
    for (const z of [4,45]) {
      const x = sign*40;
      span(rod(base,steel,1.3,1),new THREE.Vector3(0,-4,z),new THREE.Vector3(x,4,z));
      rod(base,steel,4.4,14,x,2,z);
      rod(base,mint,4.6,.7,x,-4,z);
      part(base,new THREE.SphereGeometry(12,24,16),white,x,22,z).scale.set(1,1.52,1);
      rod(base,gold,12.1,3.4,x,22,z);
      rod(base,amber,.65,2,x,40,z);
    }
    for (let i=0;i<4;i++) {
      box(steel,18,.65,5,sign*20,2,18+6*i);
      box(mint,.32,.76,5,sign*20,2,18+6*i);
    }
  }
  for (const y of [1,8,15]) {
    rod(base,white,14,6,0,y,43);
    rod(base,steel,14.3,2,0,y+1,43);
    for (let i=0;i<24;i++) {
      const a = i*PI/12;
      box(amber,2,.85,.3,14.3*sin(a),y+1,43+14.3*cos(a)).rotation.y = a;
    }
  }
  part(base,new THREE.SphereGeometry(10,24,16),white,0,17,43);
  rod(base,steel,.45,17,0,32,43);
  rod(base,mint,1,2,0,41,43);
  bake(base);
  return base;
}

function streamers(scene) {
  const random = rng(895);
  const dust = Array.from({length:155},()=>[random()*126-63, random()*100-50, random()*170]);
  const geometry = new THREE.BufferGeometry();
  const points = new THREE.BufferAttribute(new Float32Array(dust.length*6),3);
  geometry.setAttribute("position",points);
  const lines = new THREE.LineSegments(geometry,new THREE.LineBasicMaterial({
    color:0xffefd8,transparent:true,depthWrite:false,opacity:.22,
  }));
  lines.frustumCulled = false;
  scene.add(lines);
  return (s,heading) => {
    lines.visible = s.rate === 1 && s.speed>10;
    lines.rotation.y = heading;
    dust.forEach(([x,y,z],i)=>{
      const d = THREE.MathUtils.euclideanModulo(z-s.travel,170)-52;
      points.setXYZ(i*2,x,y,d);
      points.setXYZ(i*2+1,x+s.air.gust*.12,y-s.climbMS*.026,d-s.speed*.024);
    });
    points.needsUpdate = true;
  };
}

/** Stage the sailplane and the moving berth relative to the pilot's local horizon. */
export function sailplaneView(world) {
  const scene = new THREE.Scene();
  const planeModel = plane("scout",{seed:17,scheme:"plain",engines:false,accent:0xeb4718,
    cockpit:{style:"panes",panes:2,width:38,at:.22},registration:"SCHU 04"});
  const lab = createAerostat(), streams = streamers(scene);
  const sun = new THREE.DirectionalLight(0xffe0bd,2.6);
  const sky = new THREE.HemisphereLight(0xd6e6ff,world.hue,1.7);
  scene.add(sun,sky,planeModel.object,lab);
  scene.fog = new THREE.FogExp2(world.hue,.00051);
  function update(s,camera,lens,reduced) {
    const {east,south} = tangentFrame(s.up);
    const heading = f => Math.atan2(vec(f).dot(vec(east)),vec(f).dot(vec(south)));
    const yaw = heading(s.forward);
    const delta = vec(s.platform.up).sub(vec(s.up)).multiplyScalar(world.radius);
    lab.position.set(delta.dot(vec(east)),delta.dot(vec(s.up))-s.air.altitude,delta.dot(vec(south)));
    lab.visible = lab.position.length()<3800;
    lab.rotation.y = heading(s.platform.forward);
    const docked = s.mode === "docked";
    const pitch = clamp(s.climbMS*.003,-.24,.24);
    const buffet = reduced || docked ? 0 : s.air.gust;
    planeModel.object.rotation.set(-pitch+.015*buffet,yaw,s.bank,"YXZ");
    planeModel.update(s.elapsed,{gear:smoothstep(52,5,lab.position.length()),
      controls:{elevon:-pitch*67,roll:14*s.bank}});
    streams(s,yaw);

    const enter = 1-smoothstep(.57,1,s.progress);
    const orbit = lens.yaw*(1-enter)+(docked ? .62 : 0);
    const tilt = clamp(.22+lens.pitch*(1-enter)+(docked ? .15 : 0)-pitch*.58+enter*1.35,-.79,1.55);
    const range = (docked ? 49 : 30)*Math.max(1,1.08/camera.aspect)*(1+enter*5+45*enter**6)/lens.zoom;
    const angle = yaw+orbit;
    camera.position.set(-sin(angle)*cos(tilt),sin(tilt),-cos(angle)*cos(tilt)).multiplyScalar(range);
    camera.lookAt(0,range*(docked ? .08 : .158)*(1-enter),0);
    camera.rotateZ(.008*buffet-.066*s.bank);
    camera.updateMatrixWorld();
    sun.position.set(.72,.44,s.site.lat>0 ? .69 : -.69);
  }
  function draw(renderer,camera,flash,depth) {
    sky.intensity = 1.79-.82*clamp(depth)+flash*2;
    sun.intensity = 2.75-2*clamp(depth);
    rigEnvironment(renderer,scene);
    renderer.clearDepth();
    renderer.render(scene,camera);
  }
  return {draw,update};
}
