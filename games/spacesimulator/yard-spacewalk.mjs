import * as THREE from 'three';
import { craftKit } from 'vidgen/space-craft';
import { spacesuit } from './proxima-spacewalk.mjs';
import { REACH } from './yard-flight.mjs';

/** Rig the simulator's articulated suit and connect its backpack to the hull. */
export function spacewalk() {
  const rig = new THREE.Group();
  const kit = craftKit({seed:353,accent:0xff6527});
  kit.materials.steel.metalness = .44;
  const suit = spacesuit(kit);
  const tether = new THREE.InstancedMesh(new THREE.CylinderGeometry(.025,.025,1,7),
    new THREE.MeshBasicMaterial({color:0xffb339}),24);
  tether.frustumCulled = false;
  // Keep the suit locatable while passing behind or through a service bay.
  const locator = new THREE.Mesh(new THREE.RingGeometry(.38,.432,40),
    new THREE.MeshBasicMaterial({transparent:true,depthWrite:false,depthFunc:THREE.GreaterDepth,color:0x76ffea}));
  locator.renderOrder = 6;
  const pilot = new THREE.Group();
  pilot.add(suit.body);
  rig.add(pilot,tether,locator);
  const up = new THREE.Vector3(0,1,0), rod = new THREE.Object3D();
  const from = new THREE.Vector3(), to = new THREE.Vector3(), delta = new THREE.Vector3();
  const anchor = new THREE.Vector3(), pack = new THREE.Vector3();
  return {
    rig, locator,
    update(f,controls,ship,camera,selected) {
      rig.quaternion.copy(ship.object.quaternion);
      const { position, hatch, hatchId, tetherM } = f.eva;
      pilot.position.fromArray(position);
      locator.position.copy(pilot.position);
      locator.quaternion.copy(rig.quaternion).invert().multiply(camera.quaternion);
      const target = ship.parts.get(selected);
      delta.subVectors(target?.position ?? ship.marker.position,pilot.position);
      const ready = !!target && delta.length()<=REACH;
      pilot.rotation.y = ready ? Math.atan2(delta.x,delta.z) : 0;
      suit.update({elapsed:f.elapsed,evaVx:controls.right ?? 0,evaVy:controls.up ?? 0},
        {ready,dx:ready ? 0 : controls.right ?? 0});
      const door = ship.parts.get(hatchId);
      anchor.lerpVectors(door.position,to.fromArray(hatch),.43*door.scale.x);
      pack.set(0,0,-.25).applyQuaternion(pilot.quaternion).add(pilot.position);
      const span = anchor.distanceTo(pack);
      const slack = Math.min(.8,span*.24)*Math.sqrt(Math.max(0,1-span/tetherM));
      from.copy(anchor);
      for (let i=0;i<tether.count;i++) {
        const t = (i+1)/tether.count;
        const curl = 4*t*(1-t)*slack;
        to.lerpVectors(anchor,pack,t);
        to.x += .49*curl;
        to.z += curl;
        to.y -= .52*curl;
        delta.subVectors(to,from);
        rod.position.lerpVectors(from,to,.5);
        rod.scale.y = delta.length()+.006;
        rod.quaternion.setFromUnitVectors(up,delta.normalize());
        rod.updateMatrix();
        tether.setMatrixAt(i,rod.matrix);
        from.copy(to);
      }
      tether.instanceMatrix.needsUpdate = true;
    },
    dispose() {
      tether.dispose();
      rig.traverse(node => {
        node.geometry?.dispose();
        node.material?.dispose();
      });
    },
  };
}
