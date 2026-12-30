import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const up = new THREE.Vector3(0, 1, 0), delta = new THREE.Vector3();
export const light = color => new THREE.MeshBasicMaterial({ color });

/** Paint a decal in sRGB. The caller owns the texture. */
export function texture(width, height, paint) {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  paint(canvas.getContext('2d'));
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  map.anisotropy = 4;
  return map;
}

export function lampTexture() {
  return texture(96, 96, ctx => {
    const gradient = ctx.createRadialGradient(48, 48, 0, 48, 48, 48);
    for (const [offset, color] of [[0, '#fff'], [0.09, '#ffffffae'], [0.39, '#ffffff34'], [1, '#ffffff00']]) {
      gradient.addColorStop(offset, color);
    }
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, 96, 96);
  });
}

export function part(parent, geometry, material, x = 0, y = 0, z = 0) {
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set(x, y, z);
  parent.add(mesh);
  return mesh;
}

export function rod(parent, material, radius, length, x, y, z, axis = 'y') {
  const mesh = part(parent, new THREE.CylinderGeometry(radius, radius, length, 20), material, x, y, z);
  if (axis !== 'y') mesh.rotation[axis === 'x' ? 'z' : 'x'] = Math.PI / 2;
  return mesh;
}

export function span(mesh, a, b) {
  mesh.position.lerpVectors(a, b, 0.5);
  delta.subVectors(b, a);
  mesh.scale.y = delta.length();
  mesh.quaternion.setFromUnitVectors(up, delta.normalize());
}

/** Merge static meshes of a group by material, keeping moving pivots separate. */
export function bake(group) {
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
