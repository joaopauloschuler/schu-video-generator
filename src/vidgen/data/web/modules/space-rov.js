import * as THREE from 'three';
import { surfaceMaterial } from './surface-maps.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { bake, lampTexture, light, part, rod, texture } from 'vidgen/space-fittings';

const TAU = Math.PI * 2;
const bow = new THREE.Vector3(0, 0, -1);
const metal = color => surfaceMaterial('alloy', { color, metalness: 0.32, roughness: 0.43 });

function thruster(hull, fittings, x, { carbon, steel, aqua, saffron }) {
  const y = -0.115;
  const rotor = new THREE.Group();
  rotor.name = 'Thruster rotor';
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

/**
 * Survey submersible facing -Z, Y up. Add object to the scene and call
 * update(seconds,{x,y,z,yaw,pitch,roll,speed}) with metres, radians and m/s.
 * Pitch aims the lamps and partly tilts the hull. lamps and axes are in world space.
 */
export function createSurveyROV({ glow, serial = 'E–01' } = {}) {
  const hull = new THREE.Group();
  const lamps = [new THREE.Vector3(), new THREE.Vector3()];
  const axes = lamps.map(() => new THREE.Vector3());
  const glareMap = glow ?? lampTexture();
  const materials = { steel: metal(0xbcdae1), carbon: metal(0x192c43), saffron: metal(0xffa916),
    white: metal(0xf3ffff), aqua: light(0x73fff4) };
  const { steel, carbon, saffron, white, aqua } = materials;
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
    rotors.push(thruster(hull, fittings, x, materials));
    const head = new THREE.Group();
    head.position.set(sign * 0.723, 0.155, -0.645);
    hull.add(head);
    rod(head, carbon, 0.137, 0.248, 0, 0, 0, 'z');
    rod(head, steel, 0.143, 0.071, 0, 0, -0.106, 'z');
    rod(head, light(0xebffff), 0.121, 0.017, 0, 0, -0.145, 'z');
    const glare = new THREE.Sprite(new THREE.SpriteMaterial({ map: glareMap, color: 0x64edff, transparent: true,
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
  function update(t = 0, { x = 0, y = 0, z = 0, yaw = 0, pitch = 0, vx = 0, vy = 0, vz = 0,
    roll = -vx * 0.014, speed = Math.hypot(vx, vy, vz) } = {}) {
    hull.position.set(x, y, z);
    const tilt = pitch * 0.4;
    hull.rotation.set(tilt, yaw, roll, 'YXZ');
    for (const [i, head] of decks.entries()) {
      head.rotation.set(pitch - tilt, (i ? -1 : 1) * 0.14, 0, 'YXZ');
      rotors[i].rotation.z = (i ? -1 : 1) * (t * 3 + speed * 7);
      head.localToWorld(lamps[i].set(0, 0, -0.15));
      axes[i].copy(bow).transformDirection(head.matrixWorld);
    }
  }
  function dispose() {
    const owned = new Set([label]);
    if (!glow) owned.add(glareMap);
    hull.traverse(o => {
      if (o.isMesh) owned.add(o.geometry);
      if (o.material) owned.add(o.material);
    });
    for (const resource of owned) resource.dispose();
  }
  update();
  return { object: hull, lamps, axes, materials, update, dispose };
}
