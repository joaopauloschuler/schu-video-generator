import { Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { connectedIds } from './yard-blueprint.mjs';
import { G, vehicle } from './yard-engineering.mjs';
import { pointVelocity } from './yard-flight.mjs';
import { bounds, centrelineX } from './yard-spatial.mjs';

/** Split spent boosters at broken joints and retain each assembly's release velocity. */
export function separatedStages(f, parts, sweep=f.sweep) {
  const ship = vehicle(f.blueprint,f);
  const attitude = new Quaternion(...f.quaternion), start = new Vector3(...f.position);
  const pieces = [], release = f.elapsed;
  const parentCentrelineX = centrelineX(f.blueprint);
  while (parts.length) {
    const root = parts[0].id, ids = connectedIds({parts,root});
    const blueprint = { root, parentCentrelineX, parts:parts.filter(p => ids.has(p.id)) };
    parts = parts.filter(p => !ids.has(p.id));
    const centre = bounds(blueprint,sweep).getCenter(new Vector3());
    const kick = centre.clone().sub(ship.com).normalize();
    const velocity = new Vector3(...pointVelocity(f,centre.toArray(),ship.com.toArray()));
    const roll = new Vector3(...f.omega).addScaledVector(new Vector3(.075,-kick.x,.18),.29);
    const rate = roll.length();
    roll.normalize();
    velocity.addScaledVector(kick.applyQuaternion(attitude),1.78);
    const initial = centre.clone().applyQuaternion(attitude).add(start);
    const offset = new Vector3();
    pieces.push({ blueprint, place(object,elapsed,origin) {
      const age = elapsed-release;
      if (age<0 || age>24) return false;
      object.quaternion.setFromAxisAngle(roll,rate*age).premultiply(attitude);
      object.position.copy(initial).sub(origin).addScaledVector(velocity,age)
        .sub(offset.copy(centre).applyQuaternion(object.quaternion));
      if (f.environment==='air') {
        object.position.y -= G*age*age/2;
        if (object.position.y+origin.y+offset.y<0) return false;
      }
      return object.position.lengthSq()<1500**2;
    } });
  }
  return pieces;
}
