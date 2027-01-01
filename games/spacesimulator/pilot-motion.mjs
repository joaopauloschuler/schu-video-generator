import { Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';

const axis = x => Math.max(-1, Math.min(1, x ?? 0));

/** Body axes point right, up and aft. Share one RCS budget between translations. */
export function bodyThrust(controls) {
  return new Vector3(axis(controls.right), axis(controls.up), -axis(controls.forward)).clampLength(0,1);
}

/** Requested body rate in radians per second. */
export function demandRate(controls, q) {
  if (controls.align) {
    const error = q.clone().conjugate().multiply(new Quaternion(...controls.align));
    return new Vector3(error.x, error.y, error.z).multiplyScalar(error.w < 0 ? -5 : 5).clampLength(0, 0.9);
  }
  return new Vector3(axis(controls.pitch), -axis(controls.yaw), -axis(controls.roll)).multiplyScalar(0.85);
}
