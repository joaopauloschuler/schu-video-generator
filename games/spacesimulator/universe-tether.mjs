import * as THREE from 'three';
import { both,steel,white,ink,gold,blue,amber,cyan,lamp } from './universe-cabin-art.mjs';
import { stationModel } from './universe-station.mjs';
import { carving } from './universe-ring.mjs';
import { TERMINAL,climberPosition } from './universe-elevator.mjs';

// The west entrance of the permanent hub leaves the south concourse clear.
export function elevatorGate(art,job) {
  const {x,z}=TERMINAL,{box,drum,beacon}=art,accent=job.online?cyan:amber;
  for (const [tint,y,r,h] of [[steel,.34,2.35,.66],[gold,.7,2.27,.13],[ink,.81,2.16,.1]]) drum(tint,x,y,z,r,h);
  for (const s of both) {
    box(blue,x,3,z+s*1.91,4,5.7,.58);
    box(white,x-2,2.7,z+s*1.91,.43,5.1,.75);
    box(accent,x-2.24,2.6,z+s*1.91,.08,3.9,.23);
    for (let j=0;j<4;j++) box(gold,x-2.25,4.94+.24*j,z+s*1.91,.08,.13,.78);
    beacon(accent,x-2.28,5.5,z+s*1.91);
  }
  box(ink,x-2,4.62,z,.48,1.05,4.42);
  art.sign(job.online?'Space elevator':'Building lift',x-2.26,4.62,z,4.42,-Math.PI/2);
  box(gold,x+1.92,.86,z,.48,.36,3.78);
}

function climber() {
  const {add,finish}=carving();
  add(ink,0,0,0,1.9,3,1.9);
  for (const s of both) {
    add(gold,0,s*1.74,0,2.2,.67,2.2);
    add(cyan,0,s*1.27,0,2.16,.23,2.16,0,'lamp');
    add(white,0,s*2.26,0,1.36,.45,1.36);
    for (const d of both) add(steel,s,0,d,.25,3,.25);
  }
  add(lamp,0,0,0,2.11,.92,2.11,0,'lamp');
  return finish().root;
}

/** The same paid assembly and fixed anchor are visible at city and planet scales. */
export function distantPort(parent,port,orbital=false) {
  if (!port.core) return;
  const model=stationModel(port,{far:true}),wheel=model.object;
  const frame=new THREE.Group(),lift=port.elevator;
  frame.add(wheel);
  const foot=new THREE.Vector3();
  if (orbital) {
    foot.set(0,0,1.015);
    wheel.position.set(.12,.07,1.41);
    wheel.rotation.x=1.17;
    wheel.scale.setScalar(.00164);
  } else {
    foot.set(TERMINAL.x,TERMINAL.y,TERMINAL.z);
    wheel.position.set(-382,178,-419);
    wheel.rotation.set(-.47,0,.34);
    wheel.scale.setScalar(.67);
    wheel.traverse(o=>{ if (o.material) o.material.fog=false; });
  }
  let car,start,end;
  if (lift) {
    const size=orbital?.005:1;
    start=model.marker(lift.slot,new THREE.Vector3());
    end=start.clone().lerp(foot,lift.progress);
    const cable=new THREE.Mesh(new THREE.CylinderGeometry(.34*size,.34*size,1,6),
      new THREE.MeshBasicMaterial({color:lift.online?0x98eaff:0xffb75d,fog:false}));
    cable.scale.y=Math.max(.001,start.distanceTo(end));
    cable.position.lerpVectors(start,end,.5);
    cable.quaternion.setFromUnitVectors(THREE.Object3D.DEFAULT_UP,end.clone().sub(start).normalize());
    frame.add(cable);
    car=climber();
    car.traverse(o=>{
      if (o.material?.isMeshStandardMaterial) {
        o.material.dispose();
        o.material=new THREE.MeshBasicMaterial();
      }
      if (o.material) o.material.fog=false;
    });
    car.quaternion.copy(cable.quaternion);
    car.scale.setScalar(orbital?.008:1.42);
    frame.add(car);
  }
  parent.add(frame);
  return {frame,update(t) {
    model.turn(t);
    if (car) car.position.lerpVectors(start,end,lift.online?climberPosition(t):1);
  },dispose() {
    frame.removeFromParent();
    model.dispose();
    frame.traverse(o=>{
      if (o.isInstancedMesh) o.dispose();
      o.geometry?.dispose();
      o.material?.dispose();
    });
  }};
}
