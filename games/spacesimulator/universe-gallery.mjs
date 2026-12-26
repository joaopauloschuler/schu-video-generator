import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { carving, BRASS, BONE, ICE, IRON, STONE } from './universe-ring.mjs';
import { pulse } from './universe-signal.mjs';
import { MACHINES } from './universe-vault.mjs';
import { gear, orrery } from './universe-orrery.mjs';

const dark=0x0f1d30, blue=0x347a99, warm=0xff7946;
const sides=[-1,1];
const tau=Math.PI*2;

function gallery(add,i) {
  const random=rng(321+i);
  for (let j=0;j<12;j++) {
    const z=-3.5-j;
    add(dark,0,-.52,z,6.38,.8,1.01);
    for (const s of sides) {
      add(j%2?STONE:0x293f50,s*.53,-.09,z,1.03,.18,.98);
      add(BRASS,s*1.093,-.09,z,.066,.18,.99);
      for (let k=0;k<4;k++) {
        add(k%2?IRON:STONE,s*(1.36+k*.45),-.13,z,.42,.248,.95);
      }
      add(dark,s*2.98,.12,z,.31,.39,1);
      add(IRON,s*3,.89,z,.09,.13,1);
      add(ICE,s*2.96,.94,z,.14,.025,.99,0,'lamp');
      if (j%2) {
        add(BRASS,s*3,.55,z,.19,1.02,.19,-s*.09);
        add(BONE,s*2.95,1.07,z,.12,.12,.12,.785,'lamp');
      }
      if (j%4===1) {
        add(STONE,s*3.95,-4,z,1.3,16,1.16,s*.082);
        add(BRASS,s*4.08,-3,z,.35,17,1.34,s*.082);
        for (let k=0;k<3;k++) {
          const h=6.5+random()*9;
          add(k%2?IRON:STONE,s*(4.99+k*.62),-.2,z,.48,h,1,-s*.16);
        }
        add(ICE,s*3.72,1,z,.13,4.2,1.39,s*.082,'lamp');
      }
    }
  }
  // Enamel lintels frame the windows. One quadrant has sheared off its
  // mount, leaving short broken ribs and exposed gold foil.
  for (let j=0;j<4;j++) for (const s of sides) {
    const x=s*(6.3+.65*j);
    const z=-9-3.9*j;
    const broken=i===0 && s===1 || i===3 && s===-1;
    add(BRASS,x,-1,z,.89,26,1.96,s*.04);
    add(STONE,x,-3,z,.62,29,2.38,s*.04);
    add(BONE,x,4,z,.08,13,2.45,s*.04,'lamp');
    for (let k=0;k<4;k++) {
      const y=12+.62*k+j*.7;
      add(k%2?IRON:BRASS,x*.55,broken?y+3:y,z,broken?4.3:10,.41,1.44,-s*(broken?1.1:.67));
    }
    if (broken) for (let k=0;k<6;k++) {
      add(k%2?BRASS:IRON,x+random()*2,7+random()*6,z+random(),.3,.79*random(),.13,random()*tau);
    }
  }
  add(STONE,0,.35,-14.78,6.4,.99,.61);
  add(BRASS,0,.82,-14.78,6.48,.16,.68);
  add(BONE,0,.91,-14.78,6.12,.033,.23,0,'lamp');
  if (i===3) {
    add(STONE,0,1,-17,13,29,1.3);
    for (const s of sides) {
      add(IRON,s*1.82,2,-16,3.59,6,.61);
      for (let j=0;j<6;j++) for (const t of sides) {
        const r=2+.34*j;
        add(j===0?ICE:j%2?BRASS:dark,s*r/2,2+t*r/2,-15.5,.273,1.4*r,.22,.785*s*t,j===0?'lamp':'stone');
      }
    }
  }
}

// The outer shells are hollow between the decks. Looking through the bronze
// ribs reveals tiered streets, glass orchards and rows of answering windows.
function garden(add,lit,x,y,z,seed) {
  const random=rng(seed);
  add(STONE,x,y,z-1.8,6.4,7,3.6);
  add(IRON,x,y,z-2,6.4,6.4,3.6,.785);
  add(dark,x,y,z,5.6,6,.44);
  add(0x216776,x,y+3.42,z-1,3.31,2.2,2.84,0,'glass');
  for (const side of sides) {
    add(BRASS,x+side*3.36,y,z,.3,13,1.43,side*.067);
    add(IRON,x+side*3.92,y-5.58,z,.62,4.45,1,side*.23);
    add(ICE,x+side*3.36,y,z+.75,.08,12,.12,side*.067,'lamp');
    for (const t of sides) {
      add(BRASS,x+side*1.98,y+t*4.33,z,.46,5.62,.63,side*t*.785);
    }
  }
  for (let j=0;j<6;j++) {
    const h=y+j-2.73;
    add(IRON,x,h,z+.28,6.4,.14,.63);
    for (let k=-5;k<=5;k++) {
      if (random()<.19) continue;
      lit(random()>.32?BONE:ICE,x+.49*k,h+.42,z+.31,.29,.48,.14,0,'lamp');
    }
  }
  for (let j=0;j<22;j++) {
    const px=x-2.65+random()*5.3, h=y+3.04+random()*1.47;
    add(j%4?0x62be96:0xcab268,px,h,z+.65+random()*.64,.24,.72,.22,.34-random()*.68,'glass');
    lit(ICE,px,h-.36,z+1.5,.06,.3,.08,0,'lamp');
  }
  add(BRASS,x,y+2.96,z+.8,6.3,.36,2.83);
  add(STONE,x,y+14,z-1,1.43,18,1.7);
  add(BRASS,x,y-10,z-1,.41,9,.41);
}

function vault(scene) {
  const shell=carving(),lights=carving();
  const random=rng(875);
  shell.add(STONE,0,-.59,0,6,1.17,6);
  for (let i=0;i<36;i++) {
    const matrix=new THREE.Matrix4().makeRotationY(tau*i/36);
    const block=(...p)=>shell.add(...p,matrix);
    block(BRASS,0,.005,2.61,.443,.016,.08,0,'stone');
    block(i%3?blue:BONE,0,.005,2.37,.21,.017,.08,0,'lamp');
    block(STONE,0,-20,-12,2.13,21,2.32,0,'stone');
    block(ICE,0,-19,-10.7,.22,15,.42,0,'lamp');
    const r=31+random()*18;
    if (i>2 && i<34 && i%9) {
      block(dark,0,0,-r,7,73,4,.05,'stone');
      for (let j=0;j<4;j++) {
        block(j%2?IRON:BRASS,-3+j*2,0,-r+2.2,.61,random()*33+28,.6,.05,'stone');
        block(j%2?warm:ICE,-3+j*2,0,-r+2.6,.16,random()*23+8,.2,.05,'lamp');
      }
    }
  }
  for (const [i,yaw] of [...MACHINES.map(m=>m.yaw),Math.PI].entries()) {
    const matrix=new THREE.Matrix4().makeRotationY(yaw);
    const relative=art=>(tint,x,y,z,w,h,d,a=0,kind='stone')=>art.add(tint,x,y,z,w,h,d,a,kind,matrix);
    const add=relative(shell),lit=relative(lights);
    gallery(add,i);
    if (i!==2) garden(add,lit,0,2,-32,134+i);
    for (const s of sides) {
      garden(add,lit,s*10.8,s*2+3,-26,318+i);
      garden(add,lit,s*9,s*2-10,-18,796+i);
    }
  }
  const windows=lights.finish();
  scene.add(shell.finish().root,windows.root);
  const wheels=[gear(96,12),gear(80,9,true),gear(128,16,true)];
  wheels.forEach(({root},i)=>{
    scene.add(root);
    root.rotation.x=Math.PI/2;
    root.position.y=[-7,-4,18][i];
  });
  return (t,a)=>{
    windows.light.color.setScalar(a.stage?.58+1.68*pulse(t):.008);
    wheels.forEach(({root},i)=>root.rotation.z=t*(i===1?-.085:.046));
  };
}

export function galleryView(app) {
  const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(65,1,.042,155);
  scene.fog=new THREE.FogExp2(0x183756,.019);
  const light=new THREE.DirectionalLight(0xffab66,3.12);
  light.position.set(.26,.36,-1);
  const bounce=new THREE.DirectionalLight(0x90baff,1.26);
  bounce.position.set(-.77,.42,1);
  const well=new THREE.PointLight(ICE,350,27),eye=new THREE.PointLight(0xa6e5ff,18,9);
  well.position.set(0,6.2,0);
  scene.add(light,bounce,well,eye,new THREE.HemisphereLight(0xc1d7ff,0x416cb3,1.48));
  const animate=vault(scene);
  const machines=MACHINES.map((m,i)=>orrery(scene,m,i));
  const random=rng(527),points=[];
  for (let i=0;i<1700;i++) points.push((random()-.5)*44,(random()-.5)*26,(random()-.5)*44);
  const dust=new THREE.Points(new THREE.BufferGeometry().setAttribute('position',new THREE.Float32BufferAttribute(points,3)),
    new THREE.PointsMaterial({color:BONE,size:.034,blending:THREE.AdditiveBlending,depthWrite:false,transparent:true,opacity:.64}));
  scene.add(dust);
  let last;
  return {
    draw(width,height,top,bottom) {
      const {archive:a,flight}=app.v,t=flight.elapsed;
      const dt=last===undefined?10:Math.max(0,t-last);
      last=t;
      camera.fov=Math.max(67,THREE.MathUtils.radToDeg(2*Math.atan(.51*height/width)));
      camera.position.set(a.x,1.72,a.z);
      camera.rotation.set(a.pitch,a.yaw,0,'YXZ');
      camera.setViewOffset(width,height,0,(bottom-top)/2,width,height);
      eye.position.copy(camera.position);
      eye.position.y=2.9;
      animate(t,a);
      dust.rotation.y=t*.018;
      dust.position.y=Math.sin(t*.18);
      for (const update of machines) update(a,t,dt);
      app.render(scene,camera,{approach:true});
    },
    dispose() {
      scene.traverse(obj=>{
        if (obj.isInstancedMesh) obj.dispose();
        obj.geometry?.dispose();
        obj.material?.map?.dispose();
        obj.material?.dispose();
      });
    },
  };
}
