import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { planet } from 'vidgen/space-bodies';
import { star } from 'vidgen/space-light';
import { spaceSky } from 'vidgen/space-sky';
import { frame, place, transferShip } from './transfer-camera.mjs';
import { AU, DAY, marsTransferMap, marsTransferPlan } from './mars-transfer.mjs';
import { drawMarsTransferMap } from './mars-transfer-map.mjs';

const smooth = THREE.MathUtils.smoothstep;
export const createMarsGlobe = renderer => planet(renderer, 'mars', { quality: 'fast', size: 256 });
export const createMarsOrbiter = (width, height) => transferShip({
  seed: 86, ring: true, spine: 31, engines: 4, accent: 0xd95328, foil: 'amber',
  detail: Math.min(width, height) < 600 ? 'far' : 'near',
});

// A tracking camera with distances compressed to keep both planets in
// sight. The map uses true heliocentric positions with enlarged globes.
function track(ship, sky, light, flight, plan, view, focal, shift) {
  const { elapsed, transferTime, homebound } = flight;
  const direction = homebound ? -1 : 1;
  const fraction = transferTime / plan.duration;
  const sweep = direction * (smooth(fraction, 0, 1) - 0.5);
  const height = Math.max(1, view.up + view.down);
  const width = 2 * Math.min(view.left, view.right);
  const span = Math.min(width, height * 1.6);
  const rise = Math.min(height, width);
  const radius = km => span * (0.03 + 0.29 / (1 + (km / 3200000) ** 0.82));
  const earth = { x: -span * (0.35 - sweep * 0.07), y: rise * 0.22, radius: radius(plan.earthDistance) };
  const mars = { x: span * (0.35 + sweep * 0.07), y: -rise * 0.16, radius: radius(plan.marsDistance) * 0.92 };
  const sun = { x: -span * (0.06 + sweep * 0.25), y: -rise * 0.32, radius: span * 0.042 * AU / plan.sunDistance };
  light.position.set(sun.x / span * 3, 0.72, -0.5);
  light.intensity = 5.2 * (AU / plan.sunDistance) ** 2;
  sky.rotation.set(0.06 * sweep, 0.46 * sweep, -0.18 * sweep);
  const sinceBurn = elapsed - flight.burnPilotTime;
  const yaw = direction * (2.38 - 1.48 * smooth(fraction, 0, 1));
  ship.object.rotation.set(-0.2 * direction + 0.06 * Math.sin(elapsed * 0.38), yaw, 0.43 + sweep, 'YXZ');
  const scale = 100 / focal;
  ship.object.position.set(scale * span * sweep * 0.1, -scale * (shift + rise * 0.055), -100);
  ship.object.scale.setScalar(scale * span * (0.5 + 0.08 * Math.cos(sweep * Math.PI)) / ship.size.length);
  const thrust = 1 - smooth(sinceBurn, 0.12, 1.05);
  const trim = transferTime >= plan.midpoint;
  ship.update(elapsed, {
    sun: light.position, throttle: trim ? thrust * 0.25 : thrust, rcs: trim ? thrust : 0,
  });
  return { earth, mars, sun };
}

/** Build only upon entering the solar map. Borrow both globes across scene changes. */
export function createMarsTransferView(renderer, orbitCanvas, earth, mars = createMarsGlobe(renderer), orbiter = createMarsOrbiter) {
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 3000);
  const sky = spaceSky(renderer, {
    seed: 136, look: 'rich', size: 128, limit: 7.5, center: [-0.16, 0.12, -1],
    pole: [-0.56, 1, 0], milkyWay: 0.95,
  });
  const sun = star(renderer, 'sun', { quality: 'fast', glare: 0.65, spikeLength: 0.75, flare: 0.28 });
  const key = new THREE.DirectionalLight(0xffead4);
  const rim = new THREE.DirectionalLight(0x9ad4ff, 3.3);
  rim.position.set(1, -0.15, 0.65);
  scene.add(sky.object, sun.object, key, rim, new THREE.HemisphereLight(0xd0eaff, 0x7d8dbb, 1.35));
  let ship;
  return (flight, view, width, height) => {
    renderer.shadowMap.enabled = false;
    const plan = marsTransferPlan(flight);
    const chart = marsTransferMap(flight);
    const focal = Math.max(width, height) * (chart ? 1.8 : 1.06);
    // Keep the lens axis centered for the Sun's diffraction and flare.
    const shift = view.centerY + (view.down - view.up) / 2 - height / 2;
    frame(camera, width, height, height / 2, focal);
    if (!chart) {
      ship ??= orbiter(width, height);
      if (ship.object.parent !== scene) scene.add(ship.object);
    }
    if (ship) ship.object.visible = !chart;
    if (chart) sky.object.rotation.set(0, 0, 0);
    const plot = chart ? drawMarsTransferMap(orbitCanvas, flight, view, plan) :
      track(ship, sky.object, key, flight, plan, view, focal, shift);
    place(sun.object, focal, plot.sun, shift);
    sun.update(flight.elapsed);
    // Slow the day-night cycle for the camera at interplanetary warp.
    const clock = (plan.departureTime + flight.transferTime) / DAY * 0.04;
    function globe(body, point, spin) {
      if (body.object.parent !== scene) scene.add(body.object);
      body.object.visible = true;
      place(body.object, focal, point, shift);
      body.setSun([plot.sun.x - point.x, point.y - plot.sun.y, point.radius * 1.5]);
      body.spinner.rotation.y = spin;
    }
    globe(earth, plot.earth, -0.7 + clock);
    globe(mars, plot.mars, 1.25 + clock * 0.97);
    rigEnvironment(renderer, scene);
    renderer.render(scene, camera);
  };
}
