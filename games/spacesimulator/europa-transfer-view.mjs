import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { planet } from 'vidgen/space-bodies';
import { star } from 'vidgen/space-light';
import { spaceSky } from 'vidgen/space-sky';
import { frame, place, transferShip } from './transfer-camera.mjs';
import { DAY, europaTransferMap, europaTransferPlan } from './europa-transfer.mjs';
import { drawEuropaTransferMap } from './europa-transfer-map.mjs';

const smooth = THREE.MathUtils.smoothstep;
const globe = (renderer, name) => planet(renderer, name, { quality: 'fast', size: 256 });
export const createEuropaGlobe = renderer => globe(renderer, 'europa');
export const createJupiterGlobe = renderer => globe(renderer, 'jupiter');
export const createEuropaOrbiter = (width, height) => transferShip({
  seed: 172, ring: true, spine: 33, engines: 5, accent: 0x14bdc4, foil: 'gold',
  detail: Math.min(width, height) < 600 ? 'far' : 'near',
});

// The tracking camera compresses the cruise and expands close encounters.
// Keep the foreground moons at a different depth from Jupiter.
function track(ship, sky, sun, key, flight, plan, view, focal, shift) {
  const { elapsed, homebound, stage, coastSeconds } = flight;
  const { from, to, route, pass, progress = 1 } = plan;
  const height = Math.max(1, view.up + view.down);
  const width = 2 * Math.min(view.left, view.right);
  const span = Math.min(width, height * 1.65), size = Math.min(height, width);
  const mid = smooth(progress, 0, 1);
  const turn = pass ? smooth(progress, 0.65, 1) : 0;
  const direction = homebound ? -1 : 1;
  const far = stage === 'jupiterCruise' ? mid : stage === 'terraCoast' ? 1 - mid : 1;
  const point = (x, y, radius) => ({ x: x * span, y: y * size, radius: radius * size });
  const plot = {};
  if (route || stage === 'europaCapture') {
    const t = homebound ? 1 - mid : mid;
    plot.jupiter = point(-0.15 - 0.19 * t, -0.46 + 0.28 * t, 0.43 + 0.07 * t);
    plot.ganymede = point(-0.34 - 0.3 * t, 0.17, 0.24 * (1 - smooth(t, 0, 0.55)) + 0.018);
    plot.europa = point(0.35 - 0.08 * t, -0.17 + t * 0.35, 0.025 + 0.34 * t ** 3);
  } else {
    plot[from] = point(-0.32 - 0.26 * mid, 0.18 + 0.26 * mid, 0.018 + 0.29 * (1 - mid) ** 6);
    if (pass) {
      // Sweep under the limb, banking the camera through the measured turn.
      const close = Math.exp(-(((progress - 0.86) / 0.12) ** 2));
      plot[to] = point(0.37 - 0.68 * turn, -0.18 + 0.55 * close, 0.032 + 0.62 * close);
    } else {
      plot[to] = point(0.37 - mid * 0.07, 0.17, 0.02 + 0.22 * mid ** 4);
      plot.jupiter = point(-0.26, -0.2, 0.018 + 0.44 * far ** 4);
    }
  }
  const local = !pass && far > 0;
  const light = point(0.22 - 0.25 * mid, -0.37, local ? 0.028 - far * 0.022 : 0.03);
  place(sun.object, focal, light, shift);
  sun.update(elapsed);
  key.position.set(1.3, 0.8, 0.24);
  key.intensity = local ? 4.8 - far * 2.4 : 5.2;
  const bank = turn * (pass?.angle ?? 0);
  sky.rotation.set(-0.1 * mid, direction * (0.65 * mid + bank), bank * 0.3);
  const yaw = direction * (2.43 - 1.27 * mid - 0.35 * bank);
  const roll = 0.5 - bank + 0.15 * Math.sin(elapsed * 0.46);
  ship.object.rotation.set(0.23 * direction, yaw, roll, 'YXZ');
  const unit = 100 / focal;
  ship.object.position.set(unit * span * (mid - 0.5) * 0.19, -unit * (shift + size * 0.035), -100);
  ship.object.scale.setScalar(unit * span * (0.52 + 0.08 * Math.sin(mid * Math.PI)) / ship.size.length);
  const firing = plan.duration ? 1 - smooth(coastSeconds / plan.duration, 0, 0.13) : 0;
  ship.update(elapsed, { sun: key.position, throttle: firing, rcs: 4 * turn * (1 - turn) });
  return plot;
}

/** Share the two Jovian globes with the lander view and the orbiter with docking. */
export function createEuropaTransferView(renderer, canvas, earth, jupiter = createJupiterGlobe(renderer),
  europa = createEuropaGlobe(renderer), orbiter = createEuropaOrbiter) {
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 3000);
  const sky = spaceSky(renderer, {
    seed: 214, look: 'rich', size: 128, limit: 7.5, center: [-0.05, 0.35, -1],
    pole: [-0.42, 1, 0], milkyWay: 0.8,
  });
  const sun = star(renderer, 'sun', { quality: 'fast', glare: 0.52, spikeLength: 0.7, flare: 0.14 });
  const key = new THREE.DirectionalLight(0xffeddb);
  const rim = new THREE.DirectionalLight(0x75bfff, 3.8);
  rim.position.set(-1, -0.15, 0.6);
  scene.add(sky.object, sun.object, key, rim, new THREE.HemisphereLight(0xcfe8ff, 0x8791b0, 1.25));
  const globes = { earth, jupiter, europa };
  let ship;
  return (flight, view, width, height) => {
    renderer.shadowMap.enabled = false;
    const plan = europaTransferPlan(flight);
    const chart = europaTransferMap(flight);
    const focal = Math.max(width, height) * (chart ? 1.9 : 1.12);
    const shift = view.centerY + (view.down - view.up) / 2 - height / 2;
    frame(camera, width, height, height / 2, focal);
    if (chart) sky.object.rotation.set(0, 0, 0);
    else {
      ship ??= orbiter(width, height);
      if (ship.object.parent !== scene) scene.add(ship.object);
    }
    if (ship) ship.object.visible = !chart;
    sun.object.visible = !chart;
    const plot = chart ? drawEuropaTransferMap(canvas, flight, view, plan) :
      track(ship, sky.object, sun, key, flight, plan, view, focal, shift);
    for (const body of Object.values(globes)) {
      if (body.object.parent === scene) body.object.visible = false;
    }
    for (const [name, point] of Object.entries(plot)) {
      const body = globes[name] ??= globe(renderer, name);
      if (body.object.parent !== scene) scene.add(body.object);
      body.object.visible = true;
      place(body.object, focal, point, shift);
      const depth = name === 'jupiter' ? 1.55 : 0.8;
      body.object.position.multiplyScalar(depth);
      body.object.scale.multiplyScalar(depth);
      body.setSun([1.2, 0.8, chart ? 1.6 : 0.65]);
      const spin = name === 'jupiter' ? 0.09 : 0.025;
      body.spinner.rotation.y = 1.6 + spin * (flight.missionTime / DAY * 0.02 + flight.elapsed);
    }
    rigEnvironment(renderer, scene);
    renderer.render(scene, camera);
  };
}
