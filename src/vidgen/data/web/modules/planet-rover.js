// vidgen/planet-rover · Body-fixed pose with metre-scale wheel contacts.
import * as THREE from "three";
import {clamp, smoothstep} from "vidgen/music-time";
import {MARS} from "vidgen/planet-surface";
import {createRacer,createRoadCar,createRover} from "vidgen/space-rover";
import {createWaterKit} from "./planet-amphibious.js";

export const VERSION = 2;

/** Six-wheel Mars rover with an optional terrain seed. */
export function createMarsRover({seed = MARS.seed, serial} = {}) {
  return createPlanetRover(MARS.withSeed(seed), {serial});
}

// The chassis scales the contact patch to its track and wheelbase.
function carShadow() {
  const size = 96, pixels = new Uint8Array(size*size*4);
  for (let i = 0; i < size*size; i++) {
    const x = Math.abs((i%size+.5)/size-.5)*5.6, z = Math.abs((Math.floor(i/size)+.5)/size-.5)*8;
    const body = Math.hypot(Math.max(0,x-1.1),Math.max(0,z-1.85));
    const tyre = Math.hypot(x-1.2,z-1.55);
    pixels[4*i+3] = 255*Math.max(.84*smoothstep(1,.03,body),smoothstep(.65,.2,tyre));
  }
  const map = new THREE.DataTexture(pixels,size,size);
  map.magFilter = map.minFilter = THREE.LinearFilter;
  map.needsUpdate = true;
  return map;
}

/** Choose roadCar for normal driving or racer for a timed lap. Both use a pod off Earth.
 * Add object to the world scene. Supply up and forward unit arrays from advance(),
 * signed travel in metres, speed in m/s and steer in [-1, 1]. Pass a camera for
 * a chase view with yaw and pitch offsets in radians and zoom as magnification.
 * frame.driveHeight(up) can put all wheels on a deck independent of terrain. */
export function createPlanetRover(world = MARS, {
  racer = false, roadCar = false, serial = world.name.toUpperCase() + " • 06",
} = {}) {
  const object = new THREE.Group(), basis = new THREE.Matrix4();
  const up = new THREE.Vector3(), right = new THREE.Vector3(), back = new THREE.Vector3();
  const point = new THREE.Vector3();
  let elevation = world.height;
  function height(x, z) {
    if (!up.lengthSq()) return 0;
    point.copy(object.position).addScaledVector(right,x).addScaledVector(back,z).normalize();
    return (world.radius + elevation(point.toArray()))*point.dot(up) - object.position.length();
  }
  const offworld = world.id !== "earth";
  const glow = racer || roadCar ? carShadow() : null;
  const build = roadCar && !offworld ? createRoadCar : racer || roadCar ? createRacer : createRover;
  const rover = build({serial, height, glow, offworld});
  object.add(rover.object);
  const kit = world.liquid || world.oceanDepth ? createWaterKit(world) : null;
  if (kit) object.add(kit.object);

  function update(frame, camera, {yaw = 0, pitch = 0, zoom = 1} = {}) {
    rover.lamps.tunnel = frame.tunnel;
    up.fromArray(frame.up);
    back.fromArray(frame.forward).negate();
    right.crossVectors(up, back);
    elevation = frame.driveHeight ?? world.height;
    const ground = elevation(frame.up);
    object.position.copy(up).multiplyScalar(world.radius + ground);
    object.quaternion.setFromRotationMatrix(basis.makeBasis(right, up, back));
    const lift = frame.lift ?? 0;
    // A viaduct leaves the water below it navigable.
    const floating = !lift && world.isLiquid(frame.up) && (!frame.driveHeight || ground <= world.height(frame.up));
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
    glow?.dispose();
    kit?.dispose();
  }
  return {object, lamps:rover.lamps, wheels:rover.wheels, radius:rover.radius, update, dispose};
}
