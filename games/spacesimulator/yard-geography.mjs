import { MathUtils, Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { RUNWAY, RUNWAY_WIDTH, RUNWAY_LEAD_IN, RUNWAY_Z, surfaceHeight } from '../../src/vidgen/data/web/modules/planet-shipyard.js';

const vertical = new Vector3(0,1,0), sphericalRange = 40000;
const flatRange = RUNWAY-RUNWAY_Z+1000;

/** Map Shipyard flight metres and local axes onto Planet Explorer's body-fixed Earth. */
export function flightGeography(world) {
  const {radius,shipyard} = world;
  const launch = shipyard.quaternion;
  const up = shipyard.origin.clone().normalize();
  const level = new Quaternion().setFromUnitVectors(vertical.clone().applyQuaternion(launch),up).multiply(launch);
  const inverse = level.clone().invert(), axis = new Vector3(), flat = new Vector3();

  function pose(position,out = {position:new Vector3(),quaternion:new Quaternion()}) {
    const [x,y,z] = position, distance = Math.hypot(x,z);
    // Keep the surveyed plane exact through both ends of the strip. Blend
    // into groundTrack's spherical chart well before orbital altitude.
    const blend = MathUtils.smoothstep(Math.hypot(distance,y),flatRange,sphericalRange);
    if (blend<1) shipyard.toEarth(position,flat);
    if (blend===0) {
      out.position.copy(flat);
      out.quaternion.copy(launch);
    } else {
      axis.set(z,0,-x).normalize();
      out.quaternion.setFromAxisAngle(axis,distance/radius).premultiply(level);
      out.position.set(0,radius+y,0).applyQuaternion(out.quaternion);
      if (blend<1) {
        out.position.lerp(flat,1-blend);
        out.quaternion.slerp(launch,1-blend);
      }
    }
    return out;
  }

  /** Recover [east, altitude, south] in the shortest-arc chart, including the graded site. */
  function toLocal(point) {
    const v = point.clone().applyQuaternion(inverse);
    const horizontal = Math.hypot(v.x,v.z);
    const k = horizontal ? radius*Math.atan2(horizontal,v.y)/horizontal : 0;
    const p = new Vector3(v.x*k,v.length()-radius,v.z*k);
    if (!horizontal && v.y<0) p.z = -Math.PI*radius;
    if (p.length()<sphericalRange+1000) {
      // Invert the short transition with metre corrections in tangent axes.
      for (let i=0;i<6;i++) {
        const frame = pose(p.toArray());
        v.subVectors(point,frame.position);
        if (v.lengthSq()<1e-16) break;
        p.add(v.applyQuaternion(frame.quaternion.invert()));
      }
    }
    return p.toArray();
  }

  const frame = {position:new Vector3(),quaternion:new Quaternion()};
  const point = new Vector3(), last = new Vector3(NaN,NaN,NaN);
  /** Ground Y under a local offset from the ship, in the ship's own tangent frame. */
  function floor(f,dx=0,dz=0) {
    const [x,y,z] = f.position;
    const across = x+dx, along = RUNWAY_Z-z-dz;
    if (Math.abs(across)<=RUNWAY_WIDTH/2 && along>=-RUNWAY_LEAD_IN && along<=RUNWAY) return 0;
    const deck = surfaceHeight(across,z+dz);
    if (deck) return deck;
    if (x!==last.x || y!==last.y || z!==last.z) {
      last.set(x,y,z);
      pose(f.position,frame);
    }
    point.set(dx,0,dz).applyQuaternion(frame.quaternion).add(frame.position);
    const height = point.length()-radius;
    return y+world.height(point.normalize().toArray())-height;
  }
  return {pose,toLocal,floor};
}
