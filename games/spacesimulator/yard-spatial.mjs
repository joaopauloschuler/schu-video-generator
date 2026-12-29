import { Box3, MathUtils, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { wingPoints } from './yard-wings.mjs';
import { CATALOG, orient, PITCH } from './yard-blueprint.mjs';

/** Detached wings retain the aircraft's symmetry plane in grid coordinates. */
export function centrelineX(bp) {
  return bp.parentCentrelineX ?? bp.parts.find(p => p.id === bp.root).at[0];
}

/** Apply an editor pose in local metres. Scaling never moves the grid point. */
export function placeBlock(object, { at, rotation = [0,0,0], scale = 1 }) {
  object.position.fromArray(at).multiplyScalar(PITCH);
  object.rotation.set(...rotation.map(MathUtils.degToRad), 'XYZ');
  object.scale.setScalar(scale);
  return object;
}

/** Conservative local hull envelope, including undersized and heavy modules. */
export function bounds({ parts }, sweep = 0) {
  const box = new Box3();
  const point = new Vector3();
  for (const part of parts) {
    const { at, scale, type } = part;
    const half = (CATALOG[type]?.radiusM ?? 0.8) * scale;
    box.expandByPoint(point.fromArray(at).multiplyScalar(PITCH).addScalar(half));
    box.expandByPoint(point.fromArray(at).multiplyScalar(PITCH).addScalar(-half));
    if (part.side) {
      const pivot = new Vector3(...at).multiplyScalar(PITCH);
      const panel = new Box3();
      for (const local of wingPoints(part,type==='swingWing' ? sweep : 0)) {
        panel.expandByPoint(point.fromArray(orient(part,local)));
      }
      box.union(panel.expandByScalar((type==='deltaWing' ? .7 : .32)*scale).translate(pivot));
    }
  }
  return box;
}

/** Frame the rotated section at every candidate pivot so hovering keeps sockets still. */
export function sectionBounds({ offsets, pivot, sockets }) {
  const box = bounds({ parts:offsets }), shift = new Vector3();
  return [pivot,...sockets].map(({ at }) => box.clone().translate(shift.fromArray(at).multiplyScalar(PITCH)));
}

/** Solve the four perspective planes, omitting empty corners on sparse hulls. */
export function frameCamera(camera, target, box, direction = new Vector3(1,.7,-1.2), hull = [box]) {
  const back = direction.clone().normalize();
  const right = new Vector3().crossVectors(camera.up, back);
  if (!right.lengthSq()) right.set(1,0,0);
  right.normalize();
  const top = new Vector3().crossVectors(back, right);
  const slopeY = Math.tan(MathUtils.degToRad(camera.getEffectiveFOV()) / 2) * .86;
  const slopeX = slopeY * camera.aspect;
  let east = -Infinity, west = Infinity, north = -Infinity, south = Infinity;
  const point = new Vector3();
  box.getCenter(target);
  for (const shape of hull) {
    for (const x of [shape.min.x,shape.max.x]) {
      for (const y of [shape.min.y,shape.max.y]) {
        for (const z of [shape.min.z,shape.max.z]) {
          point.set(x,y,z).sub(target);
          const u = point.dot(right), v = point.dot(top), depth = point.dot(back);
          east = Math.max(east,u + depth*slopeX);
          west = Math.min(west,u - depth*slopeX);
          north = Math.max(north,v + depth*slopeY);
          south = Math.min(south,v - depth*slopeY);
        }
      }
    }
  }
  const distance = Math.max((east-west)/slopeX, (north-south)/slopeY) / 2;
  target.addScaledVector(right,(east+west)/2).addScaledVector(top,(north+south)/2);
  camera.position.copy(target).addScaledVector(back, distance);
  camera.lookAt(target);
  camera.updateMatrixWorld();
}
