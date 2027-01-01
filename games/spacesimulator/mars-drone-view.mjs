import * as THREE from 'three';
import { surfaceMaterial } from 'vidgen/surface-maps';
import { texture } from './airfield.mjs';
import { terrainHeight } from './mars-flight.mjs';
import { frame } from './transfer-camera.mjs';
import { targetMarker } from './sights.mjs';
import {
  CORE_DEPTH, HANDOFF_TIME, SCAN_TIME, STRATA, droneClearance, droneTarget, droneWind,
} from './mars-drone.mjs';

const { smoothstep, lerp } = THREE.MathUtils;
const TAU = Math.PI * 2;
const GOLD = 0xffc644, MINT = 0x5effde;
const BODY_CENTER = 0.8;

function aircraft() {
  const body = new THREE.Group();
  const metal = color => surfaceMaterial('alloy', { color, roughness: 0.58, metalness: 0.29 });
  const lamp = color => new THREE.MeshBasicMaterial({ color });
  const shell = metal(0xfff9eb), carbon = metal(0x1b2533), steel = metal(0x98a6bf);
  const solar = metal(0x16448e), enamel = metal(0xe54412), amber = metal(0xffab0a);
  amber.emissive.setHex(0x9b4900);
  const led = lamp(MINT), nav = lamp(0xff4525), glass = lamp(0x092945);
  const cube = new THREE.BoxGeometry(), round = new THREE.CylinderGeometry(1, 1, 1, 16);
  function part(parent, material, x, y, z, width, height, depth, shape = cube) {
    const mesh = new THREE.Mesh(shape, material);
    mesh.scale.set(width, height, depth);
    mesh.position.set(x, y, z);
    mesh.castShadow = mesh.receiveShadow = true;
    parent.add(mesh);
    return mesh;
  }
  part(body, carbon, 0, 0.64, 0, 0.84, 0.26, 1.5);
  part(body, shell, 0, 0.88, 0, 0.97, 0.32, 1.64);
  part(body, enamel, 0, 0.9, 0.58, 1, 0.33, 0.17);
  part(body, steel, 0, 1.06, -0.02, 0.92, 0.05, 1.24);
  for (let i = 0; i < 6; i++) part(body, solar, 0, 1.1, -0.52 + i * 0.2, 0.86, 0.04, 0.18);
  part(body, carbon, 0, 0.64, -0.81, 0.6, 0.4, 0.38);
  part(body, glass, 0, 0.64, -1.02, 0.15, 0.12, 0.15, round).rotation.x = Math.PI / 2;
  part(body, carbon, 0, 0.91, 0.83, 0.64, 0.16, 0.08);
  part(body, led, 0, 0.91, 0.88, 0.46, 0.065, 0.05);
  const blur = new THREE.MeshBasicMaterial({
    color: 0xd4e7fd, side: THREE.DoubleSide, transparent: true, depthWrite: false,
  });
  const disc = new THREE.CircleGeometry(1.3, 48).rotateX(-Math.PI / 2);
  const blades = [];
  for (const sign of [-1, 1]) {
    const x = sign * 1.6;
    part(body, carbon, sign * 0.62, 0.054, 0, 0.098, 0.1, 1.86);
    for (const end of [-1, 1]) {
      part(body, steel, sign * 0.49, 0.32, end * 0.53, 0.076, 0.62, 0.08).rotation.z = sign * 0.43;
      part(body, shell, sign * 0.99, 0.86, end * 0.24, 1.34, 0.13, 0.14).rotation.y = end * sign * 0.36;
    }
    part(body, carbon, x, 0.93, 0, 0.23, 0.38, 0.23, round);
    part(body, enamel, x, 1.05, 0, 0.245, 0.14, 0.245, round);
    part(body, sign < 0 ? nav : led, x, 0.735, 0, 0.13, 0.07, 0.13, round);
    part(body, steel, x, 1.22, 0, 0.066, 0.24, 0.066, round);
    part(body, shell, x, 1.4, 0, 0.13, 0.14, 0.13, round);
    const rotor = new THREE.Group();
    rotor.position.set(x, 1.34, 0);
    for (let i = 0; i < 3; i++) {
      const blade = new THREE.Group();
      blade.rotation.y = TAU * i / 3;
      part(blade, carbon, 0.66, 0, 0, 1.2, 0.037, 0.122).rotation.x = sign * 0.19;
      part(blade, amber, 1.21, 0, 0, 0.18, 0.044, 0.13);
      rotor.add(blade);
    }
    rotor.add(new THREE.Mesh(disc, blur));
    body.add(rotor);
    blades.push(rotor);
  }

  const auger = new THREE.Group();
  part(auger, steel, 0, 0.61, 0, 0.097, 1.24, 0.097, round);
  const helix = [];
  for (let i = 0; i <= 80; i++) {
    const angle = i * TAU / 16;
    helix.push(new THREE.Vector3(0.108 * Math.cos(angle), 0.01 * i, 0.108 * Math.sin(angle)));
  }
  const flutes = metal(0x728198);
  auger.add(new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(helix), 80, 0.03, 6), flutes));
  body.add(auger);
  const tube = new THREE.Group();
  part(tube, amber, 0, 0, 0, 0.155, 1.18, 0.155, round);
  for (const end of [-1, 1]) {
    part(tube, carbon, 0, end * 0.49, 0, 0.171, 0.07, 0.171, round);
    part(tube, led, 0, end * 0.58, 0, 0.162, 0.035, 0.162, round);
  }
  tube.rotation.z = Math.PI / 2;
  body.add(tube);
  return { body, update(flight) {
    const { droneX, droneY, droneAltitude, droneVx, droneVy, droneThrottle, elapsed, handoff } = flight;
    const wind = droneWind(flight);
    const power = smoothstep(droneClearance(flight), 0, 1);
    const bob = 0.046 * power * Math.sin(elapsed * 5);
    body.position.set(droneX, droneAltitude + bob, -droneY);
    body.rotation.set(power * (wind.north * 0.038 - droneVy * 0.024), 0,
      power * (wind.east * 0.043 - droneVx * 0.024));
    blur.opacity = 0.18 * droneThrottle;
    const spin = droneThrottle ? elapsed * 24 : 0.4;
    blades[0].rotation.y = spin;
    blades[1].rotation.y = -spin;
    auger.visible = flight.stage === 'droneDrill';
    auger.position.set(0, -flight.coreDepth * 0.01, 0.65);
    auger.rotation.y = flight.coreDepth * 2.4;
    flutes.emissive.setRGB(flight.drillHeat / 100, 0.04, 0);
    tube.visible = flight.sampleSealed && !flight.sampleDelivered;
    const lower = smoothstep(handoff / HANDOFF_TIME, 0.36, 1);
    tube.position.set(0, 0.57 - lower * 3.2, 0.94 * (1 - lower));
  } };
}

// Paint the survey perimeter onto the local relief. At the lander it marks the receiving deck.
function perimeter(group) {
  const material = new THREE.MeshBasicMaterial({ color: GOLD, side: THREE.DoubleSide });
  const geometry = new THREE.RingGeometry(0.965, 1, 96);
  const ring = new THREE.Mesh(geometry, material);
  let placed = false;
  const original = geometry.attributes.position.clone();
  const cone = new THREE.Mesh(new THREE.ConeGeometry(1, 1, 32, 1, true),
    new THREE.MeshBasicMaterial({ color: MINT, transparent: true, opacity: 0.22, depthWrite: false, side: THREE.DoubleSide }));
  const pulse = new THREE.Mesh(new THREE.RingGeometry(0.95, 1, 48), new THREE.MeshBasicMaterial({ color: MINT }));
  pulse.rotation.x = -Math.PI / 2;
  group.add(ring, cone, pulse);
  return (flight, target) => {
    ring.visible = flight.stage === 'droneOut' || flight.stage === 'droneBack';
    const { x, y, radius } = target;
    if (!placed || ring.position.x !== x || ring.position.z !== -y) {
      placed = true;
      ring.position.set(x, 0, -y);
      const points = geometry.attributes.position;
      for (let i = 0; i < points.count; i++) {
        const east = original.getX(i) * radius, north = original.getY(i) * radius;
        const height = flight.sampleSealed ? 6.8 : terrainHeight(x + east, y + north) + 0.17;
        points.setXYZ(i, east, height, -north);
      }
      points.needsUpdate = true;
      geometry.computeBoundingSphere();
    }
    material.color.setHex(target.inside ? MINT : GOLD);
    cone.visible = pulse.visible = target.inside && flight.stage === 'droneOut';
    if (!cone.visible) return;
    const height = droneClearance(flight), ground = flight.droneAltitude - height;
    cone.position.set(flight.droneX, ground + height / 2, -flight.droneY);
    cone.scale.set(2.2, height, 2.2);
    pulse.position.set(flight.droneX, ground + 0.21, -flight.droneY);
    pulse.scale.setScalar(0.55 + 1.9 * (flight.droneScan / SCAN_TIME));
  };
}

// Camera-space overlays stay within the clear flight area even when touch controls move the HUD.
function overlay(object, camera, focal, x, y, size) {
  const scale = 2 / focal;
  object.position.set(x * scale, y * scale, -2).applyQuaternion(camera.quaternion).add(camera.position);
  object.quaternion.copy(camera.quaternion);
  object.scale.setScalar(size * scale);
  object.renderOrder = 12;
}

function waypoint(group) {
  const map = texture(96, 96, ctx => {
    ctx.beginPath();
    ctx.moveTo(48, 6);
    ctx.lineTo(84, 82);
    ctx.lineTo(48, 66);
    ctx.lineTo(12, 82);
    ctx.closePath();
    ctx.fillStyle = '#ffca49';
    ctx.strokeStyle = '#35211f';
    ctx.lineWidth = 7;
    ctx.lineJoin = 'round';
    ctx.stroke();
    ctx.fill();
  });
  const arrow = new THREE.Mesh(new THREE.PlaneGeometry(), new THREE.MeshBasicMaterial({
    map, transparent: true, depthTest: false, depthWrite: false,
  }));
  group.add(arrow);
  const local = new THREE.Vector3();
  return (flight, target, camera, view, focal) => {
    arrow.visible = !target.inside && flight.droneThrottle > 0;
    if (!arrow.visible) return;
    // Project the bearing at drone height. A nearby point on the ground can appear due south
    // even while the drone still needs to fly north to reach the ring.
    local.set(target.x, flight.droneAltitude + BODY_CENTER, -target.y);
    camera.worldToLocal(local);
    const scale = focal / Math.max(1, -local.z);
    // Leave room for the corners of the rotated sprite on short landscape screens.
    const point = targetMarker({ ...view, scale: view.scale * 1.35 }, local.x * scale, -local.y * scale, 0);
    overlay(arrow, camera, focal, point.x, -point.y, 32 * view.scale);
    arrow.rotateZ(Math.atan2(-point.x, -point.y));
  };
}

function coreDisplay(group) {
  const map = texture(336, 436, () => {});
  map.generateMipmaps = false;
  map.minFilter = THREE.LinearFilter;
  const panel = new THREE.Mesh(new THREE.PlaneGeometry(336 / 436, 1), new THREE.MeshBasicMaterial({
    map, transparent: true, depthTest: false, depthWrite: false,
  }));
  group.add(panel);
  const ctx = map.image.getContext('2d');
  let lastDepth, lastHeat;
  return (flight, camera, focal, x, y, size) => {
    panel.visible = flight.stage === 'droneDrill';
    if (!panel.visible) return;
    overlay(panel, camera, focal, x, y, size);
    const depth = Math.round(flight.coreDepth / CORE_DEPTH * 320), heat = Math.ceil(flight.drillHeat);
    if (depth === lastDepth && heat === lastHeat) return;
    lastDepth = depth;
    lastHeat = heat;
    ctx.clearRect(0, 0, 336, 436);
    ctx.fillStyle = '#071523ea';
    ctx.beginPath();
    ctx.roundRect(0, 0, 336, 436, 20);
    ctx.fill();
    ctx.fillStyle = '#b7eee8';
    ctx.font = 'bold 22px monospace';
    ctx.fillText('CORE  /  CM', 20, 36);
    ctx.fillText('HEAT', 248, 36);
    let top = 60;
    for (const layer of STRATA) {
      const bottom = 60 + layer.bottom / CORE_DEPTH * 320;
      ctx.fillStyle = layer.color;
      ctx.fillRect(22, top, 216, bottom - top);
      ctx.fillStyle = '#43152032';
      for (let i = 0; i < 80; i++) {
        ctx.fillRect(25 + 188 * Math.abs(Math.sin(i * 19)), top + i / 80 * (bottom - top), 6 + i % 21, 2);
      }
      ctx.fillStyle = '#231e2a';
      ctx.fillText(layer.name.toUpperCase(), 42, (top + bottom) / 2 + 7);
      ctx.fillText(layer.bottom, 204, bottom - 5);
      top = bottom;
    }
    const hot = heat >= 76 ? '#ff6333' : '#59fada';
    ctx.fillStyle = '#253447';
    ctx.fillRect(158, 60, 39, depth);
    ctx.fillRect(266, 60, 20, 320);
    ctx.fillStyle = hot;
    ctx.fillRect(266, 380 - 3.2 * heat, 20, 3.2 * heat);
    ctx.fillText(heat + '%', 252, 414);
    ctx.fillStyle = '#effffc';
    ctx.fillRect(258, 298, 36, 4);
    ctx.fillRect(167, 47, 21, depth + 5);
    ctx.fillText(Math.floor(flight.coreDepth) + ' cm', 22, 414);
    ctx.lineWidth = 7;
    ctx.strokeStyle = '#648199';
    ctx.beginPath();
    for (let i = depth + 45; i > 50; i -= 15) {
      ctx.moveTo(161, i);
      ctx.lineTo(193, i + 8);
    }
    ctx.stroke();
    ctx.fillStyle = '#162433';
    ctx.fillRect(154, depth + 48, 46, 16);
    ctx.fillStyle = hot;
    ctx.fillRect(158, depth + 52, 38, 8);
    map.needsUpdate = true;
  };
}

/** Build only after landing. All animation derives from the recorded flight, including drill depth. */
export function createDroneView(scene) {
  const group = new THREE.Group();
  scene.add(group);
  const model = aircraft();
  group.add(model.body);
  const mark = perimeter(group), point = waypoint(group), display = coreDisplay(group);
  return { group, follow(flight, camera, view, width, height) {
    const target = droneTarget(flight);
    model.update(flight);
    mark(flight, target);
    const { droneX, droneY, droneAltitude, sampleSealed } = flight;
    const room = Math.max(1, view.up + view.down);
    const span = Math.max(1, 2 * Math.min(view.left, view.right));
    const portrait = room > span;
    const close = 1 - smoothstep(droneClearance(flight), 0, 3.8);
    const drilling = flight.stage === 'droneDrill';
    const base = 1 - smoothstep(Math.hypot(droneX - flight.x, droneY - flight.y), 5, 23);
    const focal = Math.min(1.13 * span, 1.21 * room);
    const pitch = lerp(sampleSealed ? 0.87 : 0.36, 0.28, close) + 0.22 * base;
    const yaw = 0.78 * close;
    const range = lerp(14.5, drilling && !portrait ? 9.5 : 7.8, close);
    const dx = Math.sin(yaw), dz = Math.cos(yaw);
    const horizontal = range * Math.cos(pitch);
    const shift = drilling && !portrait ? Math.min(0.21 * span, 0.36 * room) * range / focal : 0;
    const x = droneX + dz * shift, z = -droneY - dx * shift;
    camera.position.set(x + horizontal * dx, droneAltitude + BODY_CENTER + range * Math.sin(pitch), z + horizontal * dz);
    camera.rotation.set(-pitch, yaw, 0, 'YXZ');
    const center = drilling && portrait ? 0.23 : 0.5 - base * 0.14;
    frame(camera, width, height, view.centerY - view.up + room * center, focal);
    point(flight, target, camera, { ...view, up: room * center, down: room * (1 - center) }, focal);
    const size = portrait ? Math.min(0.51 * room, span) : Math.min(0.88 * room, 0.43 * span);
    const panelX = portrait ? 0 : Math.min(span * 0.28, room * 0.86);
    display(flight, camera, focal, panelX, portrait ? -room * 0.46 : 0, size);
  } };
}
