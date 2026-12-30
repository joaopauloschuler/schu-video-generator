import { Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';

const nose = new Vector3(0,0,-1);
const minimumSpeed = .5;

export function canHoldVelocity(f) {
  return !!f.site && !f.ion && !f.grounded && !f.eva && !f.result && Math.hypot(...f.velocity)>=minimumSpeed;
}

/** Rotate in body space so a vertical path needs no horizon, and a 180° turn uses the ship's up axis. */
export function velocityAim(f,mode) {
  const q = new Quaternion(...f.quaternion);
  const direction = new Vector3(...f.velocity).normalize().applyQuaternion(q.clone().conjugate());
  if (mode==='retrograde') direction.negate();
  const delta = new Quaternion().setFromUnitVectors(nose,direction);
  return {
    align:q.multiply(delta).toArray(),
    aligned:-direction.z>Math.cos(Math.PI/360) && Math.hypot(...f.omega)<.01,
  };
}

/** A long coast step can skip straight past the top of a vertical climb. */
export function crossedStop(before,after) {
  const start = new Vector3(...before);
  const change = new Vector3(...after).sub(start);
  if (!change.lengthSq()) return false;
  const fraction = -start.dot(change)/change.lengthSq();
  return fraction>0 && fraction<1 && start.addScaledVector(change,fraction).length()<minimumSpeed;
}
