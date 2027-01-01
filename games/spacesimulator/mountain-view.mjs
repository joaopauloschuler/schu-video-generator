import * as THREE from 'three';
import { attach, craftKit, rigEnvironment } from 'vidgen/space-craft';
import { asteroid } from 'vidgen/space-phenomena';
import { spaceSky } from 'vidgen/space-sky';
import { APPROACH, BONUS, DEPARTURE, EARTH, SOCKETS, SPEED, committed, encounter, flyby, socketAngle } from './mountain.mjs';
import { drawMountainMap } from './mountain-map.mjs';

const Z = new THREE.Vector3(0, 0, 1);
const smooth = THREE.MathUtils.smoothstep;
const vector = p => new THREE.Vector3(p.x, p.y, p.z);

function booster(kit, kind, color) {
  const tank = kit.hull({ radius: 1.1, length: 1.8, rails: 4, stripe: 0.6, bands: 2 });
  attach(tank, 'aft', kit.engine({ exit: 0.9, length: 1.9, kind }));
  const craft = kit.craft(tank, { occlusion: 0 });
  const lamp = new THREE.PointLight(color, 0, 0.68);
  return { craft, lamp };
}

function mountainModel() {
  const rock = asteroid({ seed: 53, craters: 53, detail: 46, color: 0xb7a28f }).object;
  const kit = craftKit({ seed: 8, accent: 0xf6a947 });
  for (const skin of ['steel', 'aluminium']) kit.materials[skin].metalness = 0.35;
  const root = new THREE.Group();
  root.add(rock);
  const pads = [], anchors = [];
  const support = new THREE.CylinderGeometry(0.13, 0.17, 0.18, 8).rotateX(Math.PI / 2);
  const alloy = new THREE.MeshStandardMaterial({ color: 0x98b5cd, metalness: 0.22 });
  const guide = new THREE.MeshBasicMaterial({ color: 0x84e8ff });
  const rim = new THREE.TorusGeometry(0.125, 0.013, 6, 12);
  for (let i = 0; i < SOCKETS; i++) {
    // Intersect the actual cratered mesh once. Each socket then turns with the body.
    const normal = new THREE.Vector3(Math.cos(socketAngle(i)), Math.sin(socketAngle(i)), 0);
    const ray = new THREE.Raycaster(normal.clone().multiplyScalar(2), normal.clone().negate());
    const [hit] = ray.intersectObject(rock);
    const pad = new THREE.Mesh(support, alloy);
    pad.position.copy(hit.point);
    pad.quaternion.setFromUnitVectors(Z, normal);
    const light = new THREE.Mesh(rim, guide);
    light.position.z = 0.09;
    pad.add(light);
    root.add(pad);
    pads.push(pad);
    anchors.push(pad.position.length());
  }
  const engines = [booster(kit, 'vacuum', 0x66bfff), booster(kit, 'chemical', 0xff8430)];
  for (const { craft, lamp } of engines) {
    craft.object.scale.setScalar(0.105);
    root.add(craft.object, lamp);
  }
  function place({ craft, lamp }, socket, firing, time) {
    craft.object.visible = lamp.visible = socket !== null;
    if (socket === null) return;
    const pad = pads[socket];
    const axis = pad.position.clone().normalize();
    craft.object.position.copy(pad.position).addScaledVector(axis, 0.27);
    craft.object.quaternion.setFromUnitVectors(Z, axis.negate());
    craft.update(time, { throttle: firing ? 1 : 0 });
    lamp.position.copy(craft.object.position);
    lamp.position.z += 0.18;
    lamp.intensity = firing ? 0.22 : 0;
  }
  return { root, anchors, update(flight) {
    root.rotation.z = flight.angle;
    place(engines[0], flight.q, flight.firingQ, flight.elapsed);
    place(engines[1], flight.e, flight.firingE, flight.elapsed);
  } };
}

function targetRing(scene) {
  const target = new THREE.Group();
  const arc = new THREE.TorusGeometry(BONUS.radius / EARTH, 0.004, 6, 12, Math.PI / 7);
  const paint = new THREE.MeshBasicMaterial({ color: 0xffc64a });
  for (let i = 0; i < 12; i++) {
    const piece = new THREE.Mesh(arc, paint);
    piece.rotation.z = i * Math.PI / 6;
    target.add(piece);
  }
  target.position.set(BONUS.x / EARTH, BONUS.y / EARTH, 0);
  scene.add(target);
  return (flight, forecast) => {
    target.visible = committed(flight) && !forecast.hit;
    target.position.z = forecast.point.z / EARTH;
    target.rotation.z = flight.coast * 0.3;
    paint.color.setHex(flight.clearance && forecast.error <= BONUS.radius ? 0x74ffe0 : 0xffc64a);
  };
}

function impact(scene) {
  const flash = document.createElement('canvas');
  flash.width = flash.height = 256;
  const ctx = flash.getContext('2d');
  const light = ctx.createRadialGradient(128, 128, 0, 128, 128, 128);
  for (const [radius, color] of [[0, '#ffffff'], [0.08, '#fffcca'], [0.16, '#ffb338'],
    [0.35, '#ff460590'], [0.7, '#ec140024'], [1, '#c0080000']]) light.addColorStop(radius, color);
  ctx.fillStyle = light;
  ctx.fillRect(0, 0, 256, 256);
  const map = new THREE.CanvasTexture(flash);
  map.colorSpace = THREE.SRGBColorSpace;
  const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map, blending: THREE.AdditiveBlending, depthWrite: false }));
  const blast = new THREE.Group();
  const waves = [0xffecd4, 0xff8a30].map(color => new THREE.Mesh(new THREE.RingGeometry(0.97, 1, 120),
    new THREE.MeshBasicMaterial({ color, transparent: true, depthWrite: false, side: THREE.DoubleSide })));
  blast.add(glow, ...waves);
  scene.add(blast);
  return (point, age) => {
    blast.visible = age >= 0;
    if (!blast.visible) return;
    const normal = point.clone().normalize();
    blast.position.copy(normal);
    blast.quaternion.setFromUnitVectors(Z, normal);
    glow.position.z = 0.015;
    glow.scale.setScalar(0.2 + 1.3 * Math.sqrt(age));
    glow.material.opacity = 1 - age * 0.7;
    // The shock fronts expand along the sphere, dropping behind the limb.
    waves.forEach((wave, i) => {
      const arc = (0.85 - i * 0.36) * age;
      wave.position.z = 1.003 * Math.cos(arc) - 1;
      wave.scale.setScalar(Math.sin(arc));
      wave.material.opacity = (1 - age) ** 2;
    });
  };
}

function frame(camera, width, height, focal, x, y) {
  camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(0.5 * height / focal));
  camera.setViewOffset(width, height, width / 2 - x, height / 2 - y, width, height);
}

function planningView(camera, canvas, model, earth, flight, view, width, height) {
  const chart = drawMountainMap(canvas, flight, view, model.anchors);
  const focal = Math.max(width, height) * 1.6;
  camera.position.set(0, 0, 10);
  camera.rotation.set(0, 0, 0);
  frame(camera, width, height, focal, width / 2, chart.centerY);
  function place(object, p) {
    object.position.set(p.x, -p.y, 0).multiplyScalar(10 / focal);
    object.scale.setScalar(p.radius * 10 / focal);
  }
  place(model.root, chart.rock);
  place(earth, chart.earth);
}

// Swing from behind the asteroid to a broadside view at closest approach.
// Position and crossing time stay in the forecast frame. Enlarge the rock for visibility.
function chase(camera, model, earth, flight, forecast, view, width, height) {
  const { coast, vx, vy } = flight;
  const point = vector(flyby(flight, forecast)).divideScalar(EARTH);
  const back = new THREE.Vector3(-vx, -vy, SPEED).normalize();
  const right = vector(forecast.point).normalize();
  if (!right.lengthSq()) right.set(1, 0, 0);
  const normal = back.clone().cross(right).normalize();
  const sweep = forecast.hit ? 0.48 : 2.64;
  const angle = 0.13 + (sweep - 0.13) * smooth(coast, 3.2, forecast.hit ? APPROACH : 8.3);
  const yaw = THREE.MathUtils.lerp(0.29, forecast.hit ? -0.36 : 0, smooth(coast, 2.4, 5.7));
  const arm = back.clone().multiplyScalar(Math.cos(angle)).addScaledVector(normal, Math.sin(angle));
  const up = arm.clone().cross(right).normalize();
  arm.applyAxisAngle(up, -yaw);
  right.applyAxisAngle(up, -yaw);
  camera.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(right, up, arm));
  camera.position.copy(point).addScaledVector(arm, 2.1);
  const focal = Math.max(12, Math.min(width, 1.3 * (view.up + view.down)));
  const centerY = view.centerY + (view.down - view.up) / 2;
  frame(camera, width, height, focal, width / 2 + 0.205 * focal, centerY + 0.045 * focal);
  earth.position.set(0, 0, 0);
  earth.scale.setScalar(1);
  model.root.position.copy(point);
  model.root.scale.setScalar(Math.min(Math.max(0.025, point.length() - 1), 0.32 - 0.19 * smooth(coast, 1, APPROACH)));
}

export function createMountainView(renderer, canvas, earth) {
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(50, 1, 0.01, 1000);
  const sky = spaceSky(renderer, { size: 128, seed: 36, limit: 7.6, look: 'rich',
    center: [-0.38, 0.11, -1], pole: [0.48, 1, 0], milkyWay: 0.62 });
  const sun = new THREE.DirectionalLight(0xffe1b4, 4.1);
  sun.position.set(1, 0.68, 0.38);
  const rim = new THREE.DirectionalLight(0x84b9ff, 3.8);
  rim.position.set(-1, 0.1, -0.8);
  const model = mountainModel();
  scene.add(sky.object, model.root, sun, rim, new THREE.AmbientLight(0x9ebdff, 0.66));
  const burst = impact(scene);
  const ring = targetRing(scene);
  return (flight, view, width, height) => {
    if (earth.object.parent !== scene) scene.add(earth.object);
    const forecast = encounter(flight);
    const flying = committed(flight);
    const hit = forecast.hit && flight.clearance !== null;
    earth.setSun(sun.position);
    earth.spinner.rotation.y = -0.62 + flight.burns * 0.009 + flight.coast * 0.12;
    model.root.visible = !hit;
    model.update(flight);
    ring(flight, forecast);
    if (flying) chase(camera, model, earth.object, flight, forecast, view, width, height);
    else planningView(camera, canvas, model, earth.object, flight, view, width, height);
    burst(model.root.position, hit ? (flight.coast - APPROACH) / DEPARTURE : -1);
    rigEnvironment(renderer, scene);
    renderer.render(scene, camera);
  };
}
