import * as THREE from 'three';
import { planet } from 'vidgen/space-bodies';
import { craft } from 'vidgen/space-craft';
import { spaceSky } from 'vidgen/space-sky';
import { transferMap, transferPlan } from './odyssey-transfer.mjs';
import { drawTransferMap } from './odyssey-transfer-map.mjs';

const smooth = THREE.MathUtils.smoothstep;

function transferShip() {
  const ship = craft('ship', {
    seed: 36, ring: false, spine: 24, engines: 3, accent: 0xe87528, foil: 'gold', occlusion: 0,
  });
  for (const skin of ['steel', 'aluminium', 'foil']) ship.materials[skin].metalness = 0.4;
  ship.materials.cells.emissive.setHex(0x102855);
  return ship;
}

function frame(camera, width, height, centerY, focal) {
  camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(0.5 * height / focal));
  camera.setViewOffset(width, height, 0, height / 2 - centerY, width, height);
}

function place(object, focal, { x, y, radius }) {
  const scale = 900 / focal;
  object.position.set(x * scale, -y * scale, -900);
  object.scale.setScalar(radius * scale);
}

// An external tracking shot. Compress the distances to keep both horizons
// visible as the craft passes from one body's neighborhood to the other.
function broadside(camera, sky, ship, sun, earth, moon, flight, plan, view, width, height) {
  const progress = flight.transferTime / plan.duration;
  const direction = flight.homebound ? -1 : 1;
  const room = Math.max(1, view.up + view.down);
  const span = Math.min(width, 1.65 * room);
  const focal = Math.max(width, height) * 0.94;
  const centerY = view.centerY + (view.down - view.up) / 2;
  frame(camera, width, height, centerY, focal);
  const sweep = direction * (smooth(progress, 0, 1) - 0.5);
  sky.rotation.set(-0.02, sweep * 0.29, 0.12 * sweep);
  const vertical = Math.min(room * 0.19, width * 0.25);
  place(earth, focal, {
    x: -span * (0.32 - 0.08 * sweep), y: vertical,
    radius: span * 0.29 * (6521 / plan.earthDistance) ** 0.42,
  });
  place(moon, focal, {
    x: span * (0.32 + 0.08 * sweep), y: -vertical,
    radius: span * 0.25 * (1837 / plan.moonDistance) ** 0.4,
  });
  const drift = flight.elapsed - flight.injectionPilotTime;
  const yaw = direction * (2.43 - 1.45 * smooth(progress, 0.03, 1));
  ship.object.rotation.set(-0.24 * direction + 0.06 * Math.sin(drift * 0.4), yaw, 0.56 + sweep * 0.62, 'YXZ');
  const scale = 100 / focal;
  ship.object.scale.setScalar(scale * span * (0.42 + 0.04 * Math.sin(progress * Math.PI)) / ship.size.length);
  ship.object.position.set(scale * span * 0.075 * sweep, scale * span * -0.035, -100);
  ship.update(flight.elapsed, { sun: sun.position, throttle: 1 - smooth(drift, 0.15, 0.95) });
}

/** Borrow the shared Earth and defer building the ship until the first coast. */
export function createTransferView(renderer, orbitCanvas, earth) {
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 3000);
  const sky = spaceSky(renderer, {
    seed: 128, look: 'rich', size: 128, limit: 7.5, center: [-0.31, 0.12, -1],
    pole: [-0.46, 1, 0], milkyWay: 0.74,
  });
  const moon = planet(renderer, 'moon', { quality: 'fast', size: 256 });
  const sun = new THREE.DirectionalLight(0xffefd2, 4.2);
  sun.position.set(-0.83, 0.62, 0.58);
  const rim = new THREE.DirectionalLight(0x8bcfff, 3.65);
  rim.position.set(1, -0.2, -0.6);
  moon.update(0, { sun: sun.position });
  scene.add(sky.object, moon.object, sun, rim, new THREE.HemisphereLight(0xc9dfff, 0x517dc0, 1.16));
  let ship;
  return (flight, view, width, height) => {
    renderer.shadowMap.enabled = false;
    if (earth.object.parent !== scene) scene.add(earth.object);
    earth.object.visible = true;
    earth.setSun(sun.position);
    const plan = transferPlan(flight);
    const chart = transferMap(flight);
    earth.spinner.rotation.y = -0.54 + flight.missionTime * Math.PI * 2 / 86164;
    moon.spinner.rotation.y = 1.35 + flight.missionTime * Math.PI * 2 / 2360592;
    if (ship) ship.object.visible = !chart;
    if (chart) {
      const plot = drawTransferMap(orbitCanvas, flight, view, plan);
      const focal = Math.max(width, height) * 1.8;
      frame(camera, width, height, plot.centerY, focal);
      sky.object.rotation.set(0, 0, 0);
      place(earth.object, focal, plot.earth);
      place(moon.object, focal, plot.moon);
    } else {
      if (!ship) {
        ship = transferShip();
        scene.add(ship.object);
      }
      broadside(camera, sky.object, ship, sun, earth.object, moon.object, flight, plan, view, width, height);
    }
    renderer.render(scene, camera);
  };
}
