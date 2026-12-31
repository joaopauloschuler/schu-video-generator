// Seeded cells in body axes keep the scatter continuous across cube edges and poles.
import * as THREE from "three";
import {rng} from "vidgen/music-time";

/** Place candidates in a thin spherical shell within two cells of the observer. */
export function scatter(seed,radius,[x,y,z],size,count,place) {
  const p = new THREE.Vector3();
  for (let a = x-2; a <= x+2; a++) for (let b = y-2; b <= y+2; b++) for (let c = z-2; c <= z+2; c++) {
    p.set(a+.5,b+.5,c+.5).multiplyScalar(size);
    if (Math.abs(p.length()-radius) > 1.25*size) continue;
    const random = rng(seed ^ Math.imul(a,73856093) ^ Math.imul(b,19349663) ^ Math.imul(c,83492791));
    for (let i = 0; i < count; i++) {
      p.set(a+random(),b+random(),c+random()).multiplyScalar(size);
      if (Math.abs(p.length()-radius) <= .375*size) place(p.clone().setLength(radius),random);
    }
  }
}

/** Soft contact shadows with the same instance budget as their objects. */
export function shadowDisks(world,count) {
  const disk = new THREE.CircleGeometry(1, 12).rotateX(-Math.PI/2);
  const colors = new Float32Array(4*disk.attributes.position.count).fill(1);
  for (let i = 7; i < colors.length; i += 4) colors[i] = 0;
  disk.setAttribute("color", new THREE.BufferAttribute(colors, 4));
  const shade = new THREE.MeshBasicMaterial({color: world.climate.air ? 0x170b09 : 0x06080a,
    transparent: true, depthWrite: false, vertexColors: true});
  return new THREE.InstancedMesh(disk,shade,count);
}
