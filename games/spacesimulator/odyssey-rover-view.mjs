import * as THREE from 'three';
import { surfaceMaterial } from 'vidgen/surface-maps';
import { terrainHeight } from './lunar.mjs';
import { DEPLOY_TIME, LUNAR_SITES, SURVEY_RADIUS, roverTarget, roving } from './odyssey-lunar.mjs';

const { smoothstep, degToRad } = THREE.MathUtils;
const UP = new THREE.Vector3(0, 1, 0);

// One set of finishes for the rover and its removable seismic station.
function hardware() {
  const metal = color => surfaceMaterial('alloy', { color, metalness: 0.28 });
  const lamp = color => new THREE.MeshBasicMaterial({ color });
  const white = metal(0xfaf5e9), gold = metal(0xff9f28), steel = metal(0x5b6373);
  const plain = color => new THREE.MeshStandardMaterial({ color, metalness: 0.28 });
  const rubber = plain(0x161b23), solar = plain(0x214890), glass = plain(0x081d38);
  const mint = lamp(0x5effce), red = lamp(0xff4820), beam = lamp(0xffe6b5);
  const cube = new THREE.BoxGeometry();
  function add(parent, shape, material, x, y, z) {
    const mesh = new THREE.Mesh(shape, material);
    mesh.position.set(x, y, z);
    mesh.castShadow = mesh.receiveShadow = true;
    parent.add(mesh);
    return mesh;
  }
  function box(parent, material, x, y, z, width, height, depth) {
    const part = add(parent, cube, material, x, y, z);
    part.scale.set(width, height, depth);
    return part;
  }
  const rover = new THREE.Group(), body = new THREE.Group();
  rover.add(body);
  box(body, steel, 0, -0.07, 0, 1.18, 0.29, 2.48);
  box(body, white, 0, 0.13, 0, 1.31, 0.25, 2.53);
  box(body, gold, 0, 0.41, 0.17, 1.12, 0.35, 1.98);
  const payload = box(body, gold, 0, 0.33, 1.18, 0.7, 0.48, 0.37);
  box(payload, mint, 0, 0, 0.52, 0.6, 0.12, 0.05);
  box(body, white, 0, 0.6, 0.23, 1.43, 0.08, 1.64);
  for (let i = 0; i < 6; i++) box(body, solar, 0, 0.65, i * 0.26 - 0.42, 1.36, 0.03, 0.24);
  box(body, steel, 0, 0.86, -0.85, 0.11, 1.3, 0.11);
  box(body, white, 0, 1.54, -0.85, 0.72, 0.28, 0.29);
  box(body, glass, 0, 1.54, -1.01, 0.62, 0.21, 0.07);
  box(body, mint, 0, 1.56, -0.69, 0.33, 0.072, 0.03);
  const tire = new THREE.CylinderGeometry(0.35, 0.35, 0.29, 24).rotateZ(Math.PI / 2);
  const hub = new THREE.CylinderGeometry(0.21, 0.21, 0.32, 12).rotateZ(Math.PI / 2);
  const wheels = [];
  for (const sign of [-1, 1]) {
    box(body, beam, sign * 0.48, 0.13, -1.28, 0.28, 0.15, 0.07);
    box(body, red, sign * 0.48, 0.13, 1.28, 0.22, 0.13, 0.07);
    box(body, steel, sign * 0.53, 0.94, 0.92, 0.024, 1.26, 0.024);
    box(body, gold, sign * 0.64, 0.22, 0, 0.14, 0.1, 2.63);
    for (const z of [-1, 0, 1]) {
      const x = sign * 0.95;
      const wheel = add(rover, tire, rubber, x, 0, z);
      add(wheel, hub, white, 0, 0, 0);
      box(wheel, gold, 0, 0, 0, 0.34, 0.1, 0.36);
      const strut = box(rover, steel, 0, 0, 0, 0.11, 1, 0.11);
      wheels.push({ wheel, strut, x, z });
    }
  }
  const station = new THREE.Group();
  add(station, new THREE.CylinderGeometry(0.32, 0.54, 0.55, 8), gold, 0, 0.29, 0);
  box(station, white, 0, 1.24, 0, 0.12, 1.65, 0.12);
  for (const side of [-1, 1]) {
    box(station, solar, side * 0.5, 0.91, 0, 0.85, 0.08, 0.66).rotation.x = 0.41;
  }
  const dish = new THREE.SphereGeometry(0.47, 24, 10, 0, 2 * Math.PI, 2.0, Math.PI);
  white.side = THREE.DoubleSide;
  add(station, dish, white, 0, 2.35, 0).rotation.x = 0.59;
  const signal = add(station, new THREE.SphereGeometry(0.09, 8, 6), mint, 0, 2.38, 0);
  const arm = new THREE.Vector3();
  function update(flight, drop) {
    const { roverX, roverY, roverYaw, wheelTravel, stationInstalled, elapsed } = flight;
    const c = Math.cos(roverYaw), s = Math.sin(roverYaw);
    const y = roverY - 3.15 * (1 - drop);
    rover.position.set(roverX, 1.8 * (1 - drop), -y);
    rover.rotation.y = -roverYaw;
    rover.scale.setScalar(0.5 + 0.5 * drop);
    let lift = 0, pitch = 0, roll = 0;
    for (const { wheel, x, z } of wheels) {
      const h = terrainHeight(roverX + x * c - z * s, y - z * c - x * s);
      lift += h / 6;
      pitch -= z * h / 4;
      roll += Math.sign(x) * h / 5.7;
      wheel.position.y = h + 0.35;
      wheel.rotation.x = -wheelTravel / 0.35;
    }
    body.position.y = lift + 0.79;
    body.rotation.set(Math.atan(pitch), 0, Math.atan(roll));
    for (const { wheel, strut, x, z } of wheels) {
      arm.set(x * 0.48, 0, z * 0.63).applyQuaternion(body.quaternion).add(body.position);
      strut.position.lerpVectors(wheel.position, arm, 0.5);
      arm.sub(wheel.position);
      strut.scale.y = arm.length();
      strut.quaternion.setFromUnitVectors(UP, arm.normalize());
    }
    payload.visible = !stationInstalled;
    station.visible = stationInstalled;
    if (stationInstalled) {
      const { stationX, stationY, installedAt } = flight;
      station.position.set(stationX, terrainHeight(stationX, stationY) - 0.06, -stationY);
      station.scale.y = 0.08 + 0.92 * smoothstep(elapsed - installedAt, 0, 1.1);
      signal.visible = elapsed % 0.8 < 0.56;
    }
    return lift;
  }
  return { rover, station, update };
}

function surveyRing({ x, y }) {
  const points = [];
  for (let i = 0; i <= 96; i++) {
    const angle = i * Math.PI / 48;
    const u = x + SURVEY_RADIUS * Math.cos(angle), v = y + SURVEY_RADIUS * Math.sin(angle);
    points.push(new THREE.Vector3(u, terrainHeight(u, v) + 0.14, -v));
  }
  return new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points), 96, 0.085, 6),
    new THREE.MeshBasicMaterial({ color: 0xffc247 }));
}

function chase(camera, view, height, flight, lift, drop, beacon, turn) {
  const { roverX, roverY, roverYaw, x, y } = flight;
  const room = Math.max(1, view.up + view.down);
  const focal = height / (2 * Math.tan(degToRad(camera.fov) / 2));
  // Tuck in and crane up to clear the lander as the rover rolls off the pad.
  const behind = (roverX - x) * Math.sin(roverYaw) + (roverY - y) * Math.cos(roverYaw);
  const close = 1 - smoothstep(Math.hypot(roverX - x, roverY - y), 6, 14);
  const crane = close * smoothstep(behind, 1, 5);
  const range = 10 - 5 * crane;
  const pitch = 0.28 + 0.58 * crane;
  const yaw = roverYaw - 1.42 * (1 - drop);
  const east = roverX - range * Math.cos(pitch) * Math.sin(yaw);
  const north = roverY - range * Math.cos(pitch) * Math.cos(yaw);
  camera.position.set(east, Math.max(lift + 1.1 + range * Math.sin(pitch),
    terrainHeight(east, north) + 2.6), -north);
  camera.lookAt(roverX, lift + 1.1, -roverY + 2.9 * (1 - drop));
  // Keep the rover at 63% of the clear height. Widen the lens if the top
  // of the camera-facing diamond would cross the HUD on approach.
  let lens = range * Math.max(1, Math.min(view.left * 1.45, room * 0.78)) / 6.35;
  const aligned = drop * smoothstep(Math.cos(turn), 0.4, 0.9);
  if (aligned) {
    const point = camera.worldToLocal(beacon.position.clone());
    const top = point.y + 0.55 * beacon.scale.y;
    if (top > 0 && point.z < 0) {
      const fit = 0.58 * room * -point.z / top;
      lens += aligned * Math.min(0, fit - lens);
    }
  }
  return { shift: (view.up - view.down) / 2 - 0.13 * room, zoom: lens / focal };
}

export function createRoverView(environment) {
  const group = new THREE.Group();
  const model = hardware();
  const rings = LUNAR_SITES.map(surveyRing);
  const guide = new THREE.MeshBasicMaterial({ color: 0xffcc53, transparent: true, depthTest: false });
  const beacon = new THREE.Mesh(new THREE.TorusGeometry(0.47, 0.074, 6, 4), guide);
  beacon.renderOrder = 8;
  group.add(...rings, model.rover, model.station, beacon);
  environment.add(group);
  return { group, follow(flight, camera, view, height) {
    const driving = roving(flight);
    const drop = smoothstep(flight.elapsed - flight.deployedAt, 0, DEPLOY_TIME);
    const lift = model.update(flight, drop);
    rings.forEach((ring, i) => ring.visible = !flight.stationInstalled && flight.lunarSite === i);
    beacon.visible = driving;
    if (!driving) return;
    const target = roverTarget(flight);
    // Keep the marker above the lander or the rover mast even inside the ring.
    const altitude = Math.max(lift + 3.8,
      terrainHeight(target.x, target.y) + (flight.stationInstalled ? 6.9 : 2.8));
    beacon.position.set(target.x, altitude +
      0.065 * target.distance + 0.16 * Math.sin(flight.elapsed * 4), -target.y);
    beacon.scale.setScalar(0.71 + target.distance * 0.048);
    guide.color.setHex(target.inside ? 0x5effcf : 0xffc247);
    const framing = chase(camera, view, height, flight, lift, drop, beacon, target.turn);
    beacon.quaternion.copy(camera.quaternion);
    return framing;
  } };
}
