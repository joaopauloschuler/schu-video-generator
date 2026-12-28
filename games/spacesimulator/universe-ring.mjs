import * as THREE from 'three';
import { pulse } from './universe-signal.mjs';
import { rng } from 'vidgen/music-time';

export const STONE=0x25364a, IRON=0x536176, BRASS=0xe6a85e, BONE=0xffe1ad, ICE=0x67ffef;
const circle=Math.PI*2;

/** Instance the relief, tracery and light strips separately so the whole ring can answer a call. */
export function carving() {
  const root=new THREE.Group(), bins=new Map();
  const tile=new THREE.Object3D();
  function add(tint,x,y,z,w,h,d,angle=0,kind='stone',frame) {
    if (!bins.has(kind)) bins.set(kind,[]);
    tile.position.set(x,y,z);
    tile.rotation.set(0,0,angle);
    tile.scale.set(w,h,d);
    tile.updateMatrix();
    const matrix=tile.matrix.clone();
    if (frame) matrix.premultiply(frame);
    bins.get(kind).push([matrix,tint]);
  }
  function finish() {
    let light;
    const color=new THREE.Color();
    for (const [kind,instances] of bins) {
      const geometry=kind==='glass'?new THREE.SphereGeometry(1,12,9):new THREE.BoxGeometry();
      const material=kind==='lamp' ? (light=new THREE.MeshBasicMaterial()) :
        new THREE.MeshStandardMaterial({metalness:kind==='glass'?.35:.18,roughness:kind==='glass'?.2:.57});
      const mesh=new THREE.InstancedMesh(geometry,material,instances.length);
      instances.forEach(([matrix,tint],i)=>{
        mesh.setMatrixAt(i,matrix);
        mesh.setColorAt(i,color.setHex(tint));
      });
      root.add(mesh);
    }
    return {root,light};
  }
  return {add,finish};
}

function relief() {
  const {add,finish}=carving();
  const random=rng(82743), frame=new THREE.Matrix4();
  const count=144, step=circle/count;
  const block=(t,x,y,z,w,h,d,a=0,kind)=>add(t,x,y,z,w,h,d,a,kind,frame);
  for (let i=0;i<count;i++) {
    frame.makeRotationZ(i*step);
    const gap=i>106 && i<116 || i>53 && i<60 || i>77 && i<80;
    if (gap) {
      for (let j=0;j<16;j++) {
        const size=.12+random()**5*1.85;
        block(j%4?IRON:BRASS,90+20*random(),random()*5-2.5,random()*31-15,
          size*2,size,.5*size,random()*circle);
      }
      continue;
    }
    const wound=[106,116,53,60,77,80].includes(i);
    const angle=wound?.27:0;
    block(STONE,100,0,0,6.2,4.52,6.1,angle);
    block(IRON,100,0,2.15,5.5,4.1,3.9,angle);
    block(0x171d32,100,0,4.22,2.8,4.3,.49,angle);
    block(i%5?ICE:BONE,100,0,4.52,.61,4.05,.14,angle,'lamp');
    for (const side of [-1,1]) {
      const x=100+side*2.9;
      block(BRASS,x,0,.6,.73,4.28,6.74,angle);
      block(IRON,100+side*4.33,0,-.7,.44,4.6,2.2,angle);
      block(BONE,x,1.9,.8,.83,.25,7.5,angle);
      block(i%4?BRASS:BONE,x,0,4.1,.74,4.25,.4,angle,'lamp');
    }
    // A comb of mirrored leaves turns its gold edge to the dying sun.
    for (let j=0;j<4;j++) {
      const size=1.3+random()*2.7;
      block(j%2?0xffbe74:0xc78255,95-size*.5,j-1.5,-.4,size,.76,7.3,angle);
      block(j%3?IRON:BRASS,102.05,j-1.5,4.3,.92,.58,size,angle);
    }
    if (i%3===0) {
      block(BRASS,100,0,1.4,10.5,1,8.7);
      block(STONE,100,0,1.55,7.6,2,9.6);
      block(ICE,100,0,6.46,3.45,.55,.3,0,'lamp');
    }
    if (i%12===0) {
      // Sealed gardens suspended beyond the rim at the ends of paired spires.
      block(STONE,107,0,.65,14,2.7,5);
      block(BRASS,110,0,3.5,15,.47,.68);
      for (const s of [-1,1]) {
        block(IRON,109,s*4,1.6,14,1.5,4,-s*.42);
        block(BRASS,110,s*4,4,16,.43,1,-s*.42);
        block(BONE,114,s*1.9,1.7,3,.66,4.6,s*.73);
      }
      block(0x0c1f35,110,0,3.33,7,7,1.5,Math.PI/4);
      block(0x268a90,110,0,4,3.42,3.42,3,0,'glass');
      block(ICE,110,0,5.34,6.18,.28,3.7,0,'lamp');
      for (let j=0;j<10;j++) {
        block(j%2?BONE:ICE,110+3.9*Math.cos(j*circle/10),3.9*Math.sin(j*circle/10),4.33,
          .55,.55,.74,0,'lamp');
      }
    }
    if (!wound && i%18>2) {
      block(BRASS,86,0,0,.67,3.87,.99);
      block(BONE,84.8,0,0,.23,3.8,.45,0,'lamp');
      if (i%3===0) block(BRASS,91,0,0,10,.54,.6);
    }
  }
  return finish();
}

/** Star and ring share the celestial depth buffer. Broken arcs pass both behind and in front. */
export function meridian(scene,flare) {
  const {root,light}=relief();
  root.name='The Meridian';
  const frame=new THREE.Group();
  const sun=new THREE.PointLight(0xffa46b,5,0,0);
  const fill=new THREE.DirectionalLight(0xabbfff,1.83);
  fill.position.set(-1,1,1.6);
  fill.target=frame;
  const beacon=new THREE.Sprite(new THREE.SpriteMaterial({
    map:flare(),color:ICE,depthWrite:false,blending:THREE.AdditiveBlending,
  }));
  beacon.position.set(55,-95.26,8);
  beacon.renderOrder=4;
  root.add(beacon);
  frame.add(root,sun,fill);
  scene.add(frame);
  const toward=new THREE.Vector3();
  return {frame,draw(direction,radius,time,progress) {
    frame.position.copy(direction).multiplyScalar(36000);
    frame.scale.setScalar(radius*36000/100);
    frame.lookAt(toward);
    root.rotation.set(-1.29,0,.29,'ZXY');
    const strength=pulse(time);
    light.color.setScalar(.84+.32*strength+.16*progress);
    beacon.scale.setScalar(25+18*strength);
  }};
}
