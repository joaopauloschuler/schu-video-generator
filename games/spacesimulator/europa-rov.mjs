import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { texture } from './airfield.mjs';
import { VENT, subTether } from './europa-ocean.mjs';
import { SAMPLE_SECONDS, armTarget } from './europa-sub.mjs';

const TAU = Math.PI * 2;
const up = new THREE.Vector3(0, 1, 0), bow = new THREE.Vector3(0, 0, -1);
const metal = color => new THREE.MeshStandardMaterial({ color, metalness: 0.32, roughness: 0.36 });
const light = color => new THREE.MeshBasicMaterial({ color });
const steel = metal(0xbcdae1), carbon = metal(0x192c43), saffron = metal(0xffa916), white = metal(0xf3ffff);
const aqua = light(0x73fff4), amber = light(0xffbd3b);

function part(parent, geometry, material, x = 0, y = 0, z = 0) {
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set(x, y, z);
  parent.add(mesh);
  return mesh;
}

function rod(parent, material, radius, length, x, y, z, axis = 'y') {
  const mesh = part(parent, new THREE.CylinderGeometry(radius, radius, length, 20), material, x, y, z);
  if (axis !== 'y') mesh.rotation[axis === 'x' ? 'z' : 'x'] = TAU / 4;
  return mesh;
}

function span(mesh, a, b) {
  mesh.position.lerpVectors(a, b, 0.5);
  const delta = b.clone().sub(a);
  mesh.scale.y = delta.length();
  mesh.quaternion.setFromUnitVectors(up, delta.normalize());
}

// Bake static fittings together by finish. The rotors, lamp gimbals and
// sampler joints keep their pivots.
function bake(group) {
  const batches = new Map();
  for (const mesh of group.children) {
    mesh.updateMatrix();
    const geometry = mesh.geometry.index ? mesh.geometry.toNonIndexed() : mesh.geometry;
    geometry.applyMatrix4(mesh.matrix);
    if (!batches.has(mesh.material)) batches.set(mesh.material, []);
    batches.get(mesh.material).push(geometry);
  }
  group.clear();
  for (const [material, meshes] of batches) part(group, mergeGeometries(meshes), material);
}

function thruster(hull, fittings, x) {
  const y = -0.115;
  const rotor = new THREE.Group();
  rotor.position.set(x, y, 0.745);
  hull.add(rotor);
  rod(fittings, carbon, 0.237, 0.36, x, y, 0.537, 'z');
  rod(fittings, steel, 0.244, 0.045, x, y, 0.633, 'z');
  part(fittings, new THREE.TorusGeometry(0.218, 0.026, 8, 28), steel, x, y, 0.737);
  part(fittings, new THREE.TorusGeometry(0.192, 0.009, 6, 28), aqua, x, y, 0.736);
  rod(fittings, saffron, 0.052, 0.11, x, y, 0.748, 'z');
  for (let i = 0; i < 6; i++) {
    const angle = TAU * i / 6;
    const blade = part(rotor, new THREE.BoxGeometry(0.13, 0.054, 0.019), steel,
      0.115 * Math.cos(angle), 0.115 * Math.sin(angle), 0);
    blade.rotation.set(0.54, 0, angle + 0.24, 'ZXY');
  }
  bake(rotor);
  return rotor;
}

function vehicle(hull, lamps, axes, glow, serial) {
  const fittings = new THREE.Group();
  hull.add(fittings);
  const decks = [], rotors = [];
  rod(fittings, white, 0.302, 1.26, 0, -0.015, 0.04, 'z');
  rod(fittings, steel, 0.30, 0.13, 0, -0.015, 0.66, 'z');
  rod(fittings, carbon, 0.27, 0.08, 0, -0.015, 0.718, 'z');
  for (const z of [-0.48, 0.4]) {
    rod(fittings, carbon, 0.327, 0.071, 0, -0.015, z, 'z');
    rod(fittings, steel, 0.045, 1.39, 0, -0.305, z, 'x');
  }
  const lens = part(fittings, new THREE.SphereGeometry(0.233, 20, 12), carbon, 0, -0.015, -0.58);
  lens.scale.z = 0.77;
  rod(fittings, aqua, 0.073, 0.13, 0, -0.015, -0.7, 'z');
  const label = texture(256, 96, ctx => {
    ctx.fillStyle = '#091d37';
    ctx.fillRect(0, 0, 256, 96);
    ctx.font = 'bold 82px monospace';
    ctx.fillStyle = '#faffff';
    ctx.fillText(serial, 26, 78);
  });
  part(fittings, new THREE.PlaneGeometry(0.39, 0.147), new THREE.MeshBasicMaterial({ map: label }), 0, 0.005, 0.76);
  for (const sign of [-1, 1]) {
    const x = sign * 0.51;
    const nav = light(sign < 0 ? 0xff5237 : 0x54fbd2);
    part(fittings, new RoundedBoxGeometry(0.42, 0.343, 1.45, 2, 0.128), saffron, x, 0.255, -0.018);
    part(fittings, new RoundedBoxGeometry(0.36, 0.21, 0.16, 1, 0.04), saffron, x, 0.245, 0.66);
    part(fittings, new THREE.BoxGeometry(0.24, 0.042, 0.026), nav, x, 0.254, 0.75);
    for (const z of [-0.41, 0.36]) {
      part(fittings, new RoundedBoxGeometry(0.435, 0.355, 0.081, 1, 0.035), carbon, x, 0.252, z);
      rod(fittings, steel, 0.033, 0.79, sign * 0.675, -0.088, z);
      rod(fittings, steel, 0.063, 0.105, sign * 0.675, -0.344, z);
    }
    rod(fittings, carbon, 0.057, 1.44, sign * 0.675, -0.49, 0, 'z');
    rod(fittings, steel, 0.145, 1.05, x, -0.098, -0.105, 'z');
    rod(fittings, carbon, 0.16, 0.53, x, -0.098, -0.016, 'z');
    rod(fittings, steel, 0.025, 1.09, sign * 0.74, 0.083, -0.08, 'z');
    rotors.push(thruster(hull, fittings, x));
    const head = new THREE.Group();
    head.position.set(sign * 0.723, 0.155, -0.645);
    hull.add(head);
    rod(head, carbon, 0.137, 0.248, 0, 0, 0, 'z');
    rod(head, steel, 0.143, 0.071, 0, 0, -0.106, 'z');
    rod(head, light(0xebffff), 0.121, 0.017, 0, 0, -0.145, 'z');
    const glare = new THREE.Sprite(new THREE.SpriteMaterial({ map: glow, color: 0x64edff, transparent: true,
      blending: THREE.AdditiveBlending, depthWrite: false }));
    glare.position.z = -0.22;
    glare.scale.setScalar(1.46);
    head.add(glare);
    decks.push(head);
  }
  part(fittings, new RoundedBoxGeometry(0.8, 0.11, 0.55, 1, 0.05), steel, 0, 0.321, 0.19);
  for (const [r, y, mat] of [[0.169, 0.407, carbon], [0.151, 0.489, saffron], [0.089, 0.548, aqua]]) {
    rod(fittings, mat, r, 0.08, 0, y, 0.22);
  }
  bake(fittings);
  return (f, pose) => {
    const tilt = pose.pitch * 0.4;
    hull.rotation.set(-tilt, -pose.yaw, -f.subVx * 0.014, 'YXZ');
    const speed = Math.hypot(f.subVx, f.subVy, f.subSink);
    for (const [i, head] of decks.entries()) {
      head.rotation.set(tilt - pose.pitch, (i ? -1 : 1) * 0.14, 0, 'YXZ');
      rotors[i].rotation.z = (i ? -1 : 1) * (f.elapsed * 3 + speed * 7);
      head.localToWorld(lamps[i].set(0, 0, -0.15));
      axes[i].copy(bow).transformDirection(head.matrixWorld);
    }
  };
}

function cable(scene) {
  const jacket = light(0xffc15c);
  const pieces = Array.from({ length: 3 }, () => rod(scene, jacket, 0.012, 1));
  const trace = new THREE.Line(new THREE.BufferGeometry().setFromPoints(Array.from({ length: 4 }, () => new THREE.Vector3())),
    new THREE.LineBasicMaterial({ color: 0xffde8a }));
  trace.frustumCulled = false;
  scene.add(trace);
  return (f, hull) => {
    const { points, taut } = subTether(f);
    const anchors = points.map(p => new THREE.Vector3(p.x, -p.depth, -p.y));
    hull.localToWorld(anchors.at(-1).set(0, 0.56, 0.22));
    jacket.color.setHex(taut ? 0xff5938 : 0xffbf4f);
    trace.material.color.copy(jacket.color);
    for (const [i, p] of anchors.entries()) trace.geometry.attributes.position.setXYZ(i, p.x, p.y, p.z);
    trace.geometry.attributes.position.needsUpdate = true;
    trace.geometry.setDrawRange(0, anchors.length);
    for (const [i, section] of pieces.entries()) {
      section.visible = i + 1 < anchors.length;
      if (section.visible) span(section, anchors[i], anchors[i + 1]);
    }
  };
}

function actuator(arm) {
  const link = new THREE.Group();
  arm.add(link);
  rod(link, carbon, 0.092, 1, 0, 0, 0);
  rod(link, saffron, 0.124, 0.49, 0, -0.18, 0);
  rod(link, steel, 0.098, 0.31, 0, 0.24, 0);
  for (const y of [-0.39, -0.32, 0.038]) rod(link, carbon, 0.128, 0.028, 0, y, 0);
  rod(link, steel, 0.028, 0.89, 0.127, 0, 0);
  bake(link);
  const joint = new THREE.Group();
  arm.add(joint);
  rod(joint, carbon, 0.18, 0.302, 0, 0, 0, 'x');
  rod(joint, steel, 0.128, 0.32, 0, 0, 0, 'x');
  rod(joint, aqua, 0.062, 0.329, 0, 0, 0, 'x');
  bake(joint);
  return (a, b) => {
    joint.position.copy(a);
    span(link, a, b);
  };
}

function sampler(scene, hull) {
  const arm = new THREE.Group(), vial = new THREE.Group();
  scene.add(arm, vial);
  const upper = actuator(arm), forearm = actuator(arm);
  rod(vial, steel, 0.055, 0.18, 0, 0.09, 0);
  rod(vial, carbon, 0.21, 0.84, 0, 0.6, 0);
  const glass = new THREE.MeshPhongMaterial({ color: 0xbcfaff, transparent: true,
    opacity: 0.26, depthWrite: false, shininess: 91 });
  rod(vial, glass, 0.246, 0.7, 0, 0.605, 0);
  for (const y of [0.235, 0.987]) {
    rod(vial, steel, 0.265, 0.126, 0, y, 0);
    rod(vial, amber, 0.269, 0.026, 0, y, 0);
  }
  for (let i = 1; i < 10; i++) {
    const mark = part(vial, new THREE.BoxGeometry(i === 5 ? 0.12 : 0.052, 0.012, 0.012), white,
      0.073, 0.3 + i * 0.06, 0.236);
    mark.rotation.y = 0.32;
  }
  const fill = rod(vial, aqua, 0.222, 1, 0, 0, 0);
  const reticle = new THREE.Group();
  const status = light(0xffc45a);
  for (let i = 0; i < 8; i++) {
    const mark = part(reticle, new THREE.TorusGeometry(0.75, 0.026, 6, 16, TAU / 11), status);
    mark.rotation.z = i * TAU / 8;
  }
  reticle.position.set(VENT.x, -VENT.depth + 0.05, -VENT.y);
  reticle.rotation.x = -TAU / 4;
  scene.add(reticle);
  const base = new THREE.Vector3(), elbow = new THREE.Vector3(), wrist = new THREE.Vector3();
  return f => {
    const tip = armTarget(f);
    arm.visible = f.stage === 'subArm';
    vial.visible = arm.visible || f.subSealed;
    reticle.visible = f.subMapped && !f.subSealed;
    status.color.setHex(tip.inside ? 0x62ffcd : 0xffc45a);
    if (!vial.visible) return;
    if (arm.visible) {
      vial.position.set(tip.x, -tip.depth, -tip.y);
      vial.quaternion.identity();
      vial.scale.setScalar(1);
      hull.localToWorld(base.set(0, 0.33, -0.46));
      wrist.copy(vial.position);
      wrist.y += 1.04;
      elbow.lerpVectors(base, wrist, 0.47);
      elbow.y = Math.max(base.y, wrist.y) + 1.04;
      upper(base, elbow);
      forearm(elbow, wrist);
    } else {
      vial.position.copy(hull.localToWorld(base.set(0, -0.46, 0.858)));
      vial.quaternion.copy(hull.quaternion);
      vial.scale.setScalar(0.377);
    }
    fill.scale.y = 0.61 * f.subSample / SAMPLE_SECONDS;
    fill.position.y = 0.3 + fill.scale.y / 2;
    fill.visible = fill.scale.y > 0;
  };
}

/** Shared pressure hull, navigation lights and independently gimballed lamps. */
export function createSurveyROV(scene, glow, serial) {
  const hull = new THREE.Group();
  scene.add(hull);
  const lamps = [new THREE.Vector3(), new THREE.Vector3()];
  const axes = lamps.map(() => new THREE.Vector3());
  const move = vehicle(hull, lamps, axes, glow, serial);
  return { hull, lamps, axes, update(f, pose) {
    hull.position.set(f.subX, -f.subDepth, -f.subY);
    move(f, pose);
  } };
}

/** A free-swimming vehicle. The arm and cable endpoints are in world space. */
export function createROV(scene, glow) {
  const rov = createSurveyROV(scene, glow, 'E–01');
  const { hull, lamps, axes } = rov;
  const tether = cable(scene), sample = sampler(scene, hull);
  return { lamps, axes, update(f, pose) {
    rov.update(f, pose);
    tether(f, hull);
    sample(f);
  } };
}
