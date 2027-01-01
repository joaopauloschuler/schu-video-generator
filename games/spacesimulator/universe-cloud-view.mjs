import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { createShip } from './yard-ship.mjs';
import { cloudWeather } from './universe-cloud-weather.mjs';
import { skyGrazers } from './universe-grazers.mjs';
import { LINEAGE } from './universe-cloud-flight.mjs';

function freeScene(scene) {
  const resources=new Set();
  scene.traverse(o=>{
    if (o.isInstancedMesh) resources.add(o);
    if (o.geometry) resources.add(o.geometry);
    if (!o.material) return;
    resources.add(o.material);
    for (const {value} of Object.values(o.material.uniforms??{})) {
      if (value?.isTexture) resources.add(value);
    }
  });
  for (const item of resources) item.dispose();
}

export function cloudView(s) {
  let lighting;
  const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(54,1,.17,10400);
  const weather=cloudWeather(scene),skiff=createShip(s.flight.blueprint);
  // The tender's chemical bell pivots down to supply conventional lift.
  const nozzle=skiff.object.getObjectByName('plume chemical')?.parent;
  const key=new THREE.DirectionalLight(0xffe4b7,3.85);
  const rim=new THREE.DirectionalLight(0xa7e2ff,2.65);
  key.position.set(-.5,.68,-.42);
  rim.position.set(.62,.29,.54);
  scene.add(key,rim,new THREE.HemisphereLight(0xc3e2ff,0xe98f68,1.57),skiff.object);
  const actors=skyGrazers(scene,s.herd);
  const subjects=actors.map(({object},i)=>{
    const g=s.herd[i];
    return {
      id:'grazer-'+g.id,lineage:LINEAGE,kind:'Sky grazer',stage:g.young?'calf':'adult',
      get behavior(){return g.behavior;},
      radius:g.size*11,object,position:object.position,projected:new THREE.Vector3(),
    };
  });
  function aim(aspect) {
    const portrait=THREE.MathUtils.smoothstep(1.18-aspect,0,.84);
    const pitch=s.pitch-(s.close?-.092:.125), yaw=s.yaw+s.orbit;
    camera.aspect=aspect;
    camera.fov=53+38*portrait;
    camera.updateProjectionMatrix();
    camera.rotation.set(pitch,-yaw,0,'YXZ');
    // Orbit the skiff vertically so pitching the camera keeps it in the lower third.
    const offset=s.close?0:19+5*portrait;
    const a=.38+.11*portrait-s.pitch;
    camera.position.set(s.x-offset*Math.sin(yaw)*Math.cos(a),
      s.y+offset*Math.sin(a)+(s.close?1.7:0),s.z+offset*Math.cos(yaw)*Math.cos(a));
    camera.updateMatrixWorld();
  }
  return {
    scene,camera,subjects,skiff,
    evolve(traits) {for (const actor of actors) actor.evolve(traits);},
    draw(renderer,aspect) {
      lighting??=rigEnvironment(renderer,scene);
      aim(aspect);
      weather(s,camera,renderer.domElement.height);
      skiff.object.visible=!s.close;
      if (!s.close) {
        skiff.update(s.flight);
        if (nozzle) nozzle.rotation.x=s.jets?-.22:-Math.PI/2;
        skiff.object.position.set(s.x,s.y,s.z);
        skiff.object.rotation.set(s.vy*.012,-s.yaw,s.bank,'YXZ');
        skiff.object.translateZ(-2);
      }
      for (const [i,actor] of actors.entries()) {
        actor.update();
        const {position,projected}=subjects[i];
        projected.copy(position).project(camera);
      }
      renderer.render(scene,camera);
    },
    dispose() {
      lighting?.dispose();
      skiff.dispose();
      freeScene(scene);
    },
  };
}
