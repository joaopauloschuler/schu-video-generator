import * as THREE from 'three';
import { surfaceMaterial } from 'vidgen/surface-maps';
import { titanWingAngles } from './titan-chase.mjs';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const { sin, cos, PI } = Math;
const IVORY = 0xfff7dc, STEEL = 0x71879f, RED = 0xfe4814, CARBON = 0x1d2c43, GOLD = 0xffaa18;
const alloy = surfaceMaterial('lacquer', { vertexColors: true, roughness: .4, metalness: .27 });

function add(group, mesh, x, y, z) {
  group.add(mesh);
  mesh.position.set(x, y, z);
  return mesh;
}

// Loft circular cross-sections, keeping a hard colour break at each paint seam.
// The same profiles rotated onto the span axis make the swept aerofoils.
function shell(group, x, y, z, stations, span = false) {
  const pos = [], colors = [], uv = [], indices = [];
  const count = span ? 12 : 22;
  for (let k = 1; k < stations.length; k++) {
    const color = new THREE.Color(stations[k][4]);
    const start = pos.length / 3;
    for (const [at, shift, w, h] of [stations[k - 1], stations[k]]) {
      for (let j = 0; j < count; j++) {
        const a = 2 * PI * j / count;
        const u = w * cos(a), v = shift + h * sin(a);
        if (span) pos.push(at, u, v);
        else pos.push(u, v, at);
        uv.push(at, u + .71 * v);
        colors.push(color.r, color.g, color.b);
      }
    }
    for (let j = 0; j < count; j++) {
      const a = start + j, b = start + (j + 1) % count;
      indices.push(a, b, a + count, a + count, b, b + count);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  geo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return add(group, new THREE.Mesh(geo, alloy), x, y, z);
}

function weld(group) {
  const parts = group.children.map(mesh => {
    mesh.updateMatrix();
    return mesh.geometry.applyMatrix4(mesh.matrix);
  });
  group.clear();
  group.add(new THREE.Mesh(mergeGeometries(parts), alloy));
}

export function runningLight(group, glow, color, size, x, y, z) {
  const light = new THREE.Sprite(new THREE.SpriteMaterial({ map: glow, color, depthWrite: false,
    transparent: true, blending: THREE.AdditiveBlending }));
  light.scale.setScalar(size);
  light.renderOrder = 8;
  return add(group, light, x, y, z);
}

function wing(hull, glow, sign) {
  const root = add(hull, new THREE.Group(), sign * 2.19, 1.24, -.25);
  root.scale.x = sign;
  const inner = add(root, new THREE.Group(), 0, 0, 0);
  shell(inner, 0, 0, 0, [
    [0, 0, .19, 1.58], [.24, .08, .19, 1.55, CARBON], [.41, .15, .17, 1.49, RED],
    [1.65, .71, .14, 1.24, IVORY], [1.7, .74, .14, 1.23, STEEL],
    [3.05, 1.37, .1, .95, IVORY], [3.15, 1.42, .1, .93, CARBON],
  ], true);
  shell(inner, 0, 0, 0, [[.2, -1.42, .054, .15], [3.11, .56, .046, .1, CARBON]], true);
  weld(inner);
  const tip = add(root, new THREE.Group(), 3.15, 0, 1.42);
  shell(tip, 0, 0, 0, [
    [0, 0, .1, .93], [.22, .09, .1, .88, RED], [1.64, .62, .081, .67, IVORY],
    [1.83, .69, .08, .64, CARBON], [2, .75, .08, .6, IVORY], [2.77, 1.04, .07, .47, RED],
    [2.87, 1.09, .07, .45, CARBON], [2.95, 1.12, .02, .38, GOLD],
  ], true);
  const fin = shell(tip, 2.85, 0, 1.08, [[0, 0, .05, .45], [.6, .43, .04, .26, RED],
    [.82, .59, .034, .16, IVORY], [.87, .62, 0, 0, CARBON]], true);
  fin.rotation.z = 1.17;
  const flap = add(root, new THREE.Group(), 0, 0, 1.54);
  shell(flap, 0, 0, 0, [[.16, .15, .07, .32], [.42, .21, .07, .34, CARBON],
    [2.81, .78, .048, .24, STEEL], [3.07, .85, .045, .18, RED]], true);
  const position = sign < 0 ? 0xff3535 : 0x23ffb4;
  runningLight(tip, glow, position, 1.55, 3.14, .75, 1.68);
  return (pose, t) => {
    const hinges = titanWingAngles(pose.spread, sign);
    root.rotation.z = hinges.root;
    tip.rotation.z = hinges.tip;
    flap.rotation.x = .18 - .64 * pose.bank * sign + .7 * pose.pitch;
    tip.rotation.x = sin(t * 1.72 + sign) * .027;
  };
}

function nacelle(hull, hullSkin, glow, sign) {
  const x = sign * 1.65;
  const skid = add(hullSkin, new THREE.Mesh(new THREE.SphereGeometry(1, 24, 16),
    new THREE.MeshStandardMaterial({ color: 0x324563, metalness: .4 })), x, 0, 0);
  skid.scale.set(.55, .81, 3.8);
  shell(hull, x, .19, 0, [
    [-3.88, 0, 0, 0], [-3.3, .02, .33, .32, RED], [-2.7, .09, .44, .45, GOLD],
    [-2.5, .1, .46, .46, CARBON], [.4, .14, .54, .52, IVORY], [2.51, .1, .44, .41, RED],
    [3.38, .03, .29, .25, IVORY], [3.7, 0, .18, .16, CARBON], [3.71, 0, 0, 0, STEEL],
  ]);
  shell(hull, x, 1.3, 0, [
    [-2.22, 0, 0, 0], [-2.21, 0, .42, .4, CARBON], [-2.05, 0, .53, .5, STEEL],
    [-1.57, 0, .57, .56, RED], [.83, 0, .54, .55, IVORY], [1.18, 0, .53, .54, RED],
    [1.32, 0, .5, .5, CARBON], [1.87, 0, .46, .46, STEEL], [2.1, 0, .4, .4, CARBON],
    [2.28, 0, .44, .44, STEEL], [2.28, 0, .35, .35, CARBON], [2.24, 0, 0, 0, STEEL],
  ]);
  for (let i = 0; i < 4; i++) {
    const z = 1.32 + .14 * i, r = .535 - i * .013;
    shell(hull, x, 1.3, 0, [[z, 0, r, r], [z + .061, 0, r, r, CARBON]]);
  }
  const light = new THREE.MeshBasicMaterial({ color: 0x9efdff });
  add(hullSkin, new THREE.Mesh(new THREE.TorusGeometry(.298, .043, 6, 24), light), x, 1.3, 2.29);
  const jet = add(hullSkin, new THREE.Mesh(new THREE.ConeGeometry(.31, 1, 24).translate(0, .5, 0),
    new THREE.MeshBasicMaterial({ blending: THREE.AdditiveBlending, depthWrite: false, color: 0x3ec7ff,
      transparent: true, opacity: .63 })), x, 1.3, 2.29);
  jet.rotation.x = PI / 2;
  jet.renderOrder = 6;
  const lamp = runningLight(hullSkin, glow, 0x3ddaff, 2, x, 1.3, 2.72);
  runningLight(hullSkin, glow, 0xff6234, .86, x, .24, 3.74);
  return (f, pose) => {
    const drive = pose.spread * (.19 + f.speed / 115) * (.93 + .07 * sin(f.titanTime * 2.73));
    lamp.scale.setScalar(1.05 + drive * 2.8);
    light.color.setRGB(.1 + drive, .46 + .8 * drive, .85 + drive);
    jet.scale.y = .1 + 3.3 * drive;
  };
}

/** A survey catamaran with double-folding wings and twin ducted engines. */
export function createFloatplane(scene, glow) {
  const body = new THREE.Group();
  scene.add(body);
  const hull = add(body, new THREE.Group(), 0, 0, 0);
  shell(hull, 0, 1.18, 0, [
    [-4.56, 0, 0, 0], [-4.1, .03, .41, .3, CARBON], [-3.21, .01, .79, .53, RED],
    [-2.96, 0, .83, .56, GOLD], [-1, 0, 1.04, .76, IVORY], [1, -.02, .92, .74, IVORY],
    [1.27, -.04, .84, .71, RED], [2.9, .02, .46, .38, IVORY], [3.7, .11, .32, .24, CARBON],
    [4.1, .16, .22, .15, RED], [4.12, .16, 0, 0, CARBON],
  ]);
  shell(hull, 0, 1.05, 0, [[-2.7, 0, 0, 0], [-1.3, 0, 1.85, .32, STEEL],
    [1.2, 0, 1.79, .33, CARBON], [1.92, 0, 0, 0, STEEL]]);
  shell(hull, 0, 1.6, 0, [[-3.61, -.2, 0, 0], [-2.48, .17, .62, .56, CARBON],
    [-2.36, .18, .65, .58, GOLD], [-.72, .24, .74, .65, 0x165278], [-.6, .24, .75, .65, CARBON],
    [.48, .19, .62, .49, 0x12375a], [.63, .18, .59, .46, RED], [1.81, -.07, .35, .36, RED],
    [2.63, -.1, 0, 0, CARBON]]);
  const motors = [], wings = [];
  for (const sign of [-1, 1]) {
    const rudder = shell(hull, sign * .38, 1.35, 2.58, [[0, 0, .106, 1.24],
      [1.12, .9, .082, .75, CARBON], [1.26, 1.02, .08, .68, IVORY], [1.82, 1.51, .062, .53, RED],
      [2, 1.64, .047, .42, IVORY], [2.04, 1.66, 0, 0, GOLD]], true);
    rudder.rotation.z = PI / 2 - sign * .6;
    runningLight(body, glow, 0xff4728, 1, sign * 1.51, 3.04, 4.52);
    motors.push(nacelle(hull, body, glow, sign));
    wings.push(wing(body, glow, sign));
  }
  weld(hull);
  add(body, new THREE.Mesh(new THREE.CylinderGeometry(1.1, 1, .9, 28),
    new THREE.MeshStandardMaterial({ color: 0xdc7709 })), 0, 0, 0);
  return (f, pose) => {
    const swell = 1 - pose.spread;
    body.position.set(f.x, f.altitude + swell * .07 * cos(2.4 * f.elapsed), -f.y);
    body.rotation.set(pose.pitch + swell * .023 * sin(.51 * f.titanTime),
      -pose.heading, -pose.bank + swell * .026 * sin(.8 * f.titanTime), 'YXZ');
    for (const wing of wings) wing(pose, f.titanTime);
    for (const engine of motors) engine(f, pose);
  };
}
