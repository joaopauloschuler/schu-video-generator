import * as THREE from 'three';
import { carving } from './universe-ring.mjs';
import { both,steel,ink,white,blue,gold,cyan,amber,lamp,red } from './universe-cabin-art.mjs';
import { SPOKES,AXLE,ANCHOR } from './universe-ports.mjs';

const tau=Math.PI*2;
const spokeAngle=slot=>tau*slot/SPOKES;
const anchorAngle=slot=>tau*(slot-ANCHOR)/4;

/** Mounting point on the fixed underside of the station, in local Y-up coordinates. */
export function stationAnchor(slot) {
  const a=anchorAngle(slot);
  return new THREE.Vector3(27*Math.cos(a),-48,-27*Math.sin(a));
}

// Build in the wheel's XY plane. Only the rim and its modules turn.
function assembly(far) {
  const {add,finish}=carving(),frame=new THREE.Matrix4();
  function plate(tint,x,y,z,w,h,d,angle=0,kind) {
    add(tint,x,y,z,w,h,d,angle,kind,frame);
  }
  const light=(...args)=>plate(...args,0,'lamp');
  function polar(angle) { frame.makeRotationZ(angle); }
  function bake() {
    const {root}=finish();
    if (far) root.traverse(mesh=>{
      if (!mesh.material?.isMeshStandardMaterial) return;
      mesh.material.dispose();
      mesh.material=new THREE.MeshBasicMaterial();
    });
    return root;
  }
  return {plate,light,polar,bake,far};
}

function spine({plate,light,polar,far},lift) {
  plate(ink,0,0,2,16,16,74);
  for (let i=0;i<24;i++) {
    polar(i*tau/24);
    plate(i%3?steel:white,10,0,1,3,2.96,64);
    for (const side of both) {
      plate(blue,12,0,side*20,7,4.2,11);
      plate(i%4?white:gold,13,0,side*26,9,4.58,3);
      light(cyan,15.57,0,side*21,1,3,1.6);
      if (!far) plate(white,13,0,side*15,6,4.27,1.3);
    }
    plate(i%3?white:gold,8,0,34,4,2.6,8);
    if (!(i%4)) {
      plate(steel,8,0,42,1,1,14);
      light(red,8,0,49,1.6,1.6,2);
    }
  }
  polar(0);
  plate(0x1b777f,0,0,37,7.8,7.8,4,0,'glass');
  if (!lift) return;
  polar(anchorAngle(lift.slot));
  plate(ink,13,0,-32,32,11,8);
  for (const s of both) {
    plate(gold,14,s*5,-31,30,1,6);
    light(lift.online?cyan:amber,17,s*5.6,-31,15,.67,1.4);
    plate(white,27,s*6,-37,13,3,12+9*lift.progress);
  }
  plate(blue,27,0,-38,12,10,17);
  light(lift.online?cyan:amber,27,0,-47,13,11,2);
}

function rim({plate,light,polar,far},core) {
  const n=far?64:128,step=tau/n,sector=n/SPOKES;
  for (let i=0;i<n;i++) {
    // The yard grows eight balanced sections from the truss at the same rate.
    const phase=(i%sector)/sector;
    polar(i*step);
    const w=step*100;
    if (phase>core.progress) {
      if (phase<core.progress+2/sector) {
        plate(gold,100,0,0,2,w*1.04,2);
        light(amber,100,0,2,1.8,w*.6,1.5);
      }
      continue;
    }
    plate(ink,100,0,0,9,w*1.03,11.5);
    for (const side of both) {
      plate(phase===0?gold:white,100,0,side*5,10,w*.94,3.3);
      plate(phase===.5?gold:blue,99,0,side*6.7,5.2,w*.98,.75);
      light(i%5?cyan:lamp,99,0,side*7.15,1.4,w*.8,.38);
      if (!far) {
        plate(steel,94,0,side*4,1,w,1);
        plate(white,105.2,0,side*3,1.1,w*.96,.8);
      }
    }
    light(i%7?lamp:amber,104.8,0,0,.5,w*.73,1.3);
    if (phase===0) {
      plate(blue,99,0,0,15,10,18);
      plate(gold,101,0,0,14,5,20);
      light(core.online?cyan:amber,108,0,0,2,5,12);
    }
  }
  for (let i=0;i<SPOKES;i++) {
    polar(spokeAngle(i));
    for (const s of both) {
      plate(steel,55,s*2.4,0,84,1.4,2.8);
      if (!far) for (let k=0;k<12;k++) {
        plate(k%3?white:gold,19+6.4*k,0,s*.92,8,.63,.61,k%2?.62:-.62);
      }
    }
    plate(blue,17,0,0,12,9,12);
    light(cyan,20,0,6,3,6,1);
    plate(white,80,0,0,14,7,5);
  }
}

function outfit({plate,light,polar,far},job,preview) {
  const {type,slot,progress}=job;
  polar(spokeAngle(slot));
  const trim=preview?amber:job.online?cyan:gold;
  plate(preview?gold:blue,21+36*progress,0,0,72*progress+7,8,8);
  for (const side of both) {
    light(trim,21+36*progress,0,side*4,72*progress+5,1.64,.6);
  }
  if (type==='habitat') {
    for (const side of both) for (let i=0;i<4*progress;i++) {
      const x=36+i*15,y=side*(9+i*1.3);
      plate(ink,x,y,0,13,14,14);
      for (const face of both) {
        plate(white,x,y,face*6,14,15,3);
        light(i%2?trim:lamp,x,y,face*7.65,10,1.3,.51);
      }
      plate(0x198987,x,y,6,5.4,5.5,5.1,0,'glass');
      if (!far) for (let j=-1;j<=1;j++) light(lamp,x+3*j,y+side*7,0,1.9,.6,5);
    }
  } else if (type==='dock') {
    for (const side of both) {
      plate(gold,102+12*progress,side*12,0,30*progress+2,4,10);
      light(trim,101+12*progress,side*12,5.2,29*progress+1,1.9,.7);
      for (let i=0;i<6*progress;i++) {
        plate(i%3?white:gold,44+i*9,side*8,0,7,10,11);
      }
    }
  } else {
    for (const side of both) {
      plate(gold,64,side*13,0,1+59*progress,1.4,2);
      for (let i=0;i<7*progress;i++) {
        const x=39+i*8;
        plate(steel,x,side*14,0,7.94,19,2);
        for (const face of both) {
          plate(i%2?0x325197:0x2d4389,x,side*14,face,7.5,18.4,.72);
          if (!far) light(i%3?blue:trim,x,side*14,1.46,.48,18,.31);
        }
      }
    }
  }
}

/** Radius 100, spin axis +Y. A model owns its resources and represents a single calendar snapshot. */
export function stationModel(port,{preview,far=false}={}) {
  const object=new THREE.Group(),body=new THREE.Group();
  object.add(body);
  body.rotation.x=-Math.PI/2;
  const wheel=assembly(far),fixed=assembly(far);
  const ghost=preview && {...preview,progress:1,online:true};
  const core=port.core??(ghost?.type==='core'?ghost:null);
  const lift=port.elevator??(ghost?.type==='elevator'?ghost:null);
  if (core) {
    spine(fixed,lift);
    rim(wheel,core);
    for (const job of port.modules) if (job.slot<SPOKES) outfit(wheel,job);
    if (ghost && ghost.slot<SPOKES) outfit(wheel,ghost,true);
  }
  const rotor=wheel.bake();
  body.add(fixed.bake(),rotor);
  return {
    object,rotor,
    turn(seconds) { rotor.rotation.z=core?.online?seconds*.085:0; },
    marker(slot,point) {
      if (slot===AXLE) return object.localToWorld(point.set(0,0,0));
      if (slot>=ANCHOR) return object.localToWorld(point.copy(stationAnchor(slot)));
      const a=spokeAngle(slot);
      return rotor.localToWorld(point.set(Math.cos(a)*77,Math.sin(a)*77,0));
    },
    dispose() {
      object.removeFromParent();
      body.traverse(obj=>{
        if (obj.isInstancedMesh) obj.dispose();
        obj.geometry?.dispose();
        obj.material?.dispose();
      });
    },
  };
}
