import * as THREE from '../../src/vidgen/data/three/three.core.js';
import { mirrorFootprint } from './universe-stellar.mjs';
import { animation,cometIce,mirrorPetals,swarm } from './universe-stellar-art.mjs';
import { INLET,WATER } from './universe-surface.mjs';

const vector=(x,y,z)=>new THREE.Vector3(x,y,z);
const facing=vector(0,0,1),forward=vector(0,0,-1);
export const ICE_BELT={seed:321,inner:1.31,outer:1.64,color:[.48,.77,1],opacity:.88,gaps:17,dust:.16};

/** Keep collector silhouettes at the star's angular scale, even during departure. */
export function solarWorks(scene,job,surface=false) {
  if (!job) return;
  const object=new THREE.Group(),animate=[];
  swarm(object,null,job,animate,true);
  if (surface) {
    // The city paints its star on the sky dome. Reject collectors on the far side
    // with a depth-only sphere after the sky pass and before transparent panels.
    const disk=new THREE.Mesh(new THREE.SphereGeometry(44,40,24),
      new THREE.MeshBasicMaterial({transparent:true,colorWrite:false}));
    disk.renderOrder=-2;
    object.add(disk);
  }
  scene.add(object);
  const model=animation(object,animate);
  return {...model,update(direction,radius,t,eye) {
    object.visible=radius>.0001 && (!surface || direction.y>-.18);
    if (!object.visible) return;
    const distance=surface?2350:36000;
    object.position.copy(direction).multiplyScalar(distance);
    if (eye) object.position.add(eye);
    object.scale.setScalar(distance*radius/44);
    object.quaternion.setFromUnitVectors(forward,direction);
    model.turn(t);
  }};
}

function aimPoint(target,orbital) {
  const {x,z}=mirrorFootprint(target);
  if (!orbital) return vector(x,target==='lake'?WATER:2,z);
  const p=vector(x*.045/40,-z*.045/40,0);
  p.z=Math.sqrt(1-p.lengthSq());
  return p.multiplyScalar(1.017);
}

function halo(parent,map,at,size,color) {
  const light=new THREE.Sprite(new THREE.SpriteMaterial({
    map,color,fog:false,transparent:true,blending:THREE.AdditiveBlending,depthWrite:false,
  }));
  light.position.copy(at);
  light.scale.setScalar(size);
  parent.add(light);
}

// Narrow gold cores and a softer cone of scattered light between mirror and target.
function shaft(parent,from,to,r) {
  const delta=from.clone().sub(to);
  for (const [size,opacity] of [[1,.38],[6,.076]]) {
    const beam=new THREE.Mesh(new THREE.CylinderGeometry(r*.66,r*size,delta.length(),10,1,true),
      new THREE.MeshBasicMaterial({color:0xffac42,fog:false,blending:THREE.AdditiveBlending,
        transparent:true,depthWrite:false,opacity}));
    beam.position.lerpVectors(from,to,.5);
    beam.quaternion.setFromUnitVectors(THREE.Object3D.DEFAULT_UP,delta.clone().normalize());
    parent.add(beam);
  }
}

function reflectors(parent,job,map,orbital,animate) {
  const target=aimPoint(job.target,orbital);
  for (let i=0;i<3;i++) {
    const dish=new THREE.Group(),a=.553-.061*i;
    if (orbital) dish.position.set(-1.27+.18*i,.55-.13*i,1.19+.075*i);
    else dish.position.set(-1980*Math.sin(a),600-56*i-21*i*i,-1980*Math.cos(a));
    dish.rotation.set(-.34,orbital?-.45:.36,.27+i*.19);
    dish.scale.setScalar(orbital?.0054:4.3);
    parent.add(dish);
    const built=job.progress*3>i;
    mirrorPetals(dish,map,built);
    if (job.online) shaft(parent,dish.position,target,orbital?.0043:1.68);
    animate.push(t=>{dish.rotation.z=.27+i*.19+.079*Math.sin(t*.43+i);});
  }
  if (job.online) halo(parent,map,target,orbital?.39:130,0xffa74a);
}

function incoming(parent,job,map,orbital,animate) {
  const ring=job.type==='ring',p=job.progress;
  const ice=new THREE.Group(),side=ring?-1:1;
  const size=orbital?.008:3.65;
  ice.scale.setScalar(size*(.65+p*.57));
  if (orbital) {
    const destination=ring?vector(-1.4,.08,.68):aimPoint('lake',true);
    ice.position.set(side*1.76,.93,1.3).lerp(destination,p);
  } else {
    const a=ring?.89-.08*p:-.1+.22*p;
    ice.position.set(-1980*Math.sin(a),510-(ring?119:410)*p,-1980*Math.cos(a));
  }
  ice.quaternion.setFromUnitVectors(vector(1,0,0),vector(side,ring?.29:.51,0).normalize());
  parent.add(ice);
  const nucleus=cometIce(ice,map);
  nucleus.material.emissive.setHex(0x6aaecf);
  animate.push(t=>{nucleus.rotation.x=t*.7;});
}

/** Work above the city, in local metres or the orbital beacon's planet radii. */
export function planetWorks(parent,stellar,map,orbital=false) {
  if (!stellar?.jobs.length) return;
  const object=new THREE.Group(),animate=[];
  parent.add(object);
  for (const job of stellar.jobs) {
    if (job.type==='mirror') reflectors(object,job,map,orbital,animate);
    if (job.course && !job.online) incoming(object,job,map,orbital,animate);
  }
  if (orbital && stellar.reservoir?.online) {
    const p=aimPoint('lake',true);
    halo(object,map,p,.31,0x37ffff);
    const basin=new THREE.Mesh(new THREE.TorusGeometry(INLET.radius*.045/40,.008,5,42),
      new THREE.MeshBasicMaterial({color:0x67ffff}));
    basin.position.copy(p);
    basin.quaternion.setFromUnitVectors(facing,p.normalize());
    object.add(basin);
  }
  object.traverse(o=>{
    if (!o.material) return;
    o.material.fog=false;
    if (o.material.isMeshStandardMaterial) {
      o.material.emissive.add(o.material.color.clone().multiplyScalar(.42));
    }
  });
  return animation(object,animate);
}
