import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { bounds } from './yard-spatial.mjs';
import { BRASS, BONE, ICE, IRON, STONE, carving } from './universe-ring.mjs';
import { DOCKED, SHUTTERS, pulse } from './universe-signal.mjs';
import { aperture, LANE, SPAN, shadow } from './universe-approach.mjs';

const night=0x111d31, blue=0x267ea3, sun=0xff712a;
const sides=[-1,1], berth=-DOCKED*SPAN;
const lamp=add=>(...args)=>add(...args,'lamp');

function colonnade(add) {
  const lit=lamp(add), random=rng(991);
  for (let i=0;i<54;i++) {
    const z=12-i*4;
    add(STONE,0,-3,z,21,1,3.92);
    for (const s of sides) {
      add(IRON,s*7,-2.42,z,5.5,.32,3.79);
      add(BRASS,s*4,-2.45,z,.22,.43,4.06);
      add(night,s*9.8,-2.2,z,.9,1.08,4.01);
      lit(ICE,s*9.8,-1.64,z,.21,.08,3.91,0);
      lit(BONE,s*6.92,-2.24,z,3.86,.03,.18,0);
      if (i%3===1) {
        const height=6+random()**2*27, x=s*(21+random()*9);
        add(STONE,x,-5,z,5,height+13,6,-s*.15);
        add(BRASS,x+.4*s,-3,z,1,height+11,6.5,-s*.15);
        lit(ICE,x+s*.94,-3,z,.28,height+6,6.62,-s*.15);
        add(IRON,x-3*s,-6,z,2.65,height*.69,5.2,.13*s);
      }
      for (let j=0;j<4;j++) {
        const x=s*(.41+.91*j);
        add(j%2?STONE:night,x,-2.4,z,.81,.27,3.73);
        if (i%2===0) lit(blue,x,-2.25,z-.4*j,.43,.04,.34,0);
      }
    }
  }
  for (let index=0;index<SHUTTERS;index++) {
    const z=-SPAN*(index+1);
    for (const s of sides) {
      const x=s*11;
      add(STONE,x,2,z,2.8,13,4.8);
      add(BRASS,x,2,z,2.2,13.33,5);
      add(STONE,x,2,z,1.8,13.5,5.18);
      lit(BONE,x,1,z+2.64,.16,7,.08,0);
      for (let i=0;i<3;i++) {
        add(IRON,x+s*(2.1+1.65*i),3-i,z,1.37,18-i*4,3.4,.19*s);
        lit(sun,x+s*(2.1+1.65*i),3-i,z+1.74,.13,18-i*4,.17,.19*s);
      }
      for (let i=0;i<=index;i++) lit(ICE,x+(i-index/2)*.48,6.3,z+2.66,.26,1.6,.17,0);
    }
    add(STONE,0,5,z,22,.7,1.61);
    add(BRASS,0,5.04,z,22,.23,1.87);
  }
}

function shutter(gap) {
  const {add,finish}=carving(), lit=lamp(add);
  for (const s of sides) {
    const x=gap*s;
    add(BRASS,x+.32*s,1.12,0,.68,6.9,1.08);
    lit(ICE,x+.32*s,1.12,0,.23,6.6,1.17,0);
    for (let i=0;i<9;i++) {
      const edge=x+(1.46+i*1.52)*s;
      add(STONE,edge,1.1,0,1.49,6.88,.59);
      add(IRON,edge,1.15,.14,1.2,6.07,.54);
      add(night,edge,1.15,.2,.93,5.96,.56);
      for (let j=0;j<4;j++) lit(sun,edge,3.24-j*1.36,.52,.64,.14,.1,-.76*s);
    }
    lit(ICE,s*(gap-.75),4.12,0,1.78,.16,.31,.32*s);
    lit(ICE,s*(gap-.75),-2.14,0,1.78,.16,.31,-.22*s);
  }
  const result=finish();
  const shade=new THREE.Mesh(new THREE.PlaneGeometry(gap*2,SPAN),new THREE.MeshBasicMaterial({
    color:ICE,transparent:true,opacity:.29,depthWrite:false,blending:THREE.AdditiveBlending,
  }));
  shade.position.set(0,-2.11,SPAN*.5);
  shade.rotation.x=-Math.PI/2;
  result.root.add(shade);
  return result;
}

function chamber(add) {
  const lit=lamp(add), random=rng(3352);
  const z=berth-3.8;
  // Stacked windows look into deep, lit conservatories on both sides of the lock.
  for (const s of sides) {
    const x=s*8;
    for (const y of [0,6,12]) {
      add(night,x,y,z-4,8.8,6,1);
      add(IRON,x,y+2.8,z,9,.52,8);
      add(0x245553,x,y-2.83,z-1,9,.43,5.5);
      lit(blue,x,y,z-3.4,7.7,5,.22,0);
      lit(BONE,x,y+2.32,z,8,.3,1.3,0);
      for (let i=0;i<16;i++) {
        const px=x-3+random()*6,pz=z+random()*2-1.3,h=1+random()*2;
        add(0x635241,px,y-2+h*.33,pz,.14,h,.14);
        add(i%4?0x399985:0xb19c48,px,y-2+h,pz,.48,.91,.5,0,'glass');
        lit(ICE,px,y-2,pz,.1,.13,.12,0);
      }
      for (let j=-4;j<=4;j+=2) add(BRASS,x+j,y,z+1.88,.14,6,.33,.13*s);
    }
    add(STONE,x+4.44*s,6,z,2.1,24,7,.02*s);
    add(BRASS,x+4.44*s,6,z,1.6,20,7.12,.02*s);
    add(night,s*2.27,6,z,4.58,25,3.25);
    for (let j=0;j<6;j++) {
      const r=2.32+.32*j;
      for (const t of sides) {
        add(j%2?IRON:BRASS,s*r*.5,t*r*.5,z+1.66,.28,1.41*r,.18,.785*s*t);
        if (!j) lit(ICE,s*r*.5,t*r*.5,z+1.8,.11,1.41*r,.14,.785*s*t);
      }
    }
    lit(ICE,s*.5,0,z+1.7,.11,1.36,.18,0);
    add(IRON,s*1.3,-1.71,berth,.4,1.9,4,-s*.34);
    lit(ICE,s*1.56,-.83,berth,.21,.23,4,0);
    for (let i=0;i<12;i++) {
      add(BRASS,s*(.51+.27*i),7.5,z+1.73,.19,4+3.2*Math.cos(i*.48),.4);
    }
  }
}

/** Move the approach rails around the real, floating-origin flagship. */
export function outerDock(app) {
  const box=bounds(app.v.flight.blueprint), center=box.getCenter(new THREE.Vector3());
  const radius=box.getSize(new THREE.Vector3()).length()*.5;
  const c=app.v.contact, gap=aperture(c);
  const art=carving();
  colonnade(art.add);
  chamber(art.add);
  const {root,light}=art.finish();
  const gates=Array.from({length:SHUTTERS},()=>shutter(1+LANE*gap));
  const hot=new THREE.Color(sun);
  const field=new THREE.PointLight(ICE,4,9*radius,0);
  const camera=new THREE.PerspectiveCamera(56,1,.12*radius,300*radius);
  root.scale.setScalar(radius);
  root.add(...gates.map(g=>g.root),field);
  app.view.scene.add(root);
  return {
    draw(run,width,height,top,bottom) {
      const docked=c.gate===DOCKED, time=app.v.flight.elapsed;
      root.position.set(-LANE*run.x,0,SPAN*run.progress).multiplyScalar(radius).add(center);
      gates.forEach(({root,light},index)=>{
        root.position.set(LANE*shadow(index,run.progress),0,-SPAN*(index+1));
        root.visible=run.progress<index+1.045;
        light.color.setScalar(index===c.gate?.93+.22*Math.sin(5*time):.32);
      });
      light.color.setScalar(docked ? .75+.94*pulse(time) : .78+.22*Math.cos(2.4*time));
      field.position.set(run.x*LANE,1.4,-SPAN*run.progress-1.4);
      field.color.setHex(ICE).lerp(hot,run.heat);
      const aspect=width/height, narrow=Math.max(0,1-aspect);
      camera.fov=54+narrow*51;
      const end=THREE.MathUtils.smoothstep(run.progress,3.45,4);
      camera.position.set(2.15*end,2.12-.97*end,7-2.28*end).multiplyScalar(radius).add(center);
      camera.rotation.set(-.165+.025*end,.32*end,-run.speed*.017,'YXZ');
      camera.setViewOffset(width,height,0,(bottom-top)/2,width,height);
      app.render(app.view.scene,camera,{approach:true});
    },
    dispose() {
      root.removeFromParent();
      root.traverse(object=>{
        if (object.isInstancedMesh) object.dispose();
        object.geometry?.dispose();
        object.material?.dispose();
      });
    },
  };
}
