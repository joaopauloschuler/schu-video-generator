import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { lampTexture } from './europa-sub-view.mjs';
import { frame } from './transfer-camera.mjs';
import { createSaturnGlobe, createTitanOrbiter } from './titan-transfer-view.mjs';
import { carrierAt, titanWeather } from './titan-world.mjs';
import { createTitanSky } from './titan-sky.mjs';
import { createTitanRadar } from './titan-radar.mjs';
import { createTitanLandscape } from './titan-landscape.mjs';
import { createFloatplane, runningLight } from './titan-floatplane.mjs';
import { titanChase } from './titan-chase.mjs';

function mothership(scene, glow, orbiter) {
  const cradle = new THREE.Group();
  scene.add(cradle);
  const bay = new THREE.Mesh(new THREE.TorusGeometry(51, 2, 8, 48),
    new THREE.MeshBasicMaterial({ color: 0x84ffde }));
  bay.rotation.x = Math.PI / 2;
  const shaft = new THREE.Mesh(new THREE.CylinderGeometry(33, 65, 103, 32, 1, true),
    new THREE.MeshBasicMaterial({ color: 0x63ffe9, transparent: true, depthWrite: false,
      blending: THREE.AdditiveBlending, opacity: .14 }));
  shaft.position.y = 49;
  shaft.renderOrder = 4;
  cradle.add(bay, shaft);
  const lights = [];
  for (const sign of [-1, 1]) {
    lights.push(runningLight(cradle, glow, 0x53fff0, 94, 51 * sign, 0, 0),
      runningLight(cradle, glow, 0xff833d, 94, 0, 0, sign * 51));
  }
  let ship;
  return (f, width, height, sun) => {
    const { x, y, altitude, vx, vy } = carrierAt(f.titanTime);
    const range = Math.hypot(x - f.x, y - f.y, altitude - f.altitude);
    cradle.visible = range < 7800 && f.altitude < 2650;
    if (!cradle.visible) return;
    ship ??= orbiter(width, height);
    if (ship.object.parent !== cradle) cradle.add(ship.object);
    ship.object.visible = true;
    cradle.position.set(x, altitude, -y);
    cradle.rotation.y = Math.atan2(-vx, vy) - .88;
    ship.object.rotation.set(0, Math.PI, .09);
    ship.object.position.set(0, 126, 0);
    ship.object.scale.setScalar(318 / ship.size.length);
    ship.update(f.titanTime * .15, { sun, throttle: .12 });
    for (const light of lights) light.scale.setScalar(92 + 32 * Math.sin(1.48 * f.titanTime));
  };
}

/** A continuous chase view from the upper atmosphere down to the floats. */
export function createTitanFlightView(renderer, orbitCanvas, saturn = createSaturnGlobe(renderer), orbiter = createTitanOrbiter,
  { scene = new THREE.Scene(), plane = createFloatplane } = {}) {
  const camera = new THREE.PerspectiveCamera(54, 1, .52, 58000);
  const glow = lampTexture();
  const sky = createTitanSky(scene, saturn);
  const radar = createTitanRadar(orbitCanvas);
  const landscape = createTitanLandscape(renderer, scene, sky.uniforms, sky.dome);
  const aircraft = plane(scene, glow);
  const carrier = mothership(scene, glow, orbiter);
  return (f, view, width, height) => {
    renderer.shadowMap.enabled = false;
    const air = titanWeather(f);
    const pose = titanChase(f, air, view, width, height);
    const { eye, tilt, yaw, centerY, focal } = pose;
    frame(camera, width, height, centerY, focal);
    camera.position.set(eye.x, eye.altitude, -eye.y);
    camera.rotation.set(-tilt, -yaw, 0, 'YXZ');
    sky.update(f, air, camera, pose);
    aircraft(f, pose);
    carrier(f, width, height, sky.uniforms.lightDir.value);
    rigEnvironment(renderer, scene);
    landscape(f, pose, camera, width, height);
    renderer.render(scene, camera);
    radar(f, view, air);
  };
}
