import * as THREE from 'three';
import { bake, light, part, rod, span } from 'vidgen/space-fittings';
import { createSurveyROV } from 'vidgen/space-rov';
import { VENT, subTether } from './europa-ocean.mjs';
import { SAMPLE_SECONDS, armTarget } from './europa-sub.mjs';

const TAU = Math.PI * 2;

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

function actuator(arm, { carbon, saffron, steel, aqua }) {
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

function sampler(scene, hull, materials) {
  const { carbon, steel, aqua, white } = materials;
  const amber = light(0xffbd3b);
  const arm = new THREE.Group(), vial = new THREE.Group();
  scene.add(arm, vial);
  const upper = actuator(arm, materials), forearm = actuator(arm, materials);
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

/** Europa and Titan use depth positive down and north positive along the map's Y axis. */
export function createDiveROV(scene, glow, serial) {
  const { object: hull, lamps, axes, materials, update } = createSurveyROV({ glow, serial });
  scene.add(hull);
  return { hull, lamps, axes, materials, update(f, pose) {
    update(f.elapsed, { x: f.subX, y: -f.subDepth, z: -f.subY, yaw: -pose.yaw, pitch: -pose.pitch,
      vx: f.subVx, vy: -f.subSink, vz: -f.subVy });
  } };
}

/** A free-swimming vehicle. The arm and cable endpoints are in world space. */
export function createROV(scene, glow) {
  const rov = createDiveROV(scene, glow, 'E–01');
  const { hull, lamps, axes } = rov;
  const tether = cable(scene), sample = sampler(scene, hull, rov.materials);
  return { lamps, axes, update(f, pose) {
    rov.update(f, pose);
    tether(f, hull);
    sample(f);
  } };
}
