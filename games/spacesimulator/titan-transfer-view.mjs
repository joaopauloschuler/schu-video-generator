import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { planet } from 'vidgen/space-bodies';
import { spaceSky } from 'vidgen/space-sky';
import { frame, place, transferShip } from './transfer-camera.mjs';
import { DAY, titanTransferMap, titanTransferPlan } from './titan-transfer.mjs';
import { drawTitanTransferMap } from './titan-transfer-map.mjs';
import { createTitanEntryView } from './titan-entry-view.mjs';

const { smoothstep, degToRad } = THREE.MathUtils;
const globe = (renderer, name) => planet(renderer, name, { quality: 'fast', size: 256 });
export const createTitanGlobe = renderer => globe(renderer, 'titan');
export function createSaturnGlobe(renderer) {
  const saturn = globe(renderer, 'saturn');
  saturn.object.rotation.set(0.35, 0, -0.26, 'ZXY');
  return saturn;
}
export const createTitanOrbiter = (width, height) => transferShip({
  seed: 319, ring: true, engines: 5, spine: 34, foil: 'amber', accent: 0xff6d21,
  detail: Math.min(width, height) > 560 ? 'near' : 'far',
});

// Two dense sheets and a sparse spray of frost inside the Division.
// The local plane expands around the chase camera, independent of the distant globe.
function iceField() {
  const random = rng(412);
  const object = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(1, 0),
    new THREE.MeshStandardMaterial({ roughness: 0.37, flatShading: true }), 1400);
  const chip = new THREE.Object3D();
  const flakes = [];
  object.frustumCulled = false;
  object.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  for (let i = 0; i < object.count; i++) {
    const spray = i % 8 === 0;
    const x = (random() > 0.5 ? 1 : -1) * (spray ? random() * 0.22 : 0.16 + random() ** 2 * 1.3);
    const y = (random() - 0.5) * (spray ? 0.38 : 0.095);
    const size = spray ? 0.004 : 0.002 + 0.04 * random() ** 6;
    flakes.push({ x, y, depth: random(), size, spin: random() * 5 });
    object.setColorAt(i, new THREE.Color(0x71a1ce).lerp(new THREE.Color(0xffefd7), random()));
  }
  function update(f, approach, span, size, focal) {
    const slope = Math.sin(degToRad(f.ringAngle));
    const drop = (1 - approach) * (0.32 + slope);
    const unit = 100 / focal;
    flakes.forEach(({ x, y, depth, size: r, spin }, i) => {
      const z = 5 * ((depth + approach * 1.55) % 1) - 0.8;
      chip.position.set(x * span * unit, (y - drop - z * slope * 0.42) * size * unit, -100 * (1 + z));
      chip.rotation.set(i, spin + approach * spin, f.elapsed * 0.2 + i);
      chip.scale.set(1.3, 0.72, 0.93).multiplyScalar(r * size * unit);
      chip.updateMatrix();
      object.setMatrixAt(i, chip.matrix);
    });
    object.instanceMatrix.needsUpdate = true;
  }
  return { object, update };
}

function track(f, plan, ship, sun, sky, ice, span, size, focal) {
  const { stage, elapsed, ringOffset, homebound } = f;
  const local = stage === 'titanCoast';
  const rings = stage === 'cassiniPass';
  const launch = stage === 'titanLaunch' || stage === 'titanClimb';
  const t = smoothstep(plan.progress ?? 0, 0, 1);
  const point = (x, y, r) => ({ x: x * span, y: y * size, radius: r * size });
  const plot = {};
  const direction = homebound ? -1 : 1;
  let x = 0, y = 0.05, length = 0.47;
  let pitch = -0.14, yaw = direction * (2.35 - 1.08 * t), roll = 0.35 + t * 0.36;
  let throttle = plan.duration ? 1 - smoothstep(plan.progress, 0.02, 0.14) : 0;
  if (rings || local) {
    const approach = rings ? plan.approach : 1 + plan.progress * 1.8;
    const through = smoothstep(approach, 1, 1.36);
    plot.saturn = point(-0.3 - 0.18 * t, -0.04 - 0.22 * approach + t * 0.42, 0.37 + 0.19 * approach - t * 0.68);
    plot.titan = point(0.32, -0.15 + 0.34 * t, 0.035 + 0.31 * t ** 3);
    x = ringOffset * 0.041 * (1 - through);
    y = 0.09 - t * 0.1;
    yaw = 2.92 - through * 1.28;
    pitch = degToRad(f.ringAngle) * (1 - through) - through * 0.15;
    roll = -0.05 * ringOffset + 0.6 * through;
    length = 0.34 + 0.15 * through;
    if (ice?.object.visible) ice.update(f, approach, span, size, focal);
  } else if (launch) {
    plot.saturn = point(-0.27, -0.21, 0.16);
    plot.titan = point(0.08, 1.7 - 0.97 * t, 1.54 - 1.12 * t);
    pitch = -1.41 + 1.25 * t;
    yaw = 1.68 + 0.48 * t;
    x = 0.15 * t;
    y = -0.12 + 0.16 * t;
    length = 0.43 * size / span;
    throttle = stage === 'titanClimb' ? 1 - smoothstep(t, 0.86, 1) : 0;
  } else {
    const distance = homebound ? 1 - t : t;
    plot.earth = point(-0.29 - 0.13 * distance, 0.23, 0.014 + 0.36 * (1 - distance) ** 5);
    plot.saturn = point(0.27, -0.16, 0.025 + 0.24 * distance ** 4);
    if (homebound) plot.titan = point(-0.28, -0.19, 0.016 + 0.24 * distance ** 10);
  }
  sky.rotation.set(-0.13 * t, direction * t * 0.7, 0.06 * roll);
  ship.object.rotation.set(pitch, yaw, roll + 0.09 * Math.sin(elapsed * 0.56), 'YXZ');
  ship.object.position.set(100 * x * span / focal, -100 * y * size / focal, -100);
  ship.object.scale.setScalar(100 * span * length / (ship.size.length * focal));
  ship.update(elapsed, { sun, throttle, rcs: rings && f.lockStarted ? 0.28 : 0 });
  return plot;
}

/** Share Saturn with the low-altitude view and the mothership with pickup. */
export function createTitanTransferView(renderer, canvas, earth, saturn = createSaturnGlobe(renderer),
  titan = createTitanGlobe(renderer), orbiter = createTitanOrbiter) {
  const globes = { saturn, titan, earth };
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 4000);
  const sky = spaceSky(renderer, { seed: 103, look: 'rich', size: 128, limit: 7.5,
    center: [-0.3, 0.1, -1], pole: [0.35, 1, 0], milkyWay: 0.85 });
  const key = new THREE.DirectionalLight(0xffe6c6, 3.8);
  const rim = new THREE.DirectionalLight(0x78bfff, 3.6);
  key.position.set(1, 0.68, 0.55);
  rim.position.set(-1.3, 0.15, -0.35);
  scene.add(sky.object, key, rim, new THREE.HemisphereLight(0xd0e5ff, 0x7d89a6, 1.26));
  let ship, entry, ice;
  return (f, view, width, height) => {
    renderer.shadowMap.enabled = false;
    const plan = titanTransferPlan(f);
    const chart = titanTransferMap(f) && drawTitanTransferMap(canvas, f, view, plan);
    if (f.stage === 'titanShield' || f.stage === 'titanCanopy') {
      entry ??= createTitanEntryView(renderer);
      return entry(f, plan, view, width, height);
    }
    const room = Math.max(1, view.up + view.down);
    const across = Math.max(1, 2 * Math.min(view.left, view.right));
    const focal = Math.max(width, height) * (chart ? 1.82 : 1.08);
    frame(camera, width, height, view.centerY + (view.down - view.up) / 2, focal);
    if (chart) sky.object.rotation.set(0, 0, 0);
    else {
      ship ??= orbiter(width, height);
      if (ship.object.parent !== scene) scene.add(ship.object);
    }
    if (ship?.object.parent === scene) ship.object.visible = !chart;
    const crossing = f.stage === 'cassiniPass' || (f.stage === 'titanCoast' && plan.progress < 0.25);
    if (crossing && !ice) {
      ice = iceField();
      scene.add(ice.object);
    }
    if (ice) ice.object.visible = crossing && !chart;
    const plot = chart || track(f, plan, ship, key.position, sky.object, ice,
      Math.min(across, room * 1.55), Math.min(across, room), focal);
    for (const [name, globe] of Object.entries(globes)) {
      if (globe.object.parent === scene) globe.object.visible = Boolean(plot[name]);
      if (!plot[name]) continue;
      if (globe.object.parent !== scene) scene.add(globe.object);
      globe.object.visible = true;
      place(globe.object, focal, plot[name]);
      if (name === 'saturn') {
        globe.object.rotation.set(0.35, 0, -0.26, 'ZXY');
        globe.object.position.multiplyScalar(1.52);
        globe.object.scale.multiplyScalar(1.52);
      }
      globe.setSun(chart ? [0.8, 0.6, 1.35] : key.position);
      globe.spinner.rotation.y = 1.2 + (name === 'saturn' ? 0.08 : 0.025) * (f.elapsed + f.missionTime / DAY * 0.02);
    }
    rigEnvironment(renderer, scene);
    renderer.render(scene, camera);
  };
}
