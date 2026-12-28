import * as THREE from 'three';
import { avatar } from './universe-officers.mjs';
import { cabinArt } from './universe-cabin-art.mjs';
import { CONCOURSE } from './universe-city-life.mjs';

const [lab,cafe,hangar]=CONCOURSE;
const staff=[
  [cafe,.68,7.56,-.5,'serve'],[lab,1.26,8.84,-.87,'work'],
  [hangar,-4.8,10.18,2.45,'work'],[cafe,-2.4,11.8,Math.PI,'sit'],
  [lab,-2.7,11.37,Math.PI*.69,'work'],
];

// Share the ship crew's articulated joints. Instance repeated sleeves, boots
// and headsets across the visible crowd instead of drawing each limb separately.
export function residents(scene,plan,life) {
  const art=cabinArt(), batches=new Map(), group=new THREE.Group();
  scene.add(group);
  const cast=[];
  function add(person,job) {
    const index=cast.length, id=['sol','ana','teo'][index%3];
    const worker=job==='work'||job==='serve';
    const actor=avatar(art,{id,job:worker?'repair':null,work:1},false);
    const size=2.02+.14*Math.cos(index*4);
    actor.rig.scale.setScalar(size);
    cast.push({...actor,person,size,job});
    actor.rig.traverse(mesh=>{
      if (!mesh.isMesh) return;
      if (!batches.has(mesh.geometry)) batches.set(mesh.geometry,{parts:[],material:mesh.material});
      const batch=batches.get(mesh.geometry);
      batch.parts.push(mesh);
      mesh.userData.batch=batch;
    });
  }
  for (const [room,x,z,angle,job] of staff.slice(0,plan.report.population)) add({room,x:x+room.x,z,angle},job);
  for (const walker of life.people) add(walker,'walk');
  for (const [geometry,b] of batches) {
    b.mesh=new THREE.InstancedMesh(geometry,b.material,b.parts.length);
    b.mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    b.mesh.frustumCulled=false;
    group.add(b.mesh);
  }
  function instance(o) {
    if (!o.isMesh) return;
    const {mesh}=o.userData.batch;
    mesh.setMatrixAt(mesh.count++,o.matrixWorld);
  }
  const frustum=new THREE.Frustum(), projection=new THREE.Matrix4();
  const volume=new THREE.Sphere(new THREE.Vector3(),1.28);
  function update(camera,pose,seconds) {
    projection.multiplyMatrices(camera.projectionMatrix,camera.matrixWorldInverse);
    frustum.setFromProjectionMatrix(projection);
    for (const {mesh} of batches.values()) mesh.count=0;
    const outside=!pose.room;
    for (const [i,{rig,walk,animate,size,job,person:p}] of cast.entries()) {
      volume.center.set(p.x,1.3,p.z);
      const d=volume.center.distanceTo(camera.position);
      if (d>65 || d<1 || !frustum.intersectsSphere(volume)) continue;
      if (p.room && (outside?d>18:pose.room!==p.room.id)) continue;
      const t=seconds+13.12*i;
      const seated=job==='sit',moving=job==='walk'&&!p.waiting;
      const suited=!p.room && plan.report.phase<4;
      const bounce=moving?.042*Math.sin(p.stride*4.45)**2:0;
      const height=seated?.655:size*.41-bounce;
      rig.position.set(p.x,(p.room?.4:.2)+height,p.z);
      rig.rotation.y=p.angle;
      if (moving) walk(p.stride,t,suited);
      else animate(t,seated,suited,false);
      rig.updateMatrixWorld();
      rig.traverseVisible(instance);
    }
    for (const {mesh} of batches.values()) {
      mesh.visible=!!mesh.count;
      if (mesh.visible) mesh.instanceMatrix.needsUpdate=true;
    }
  }
  return {update,dispose() {
    group.removeFromParent();
    for (const {mesh} of batches.values()) mesh.dispose();
    art.dispose();
  }};
}
