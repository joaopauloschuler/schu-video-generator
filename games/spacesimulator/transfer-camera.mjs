import * as THREE from 'three';
import { craft } from 'vidgen/space-craft';

export function transferShip(options = {}) {
  const ship = craft('ship', {
    seed: 36, ring: false, spine: 24, engines: 3, accent: 0xe87528, foil: 'gold', occlusion: 0, ...options,
  });
  for (const skin of ['steel', 'aluminium', 'foil']) ship.materials[skin].metalness = 0.4;
  ship.materials.cells.emissive.setHex(0x102855);
  return ship;
}

export function frame(camera, width, height, centerY, focal) {
  camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(0.5 * height / focal));
  camera.setViewOffset(width, height, 0, height / 2 - centerY, width, height);
}

export function place(object, focal, { x, y, radius }, shift = 0) {
  const scale = 900 / focal;
  object.position.set(x * scale, -(y + shift) * scale, -900);
  object.scale.setScalar(radius * scale);
}
