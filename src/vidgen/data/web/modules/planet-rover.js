// vidgen/planet-rover · Body-fixed pose with metre-scale wheel contacts.
import * as THREE from "three";
import {clamp} from "vidgen/music-time";
import {surfacePoint} from "vidgen/planet-engine";
import {MARS} from "vidgen/planet-surface";
import {createRacer,createRover} from "vidgen/space-rover";
import {createWaterKit} from "./planet-amphibious.js";

export const VERSION = 2;

/** Six-wheel Mars rover with an optional terrain seed. */
export function createMarsRover({seed = MARS.seed, serial} = {}) {
  return createPlanetRover(MARS.withSeed(seed), {serial});
}

/** Add object to the world scene. Supply up and forward unit arrays from advance(),
 * signed travel in metres, speed in m/s and steer in [-1, 1]. Pass a camera for
 * a chase view with yaw and pitch offsets in radians and zoom as magnification. */
export function createPlanetRover(world = MARS, {racer = false, serial = world.name.toUpperCase() + " • 06"} = {}) {
  const object = new THREE.Group(), basis = new THREE.Matrix4();
  const up = new THREE.Vector3(), right = new THREE.Vector3(), back = new THREE.Vector3();
  const point = new THREE.Vector3();
  function height(x, z) {
    if (!up.lengthSq()) return 0;
    point.copy(object.position).addScaledVector(right,x).addScaledVector(back,z).normalize();
    return (world.radius + world.height(point.toArray()))*point.dot(up) - object.position.length();
  }
  const rover = (racer ? createRacer : createRover)({serial, height});
  object.add(rover.object);
  const kit = world.liquid || world.oceanDepth ? createWaterKit(world) : null;
  if (kit) object.add(kit.object);

  function update(frame, camera, {yaw = 0, pitch = 0, zoom = 1} = {}) {
    up.fromArray(frame.up);
    back.fromArray(frame.forward).negate();
    right.crossVectors(up, back);
    object.position.copy(surfacePoint(frame.up, 0, world));
    object.quaternion.setFromRotationMatrix(basis.makeBasis(right, up, back));
    const lift = frame.lift ?? 0;
    const floating = !lift && world.isLiquid(frame.up);
    kit?.update(frame,floating);
    const ride = floating ? -.38+.045*Math.sin(2.3*(frame.seconds ?? 0)) : lift;
    rover.update(0, {steer: frame.steer, speed: frame.speed, travel: frame.travel, lift:ride, floating});
    if (!camera) return;

    const tilt = clamp(.2 + pitch, -.12, 1.48);
    const range = 12 * Math.max(1, .78/camera.aspect) / zoom;
    const aim = object.position.clone().addScaledVector(up, 2.45 + .68*lift);
    const dx = range*Math.cos(tilt)*Math.sin(yaw), dz = range*Math.cos(tilt)*Math.cos(yaw);
    let rise = range*Math.sin(tilt);
    // Keep the entire line of sight clear when looking uphill or over a ridge.
    for (let i = 1; i <= 8; i++) {
      const u = i/8;
      rise = Math.max(rise, (height(dx*u,dz*u) + 1.1 - 2.45)/u);
    }
    camera.position.copy(aim).addScaledVector(right,dx).addScaledVector(back,dz).addScaledVector(up,rise);
    camera.up.copy(up);
    camera.lookAt(aim);
  }

  function dispose() {
    object.removeFromParent();
    rover.dispose();
    kit?.dispose();
  }
  return {object, update, dispose};
}
