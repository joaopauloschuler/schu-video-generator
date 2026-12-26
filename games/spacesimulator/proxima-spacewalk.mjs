import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { proximaTransferFields, proximaTransferPlan } from './proxima-transfer.mjs';
import { mount } from './proxima-ship.mjs';

const vector = (...xyz) => new THREE.Vector3(...xyz);
const offset = (...xyz) => new THREE.Matrix4().makeTranslation(...xyz);
const bubble = (x, y, z, w, h, d) => new THREE.SphereGeometry(1, 20, 12).scale(w, h, d).translate(x, y, z);

function limb(kit, arm, side) {
  const bone = arm ? .285 : .38, r = arm ? .099 : .134;
  const upper = kit.bins(), lower = kit.bins();
  for (const part of [upper, lower]) {
    part.add('dark', bubble(0, 0, 0, r, r, r));
    part.rod('paint', vector(0, -.02, 0), vector(0, -bone, 0), r, 12);
    part.rod('accent', vector(0, -bone * .42, 0), vector(0, -bone * .63, 0), r * 1.04, 12);
  }
  lower.add('paint', bubble(0, -bone - .044, .02, r, .13, r));
  if (arm) lower.add('steel', bubble(-side * .079, -bone - .012, .065, .044, .067, .046));
  else {
    lower.box('paint', .22, .12, .34, offset(0, -bone, .068));
    lower.box('rubber', .23, .045, .37, offset(0, -bone - .063, .07));
  }
  const joint = upper.group(arm ? 'shoulder' : 'hip');
  const bend = mount(joint, lower.group(arm ? 'elbow' : 'knee'), 0, -bone);
  return { joint, bend };
}

export function spacesuit(kit) {
  const suit = kit.bins();
  suit.box('aluminium', .57, .72, .3, offset(0, .14, -.22));
  suit.add('paint', bubble(0, .093, 0, .31, .407, .23));
  suit.rod('rubber', vector(0, .37, 0), vector(0, .49, 0), .228, 20);
  suit.rod('accent', vector(0, -.11, 0), vector(0, -.16, 0), .274, 18);
  suit.box('steel', .38, .23, .09, offset(0, .15, .231));
  suit.box('window', .18, .061, .012, offset(0, .195, .278));
  for (let i = -1; i <= 1; i++) suit.box('accent', .05, .04, .015, offset(.095 * i, .097, .278));
  const body = suit.group('suit');
  const helmet = kit.bins();
  helmet.add('paint', bubble(0, 0, 0, .307, .302, .278));
  helmet.add('rubber', bubble(0, 0, .095, .283, .251, .229));
  for (const side of [-1, 1]) {
    helmet.box('steel', .09, .16, .17, offset(.282 * side, .019, 0));
    helmet.box('window', .069, .054, .05, offset(.246 * side, .186, .064));
  }
  const head = mount(body, helmet.group('helmet'), 0, .68);
  const gold = new THREE.MeshStandardMaterial({ color: 0xf8a52c, metalness: .51, roughness: .18, emissive: 0x452006 });
  head.add(new THREE.Mesh(bubble(0, 0, .123, .257, .219, .225), gold));
  const joints = [-1, 1].map(side => {
    const arm = limb(kit, true, side), leg = limb(kit, false, side);
    mount(body, arm.joint, side * .303, .281);
    mount(body, leg.joint, side * .149, -.156);
    return { arm, leg, side };
  });
  return { body, update(f, p) {
    const reach = p.ready && !f.patched ? 1 : 0;
    const turn = .27 * f.evaVx + .14 * Math.sin(f.elapsed * 1.6);
    body.rotation.set(.16, turn - reach * .5, -turn * .62);
    head.rotation.y = turn + THREE.MathUtils.clamp(p.dx, -.5, .5);
    for (const { arm, leg, side } of joints) {
      const drift = Math.sin(2.4 * f.elapsed + side) * .18;
      arm.joint.rotation.set(reach * 1.26 - .4, 0, side * (.73 + drift + reach * .46));
      arm.bend.rotation.set(-.86 + drift + reach * 1.55, 0, side * .54);
      leg.joint.rotation.set(-.45 + drift, 0, side * .24 - f.evaVx * .24);
      leg.bend.rotation.x = .74 + drift + .15 * f.evaVy;
    }
  } };
}

function safetyLine() {
  const count = 26;
  const cable = new THREE.InstancedMesh(new THREE.CylinderGeometry(.038, .038, 1, 6),
    new THREE.MeshBasicMaterial({ color: 0xffc452 }), count);
  cable.frustumCulled = false;
  const rod = new THREE.Object3D(), up = vector(0, 1, 0);
  const from = vector(), to = vector(), delta = vector();
  return { cable, update(f, p) {
    const slack = Math.max(0, 1 - Math.hypot(f.trimX, f.trimY) / p.tether);
    from.set(0, 0, -.74);
    for (let i = 0; i < count; i++) {
      const t = (i + 1) / count, arc = 4 * t * (1 - t) * Math.sqrt(slack);
      to.set(t * f.trimX - .54 * arc, t * f.trimY - 1.45 * arc, -.74 + t * .49);
      delta.subVectors(to, from);
      rod.position.lerpVectors(from, to, .5);
      rod.scale.y = delta.length() + .014;
      rod.quaternion.setFromUnitVectors(up, delta.normalize());
      rod.updateMatrix();
      cable.setMatrixAt(i, rod.matrix);
      from.copy(to);
    }
    cable.instanceMatrix.needsUpdate = true;
  } };
}

function coolant(kit) {
  const { targetX: x, targetY: y } = proximaTransferPlan({ ...proximaTransferFields(), stage: 'proximaEva' });
  const pipes = kit.bins();
  for (let i = 0; i < 3; i++) {
    const h = y + i * .28;
    pipes.pipe(i ? 'aluminium' : 'accent', [vector(1.1, h - .6, -2), vector(1.6, h - .1, -1),
      vector(2.4, h, -.84), vector(x, h, -.8), vector(x + 1, h + .1, -.84),
      vector(x + 2.4, h + .9, -1.2)], .117);
  }
  for (const side of [-1, 1]) pipes.box('dark', .15, .99, .35, offset(x + .48 * side, y + .27, -.87));
  const group = pipes.group('coolant loop');
  const patch = mount(group, new THREE.Mesh(new THREE.BoxGeometry(.66, .33, .36),
    new THREE.MeshBasicMaterial({ color: 0x49f6cb })), x, y, -.76);
  const light = mount(group, new THREE.PointLight(0xff542b, 6, 3), x, y, -.16);
  const spray = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(1, 0),
    new THREE.MeshBasicMaterial({ color: 0xbaefff, transparent: true, opacity: .73 }), 66);
  spray.frustumCulled = false;
  group.add(spray);
  const rand = rng(775), drop = new THREE.Object3D();
  const jets = Array.from({ length: spray.count }, () => [rand(), .3 + rand(), rand() - .4]);
  return { group, update(f, p) {
    patch.visible = f.patched || p.progress > 0;
    patch.scale.x = p.progress;
    light.color.setHex(f.patched ? 0x4affdf : 0xff3917);
    light.intensity = f.patched ? 1.4 : 5 + 3 * Math.sin(f.elapsed * 9);
    spray.visible = !f.patched;
    if (f.patched) return;
    jets.forEach(([phase, speed, angle], i) => {
      const t = (phase + f.elapsed * speed * 2.2) % 1;
      drop.position.set(x + t * (1 + angle), y - t * (1.6 - angle), -.64 + .84 * t);
      drop.rotation.z = .55 + angle;
      drop.scale.set(.031, .108, .03).multiplyScalar((1 - t) * (1 - p.progress));
      drop.updateMatrix();
      spray.setMatrixAt(i, drop.matrix);
    });
    spray.instanceMatrix.needsUpdate = true;
  } };
}

export function spacewalk(kit) {
  const object = new THREE.Group(), suit = spacesuit(kit), line = safetyLine(), leak = coolant(kit);
  mount(object, kit.hull({ radius: 2.6, length: 14, bands: 6, rails: 12, stripe: .345,
    skin: 'steel', greebles: 1, windows: { count: 18, rows: 1, from: .74, to: .82 } }), 0, 0, -4.38);
  mount(object, kit.truss({ length: 18, width: 1.9, bays: 12 }), 0, 2.7, -3.38, 0, Math.PI / 2);
  for (const sign of [-1, 1]) {
    mount(object, kit.radiator({ panels: 3, size: [2, 2.9] }), sign * 2.2, 2.5, -2.7, .2, sign < 0 ? Math.PI : 0);
  }
  mount(object, kit.dockingPort({ radius: 1.3 }), 0, 0, -1.46, Math.PI / 2);
  mount(object, new THREE.PointLight(0x60fbff, 5, 3.4), 0, .96, -.53);
  object.add(line.cable, suit.body, leak.group);
  return { object, update(f, p) {
    suit.body.position.set(f.trimX, f.trimY, 0);
    suit.update(f, p);
    line.update(f, p);
    leak.update(f, p);
  } };
}
