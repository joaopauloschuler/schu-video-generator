import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { planet } from 'vidgen/space-bodies';
import { star } from 'vidgen/space-light';
import { proximaTransferPlan } from './proxima-transfer.mjs';
import { frame, place } from './transfer-camera.mjs';
import { crossingFrame } from './proxima-framing.mjs';
import { crossingMap, departureFrame } from './proxima-transfer-map.mjs';
import { createSaturnGlobe } from './titan-transfer-view.mjs';
import { crossingShip } from './proxima-ship.mjs';
import { crossingSky, dustStream } from './proxima-sky.mjs';
import { spacewalk } from './proxima-spacewalk.mjs';

function foreground(object, focal, x, y, ppm) {
  const depth = Math.min(420, focal / ppm);
  object.position.set(x * depth / focal, -y * depth / focal, -depth);
  object.scale.setScalar(ppm * depth / focal);
}

function flightPose(ship, f, p, { ship: dock, size, span, departure }, focal) {
  const { object } = ship;
  const drift = Math.sin(f.elapsed * .38) * .08;
  if (dock) {
    const drive = f.stage === 'proximaDrive';
    const length = drive ? 24 : f.stage === 'proximaHab' ? 24 : 30;
    const mid = drive ? 4.6 : f.stage === 'proximaHab' ? 2.3 : 0;
    const angle = -1.06;
    object.rotation.set(.43 + drift, .12, angle, 'ZXY');
    const ppm = dock.length / length;
    foreground(object, focal, dock.x + mid * ppm * .77, dock.y - mid * ppm * .43, ppm);
  } else if (f.stage === 'proximaBrake') {
    object.rotation.set(.48 + p.progress * .47, drift, -1.79, 'ZXY');
    foreground(object, focal, -.025 * span, .11 * size, span * (.46 - .14 * p.progress) / 29);
  } else {
    const beam = f.stage === 'proximaBeam';
    const open = beam ? 1 : THREE.MathUtils.smoothstep(p.progress, 0, 1);
    const yaw = -.87 + .29 * open + drift;
    const ppm = Math.min(span * .8, size * .9) / (34 + 21 * open);
    const track = beam ? f.trimX * span * .037 + departure.pan : 0;
    object.rotation.set(.47 + .32 * open + (beam ? .24 * p.progress : 0), .2 * Math.sin(.35 * f.elapsed), yaw, 'ZXY');
    foreground(object, focal, track + open * .09 * size, -(.055 + .16 * open) * size, ppm * (departure?.scale ?? 1));
  }
  ship.update(f, p);
}

function solarSystem(renderer) {
  const sun = star(renderer, 'sun', { quality: 'fast', glare: 0, corona: 1.7, spin: 90 });
  const saturn = createSaturnGlobe(renderer);
  const neptune = planet(renderer, 'neptune', { quality: 'fast', size: 256 });
  saturn.setSun([.55, .98, .74]);
  neptune.setSun([-1, .46, .6]);
  const object = new THREE.Group();
  object.add(sun.object, saturn.object, neptune.object);
  return { object, update(f, plot, focal) {
    place(sun.object, focal, plot.sun);
    sun.object.position.multiplyScalar(2);
    sun.object.scale.multiplyScalar(2);
    sun.update(f.elapsed);
    for (const [globe, pose] of [[saturn, plot.saturn], [neptune, plot.neptune]]) {
      globe.object.visible = pose.radius >= .5;
      if (!globe.object.visible) continue;
      place(globe.object, focal, pose);
      globe.spinner.rotation.y = 1.2 + f.crossingTime * .32;
    }
  } };
}

function proximaSystem(renderer) {
  const sun = star(renderer, 'red-dwarf', { quality: 'fast', temperature: 2450, saturation: 2.95, light: 1.55, glare: 0,
    granulation: 1.6, corona: 1.4, reach: 3, prominences: 5, spin: 70 });
  const world = planet(renderer, { type: 'ocean', seed: 424, palette: 'rust', clouds: .42, lights: 0,
    ice: 1.2, land: .54, wet: .22, air: { like: 'earth', density: 1.65 }, quality: 'fast', size: 256 });
  world.setSun([-1, .52, -.13], { color: [1, .5, .35], intensity: 2.1 });
  const object = new THREE.Group();
  object.add(sun.object, world.object);
  return { object, update(f, p, { size, span }, focal) {
    // Deliberately compress the last light-year for an exterior arrival shot.
    const t = p.progress;
    const approach = f.brakeRange ? 1 : .55 + .45 * Math.min(1, f.crossingTime / 3);
    place(sun.object, focal, { x: -span * (.27 + .04 * t), y: -size * .22, radius: size * (.05 * approach + .13 * t) });
    sun.object.position.multiplyScalar(2);
    sun.object.scale.multiplyScalar(2);
    sun.update(f.elapsed);
    place(world.object, focal, { x: span * (.32 + .12 * t), y: size * (.04 + .18 * t),
      radius: size * (.095 * approach + .48 * t ** 3) });
    world.spinner.rotation.y = 1.45;
  } };
}

/** Shared renderer, transparent instrument canvas and the Kestrel camera's Earth. */
export function createProximaTransferView(renderer, overlay, earth,
  { scene = new THREE.Scene(), ship = crossingShip() } = {}) {
  const camera = new THREE.PerspectiveCamera(45, 1, .1, 5000);
  const sky = crossingSky(renderer);
  const key = new THREE.DirectionalLight(0xffe6ca, 3.7);
  const rim = new THREE.DirectionalLight(0x68aaff, 3.2);
  rim.position.set(1, .2, -.72);
  scene.add(sky.object, ship.object, key, rim, new THREE.HemisphereLight(0xbbd9ff, 0x65749e, 1.4));
  let dust, eva, solar, system;
  return (f, view, width, height) => {
    renderer.shadowMap.enabled = false;
    const p = proximaTransferPlan(f), shot = crossingFrame(view, f, p);
    const { size, span, walk, grid } = shot;
    const focal = Math.max(width, height) * (grid ? .79 : 1.05);
    frame(camera, width, height, view.centerY + (view.down - view.up) / 2, focal);
    const arrival = f.stage === 'proximaBrake', beam = f.stage === 'proximaBeam';
    key.position.set(-1, .79, arrival ? .18 : .96);
    key.color.setHex(arrival ? 0xff7449 : 0xffe6ca);
    sky.update(f.beta);
    sky.object.rotation.set(walk ? -.3 : 0, walk ? 1.17 : 0, grid ? .04 * p.progress : .2);
    const home = p.module || f.stage === 'proximaSail' || (beam && p.progress < .45);
    if (home && earth.object.parent !== scene) scene.add(earth.object);
    if (earth.object.parent === scene) earth.object.visible = !!home;
    if (home) {
      const t = beam ? p.progress : 0;
      const radius = size * (p.module ? .7 : .43) * (1 - t / .45) ** 5;
      place(earth.object, focal, { x: span * -.46, y: size * (p.module ? .69 : .34), radius });
      earth.spinner.rotation.y = 1.08 + f.elapsed * .008;
      earth.setSun([.85, 1, .5]);
    }
    if (beam && !solar) {
      solar = solarSystem(renderer);
      scene.add(solar.object);
    }
    if (solar) solar.object.visible = beam;
    if (beam) {
      shot.departure = departureFrame(p, shot);
      solar.update(f, shot.departure, focal);
    }
    if (arrival && !system) {
      system = proximaSystem(renderer);
      scene.add(system.object);
    }
    if (system) system.object.visible = arrival;
    if (arrival) system.update(f, p, shot, focal);
    if (grid && !dust) {
      dust = dustStream();
      scene.add(dust.object);
    }
    if (dust) dust.object.visible = !!grid;
    if (grid) dust.update(f, p, shot, focal);
    if (walk && !eva) {
      eva = spacewalk(ship.kit);
      scene.add(eva.object);
    }
    if (eva) eva.object.visible = !!walk;
    if (walk) {
      foreground(eva.object, focal, walk.originX, walk.originY, walk.ppm);
      eva.update(f, p);
    }
    ship.object.visible = !walk && !grid;
    if (ship.object.visible) flightPose(ship, f, p, shot, focal);
    crossingMap(overlay, view, f, p, shot);
    rigEnvironment(renderer, scene);
    renderer.render(scene, camera);
  };
}
