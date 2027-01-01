import * as THREE from 'three';
import { craft, rigEnvironment } from 'vidgen/space-craft';
import { effects } from 'vidgen/space-effects';
import { spaceSky } from 'vidgen/space-sky';
import { frame, place } from './transfer-camera.mjs';
import { createMarsGlobe } from './mars-transfer-view.mjs';
import { CHUTE, climbPower, marsFlying, marsLanding, terrainHeight } from './mars-flight.mjs';
import { createMarsSite } from './mars-site.mjs';

const { smoothstep, degToRad, lerp } = THREE.MathUtils;
const TAU = Math.PI * 2;

function lander() {
  const ship = craft('lander', { seed: 136, foil: 'pale', accent: 0xe94c26, legs: 4 });
  for (const skin of ['aluminium', 'foil', 'foil-silver', 'steel']) ship.materials[skin].metalness = 0.39;
  ship.object.rotation.set(-Math.PI / 2, 0, 0.65);
  const body = new THREE.Group();
  body.add(ship.object);
  return { body, height: ship.size.length, update: flight => ship.update(flight.elapsed, { throttle: flight.throttle }) };
}

function aeroshell(renderer, scene) {
  const shell = new THREE.Group();
  function layer(geometry, y, color) {
    const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color }));
    mesh.position.y = y;
    shell.add(mesh);
  }
  layer(new THREE.CylinderGeometry(1.38, 5.2, 4.7, 40), -0.07, 0xedece3);
  layer(new THREE.CylinderGeometry(1.41, 1.41, 0.22, 32), 2.31, 0x1c2938);
  layer(new THREE.CylinderGeometry(3.21, 3.68, 0.57, 40), -0.25, 0xe84a20);
  layer(new THREE.CylinderGeometry(5.24, 5.24, 0.36, 64), -2.57, 0x2d303a);
  layer(new THREE.CylinderGeometry(5.14, 2.32, 1.07, 64), -3.27, 0x502e29);
  for (let i = 0; i < 12; i++) {
    const angle = TAU * i / 12;
    const seam = new THREE.Mesh(new THREE.BoxGeometry(0.085, 6, 0.09),
      new THREE.MeshStandardMaterial({ color: 0x878289 }));
    seam.rotation.set(-0.68, angle, 0, 'YXZ');
    seam.position.set(3.3 * Math.sin(angle), 0, 3.3 * Math.cos(angle));
    shell.add(seam);
  }
  const glow = effects(shell, {
    scaleHeight: 10800, shape: { center: [0, -0.82, 0], radii: [5.26, 3.6, 5.26] },
    reentry: { shock: renderer.extensions.has('EXT_color_buffer_float'), skin: true,
      trail: false, head: false, length: 2.3, level: 2 },
  });
  // Vidgen builds the wake on a reversed longitudinal axis.
  glow.parts.wake.geometry.index.array.reverse();
  scene.add(shell, glow.object);
  return { shell, update(flight) {
    const { altitude, speed, sink, bank, heat, elapsed } = flight;
    shell.rotation.set(0.34 + 0.005 * bank, degToRad(-bank), 1.22 + 0.08 * Math.sin(elapsed * 1.7), 'ZXY');
    glow.update(elapsed, { height: altitude, heating: heat, velocity: [speed, -sink, -0.26 * speed] });
  } };
}

function orbitView(renderer, mars) {
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 4500);
  const sky = spaceSky(renderer, { seed: 136, look: 'rich', size: 128, limit: 7.5 });
  const key = new THREE.DirectionalLight(0xffe6c6, 4.9);
  key.position.set(-0.94, 0.53, 0.42);
  const rim = new THREE.DirectionalLight(0x9bdcff, 3.5);
  rim.position.set(1, 0.2, -0.46);
  scene.add(sky.object, key, rim, new THREE.HemisphereLight(0xc3deff, 0xf3834d, 1.6));
  let capsule;
  return (flight, view, width, height, ship) => {
    const entry = flight.stage === 'marsEntry';
    renderer.shadowMap.enabled = false;
    if (mars.object.parent !== scene) scene.add(mars.object);
    mars.object.visible = true;
    const span = Math.max(1, Math.min(view.up + view.down, view.left * 2, view.right * 2));
    const focal = Math.max(width, height) * 1.48;
    frame(camera, width, height, view.centerY + (view.down - view.up) / 2, focal);
    const progress = entry ? 1 - flight.altitude / 72000 : flight.altitude / 250000;
    const radius = span * (entry ? 1.7 + 1.7 * progress : 2.2 - 1.37 * progress);
    const edge = span * (entry ? 0.16 - 0.44 * progress : 0.04 + 0.19 * progress);
    place(mars.object, focal, { radius, x: -0.18 * span, y: edge + radius });
    mars.setSun(key.position);
    mars.spinner.rotation.y = entry ? 1.1 + flight.distance / 550000 : 1.7 + flight.climbTime * 0.19;
    sky.object.rotation.y = progress * 0.27;
    if (entry) {
      capsule ??= aeroshell(renderer, scene);
      capsule.shell.visible = true;
      capsule.shell.position.set(2.4, -0.45, -24 * focal / span);
      capsule.update(flight);
    } else {
      if (capsule) capsule.shell.visible = false;
      if (ship.body.parent !== scene) scene.add(ship.body);
      ship.body.visible = true;
      const power = climbPower(flight);
      ship.body.position.set(-1.65 + power * 3, 1.28, -22 * focal / span);
      ship.body.rotation.set(-0.31, 0.27 + power * 0.8, -1.5 * smoothstep(power, 0, 0.84), 'ZXY');
      ship.update(flight);
    }
    rigEnvironment(renderer, scene);
    renderer.render(scene, camera);
  };
}

// A reefed disk canopy with scalloped gores, an open vent and separate suspension lines.
function parachute() {
  const canopy = new THREE.Group();
  const fabric = new THREE.PlaneGeometry(1, 1, 24 * 5, 16);
  const { position, uv } = fabric.attributes;
  const colors = new THREE.BufferAttribute(new Float32Array(position.count * 3), 3);
  const red = new THREE.Color(0xe43415), ivory = new THREE.Color(0xfff6df);
  for (let i = 0; i < position.count; i++) {
    const u = uv.getX(i), v = uv.getY(i);
    const angle = TAU * u;
    const t = 0.12 + (1 - v) * 1.48;
    const size = 8.5 + 0.5 * Math.sin(12 * angle) ** 2;
    const r = size * Math.sin(t);
    position.setXYZ(i, r * Math.cos(angle), 14 + size * Math.cos(t) * 0.83, -r * Math.sin(angle));
    const color = v < 0.15 || v > 0.86 || Math.floor(u * 12) % 2 ? red : ivory;
    colors.setXYZ(i, color.r, color.g, color.b);
  }
  fabric.setAttribute('color', colors);
  fabric.computeVertexNormals();
  const lines = [];
  for (let i = 0; i < 24; i++) {
    const a = i * TAU / 24;
    const x = Math.cos(a), z = Math.sin(a);
    lines.push(x * 0.94, -0.35, z * 0.94, x * 8.5, 13.8, z * 8.5);
  }
  const cords = new THREE.BufferGeometry();
  cords.setAttribute('position', new THREE.Float32BufferAttribute(lines, 3));
  canopy.add(new THREE.Mesh(fabric, new THREE.MeshStandardMaterial({
    vertexColors: true, side: THREE.DoubleSide, emissive: 0x351b14,
  })), new THREE.LineSegments(cords, new THREE.LineBasicMaterial({ color: 0xfff5e1 })));
  return canopy;
}

// Keep north up the screen. Fit the full braking marker, landing zone and all
// four feet even when the controls leave only a narrow strip in landscape.
function landingCamera(camera, view, focal, body, marker) {
  const { x, y, z } = body.position;
  const pitch = degToRad(26 - smoothstep(y, 4, 38) * 18);
  const s = Math.sin(pitch), c = Math.cos(pitch);
  const w = 0.9 * Math.min(view.left, view.right);
  const h = 0.46 * (view.up + view.down);
  let range = 15;
  function fit(east, height, south, size) {
    const vertical = height * c - south * s;
    const depth = height * s + south * c;
    range = Math.max(range, depth + size + focal * Math.max(
      (Math.abs(east) + size) / Math.max(1, w), (Math.abs(vertical) + size) / Math.max(1, h)));
  }
  fit(x / 2, y / 2, z / 2, 4.6);
  fit(marker.x - x / 2, marker.y - y / 2, marker.z - z / 2, 2.3);
  for (const sign of [-1, 1]) fit(-x / 2, -y / 2, sign * 9.2 - z / 2, 0.2);
  fit(Math.abs(x / 2) + 9.2, -y / 2, -z / 2, 0.2);
  camera.position.set(x / 2, y / 2 + range * s, z / 2 + range * c);
  camera.rotation.set(-pitch, 0, 0);
}

function surfaceView(renderer, ship, createDroneView) {
  const site = createMarsSite();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 4100);
  const canopy = parachute();
  const marker = new THREE.Mesh(new THREE.RingGeometry(1.3, 1.81, 4),
    new THREE.MeshBasicMaterial({ color: 0xffcb43, transparent: true, depthTest: false, depthWrite: false }));
  marker.renderOrder = 8;
  site.scene.add(canopy, marker);
  let drone;
  return (flight, view, width, height) => {
    const { x, y, ax, ay, altitude, stage, chuteTime } = flight;
    const flyingDrone = !marsFlying(flight);
    const underChute = stage === 'marsChute' && altitude >= CHUTE.cut;
    const { body } = ship;
    if (body.parent !== site.scene) site.scene.add(body);
    renderer.shadowMap.enabled = altitude < 80;
    const span = Math.max(1, Math.min(view.up + view.down, view.left * 2, view.right * 2));
    const focal = Math.max(0.72 * height, 0.94 * Math.min(width, height));
    camera.zoom = 1;
    frame(camera, width, height, view.centerY + (view.down - view.up) / 2, focal);
    const shown = altitude <= 120 ? altitude : 120 + 100 * Math.log1p((altitude - 120) / 100);
    body.position.set(x, shown + ship.height / 2, -y);
    const swing = underChute ? 0.086 * Math.sin(chuteTime * 2.6) : 0;
    body.rotation.set(-ay * 0.041, 0, -ax * 0.041 + swing);
    ship.update(flight);
    canopy.visible = underChute;
    if (underChute) {
      const open = smoothstep(chuteTime, 0, 1.25);
      canopy.scale.set(0.2 + open * 0.8, 0.08 + 0.92 * smoothstep(chuteTime, 0, 0.6), 0.2 + open * 0.8);
      canopy.position.set(x, shown + ship.height, -y);
      canopy.rotation.z = swing;
    }
    marker.visible = stage === 'marsDescent';
    if (flyingDrone) drone ??= createDroneView(site.scene);
    if (drone) drone.group.visible = flyingDrone;
    if (flyingDrone) drone.follow(flight, camera, view, width, height);
    else if (stage === 'marsDescent') {
      const { stopX, stopY } = marsLanding(flight);
      marker.position.set(stopX, terrainHeight(stopX, stopY) + 0.23, -stopY);
      marker.rotation.x = -Math.PI / 2;
      landingCamera(camera, view, focal, body, marker.position);
    } else {
      const lifting = stage === 'marsLift';
      const pitch = lifting ? lerp(0.18, -0.29, smoothstep(altitude, 1, 86)) :
        0.24 + 0.55 * smoothstep(altitude, 400, 9000);
      const range = (underChute ? 36 : 20) * focal / span;
      camera.position.copy(body.position);
      camera.position.y += range * Math.sin(pitch) + (underChute ? 10 : 0);
      camera.position.z += range * Math.cos(pitch);
      camera.rotation.set(-pitch, 0, 0);
    }
    site.update(flight, camera, flyingDrone ? flight.droneX : x, flyingDrone ? flight.droneY : y);
    rigEnvironment(renderer, site.scene);
    renderer.render(site.scene, camera);
  };
}

/** Draw Mars flight or drone stages. The drone factory receives the surface scene
 * and returns {group, follow(flight, camera, view, width, height)} for its own camera. */
export function createMarsFlightView(renderer, mars, createDroneView) {
  let ship, orbital, surface;
  return (flight, view, width, height) => {
    const entering = flight.stage === 'marsEntry';
    if (!entering) ship ??= lander();
    if (entering || flight.stage === 'marsClimb' || flight.stage === 'marsOrbit') {
      orbital ??= orbitView(renderer, mars ?? createMarsGlobe(renderer));
      if (ship) ship.body.visible = !entering;
      orbital(flight, view, width, height, ship);
    } else {
      ship.body.visible = true;
      surface ??= surfaceView(renderer, ship, createDroneView);
      surface(flight, view, width, height);
    }
  };
}
