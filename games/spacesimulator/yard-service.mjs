import { Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { PITCH, connectedIds, stats, validateBlueprint } from './yard-blueprint.mjs';
import { faceCenter, hullOpenings, resolveHatch } from './yard-hatches.mjs';
import { vehicle } from './yard-engineering.mjs';

export const REACH = 2.4;
const centre = p => new Vector3(...p.at).multiplyScalar(PITCH);

function findPart(f, id) {
  const part = f.blueprint.parts.find(p => p.id === id);
  if (!part) throw new Error('Select a block still on the ship.');
  return part;
}

// The new centre of mass already had a tangential velocity before the loss.
function shiftVelocity(f, before, after) {
  const shift = after.clone().sub(before);
  const velocity = new Vector3(...f.omega).cross(shift).applyQuaternion(new Quaternion(...f.quaternion));
  f.velocity = velocity.add(new Vector3(...f.velocity)).toArray();
}

/** Detached rotors carry away their share of the bank's angular momentum. */
export function retainWheels(f, before, remaining) {
  if (before<=remaining) return;
  f.wheelMomentumNms = f.wheelMomentumNms.map(n => (n/before)*remaining);
  f.readings = null;
}

/** Release the highest numbered stage and anything that loses its path to the root. */
export function stage(f) {
  if (f.eva) throw new Error('Board before staging.');
  const bp = f.blueprint;
  const stage = Math.max(...bp.parts.map(p => p.stage));
  if (!stage) throw new Error('No detachable stages remain.');
  const attached = connectedIds({ ...bp, parts: bp.parts.filter(p => p.stage !== stage) });
  if (f.loads.some(load => !attached.has(load.id))) throw new Error('Undock the payload before staging.');
  const removed = bp.parts.filter(p => !attached.has(p.id));
  const next = validateBlueprint({ ...bp, parts: bp.parts.filter(p => attached.has(p.id)) });
  const before = vehicle(bp, f);
  const after = vehicle(next, f);
  shiftVelocity(f, before.com, after.com);
  retainWheels(f,before.report.wheelCapacityNms,after.report.wheelCapacityNms);
  f.batteryKWh *= after.report.batteryKWh / (before.report.batteryKWh || 1);
  f.blueprint = next;
  if (!after.report.contra) {
    delete f.field;
    delete f.bypassRecovery;
  }
  if (before.report.contra) f.readings = null;
  if (!next.parts.some(p => p.type==='swingWing')) {
    delete f.sweep;
    delete f.sweepTarget;
  }
  if (!after.report.solar) delete f.sun;
  if (!after.report.thermalReactor) delete f.thermalReactor;
  if (f.thermalKWh) {
    for (const { id } of removed) delete f.thermalKWh[id];
    if (!after.report.thermalBattery) {
      delete f.thermalKWh;
      delete f.holdHeat;
    }
    f.readings = null;
  }
  for (const { id } of removed) {
    delete f.health[id];
    delete f.fuelKg[id];
  }
  return removed;
}

export function damage(f, id, amount) {
  const h = f.health[id];
  if (amount <= 0 || !h) return;
  f.health[id] = Math.max(0, h - amount);
  // Stress publishes fresh readings at the end of the step. An impact
  // between steps must also invalidate the previous heat measurements.
  if (f.readings?.recovery) f.readings.heatInvalid = true;
  const block = stats(findPart(f, id));
  if (block.thermalKWh) f.thermalKWh[id] = Math.min(f.thermalKWh[id],block.thermalKWh*f.health[id]);
  if (block.batteryKWh || block.wheelCapacityNms) {
    const { report,inertia } = vehicle(f.blueprint,f);
    f.batteryKWh = Math.min(f.batteryKWh,report.batteryKWh);
    // A seized rotor transfers any spin the remaining bank cannot store to the hull.
    const capacity = report.wheelCapacityNms;
    const stored = new Vector3(...f.wheelMomentumNms);
    const retained = stored.clone().clampScalar(-capacity,capacity);
    f.wheelMomentumNms = retained.toArray();
    if (!f.grounded && !f.result) {
      const kick = stored.sub(retained).applyMatrix3(inertia.invert());
      f.omega = new Vector3(...f.omega).add(kick).toArray();
    }
  }
  if (f.fuelKg[id] && !f.health[id]) {
    const before = vehicle(f.blueprint, f).com;
    f.fuelKg[id] = 0;
    shiftVelocity(f, before, vehicle(f.blueprint, f).com);
  }
}

/** Apply a local collision at relative speed in m/s. Return remaining health. */
export function impact(f, id, speed) {
  const block = stats(findPart(f, id));
  if (!Number.isFinite(speed) || speed < 0) throw new Error('Enter an impact speed in metres per second.');
  damage(f, id, Math.max(0, speed - 0.5) ** 2 / (100 * block.maxLoadN / 950000));
  return f.health[id];
}

function suit(f, hatchId, hatchFace) {
  const part = findPart(f,hatchId);
  const hatch = faceCenter(part,hatchFace,1.65);
  const origin = new Vector3(...hatch);
  const tetherM = Math.max(12, ...f.blueprint.parts.map(p => centre(p).distanceTo(origin) + 4));
  return { hatchId, hatchFace, hatch, position:[...hatch], tetherM };
}

/** Airlock, capsule escape hatch or remote service unit for uncrewed vehicles. */
export function startEVA(f, preferred) {
  if (f.eva) throw new Error('Already outside.');
  if (f.environment !== 'orbit') throw new Error('Start a spacewalk in orbit.');
  const exit = resolveHatch(f,preferred);
  if (!exit) throw new Error('Fit an exposed airlock or clear a crew hatch.');
  f.eva = suit(f,exit.id,exit.normal);
  return f.eva;
}

/** The tether stays attached to its original face even if the airlock has since failed. */
export function resumeEVA(f, { hatchId, hatchFace, hatch, position }) {
  if (f.environment !== 'orbit') throw new Error('Invalid spacewalk.');
  const part = findPart(f,hatchId);
  const normal = hatch.map((n,i) => Math.sign(n - part.at[i] * PITCH) || 0);
  const enclosed = normal.every(n => !n);
  const saved = suit(f,hatchId,normal);
  const { hatches } = hullOpenings(f.blueprint);
  const installed = hatches.find(h => h.id === hatchId);
  const matches = installed?.normal.every((n,i) => n === normal[i]);
  const legacyExit = part.id === f.blueprint.root || part.type === 'airlock';
  const occupied = f.blueprint.parts.some(p => p.at.every((n,i) => n === part.at[i] + normal[i]));
  if ((!matches && (hatchFace || !legacyExit)) ||
      (hatchFace && !normal.every((n,i) => hatchFace[i] === n)) ||
      !saved.hatch.every((n,i) => n === hatch[i]) ||
      (!enclosed && (Math.hypot(...normal) !== 1 || occupied)) ||
      new Vector3(...position).distanceTo(new Vector3(...hatch)) > saved.tetherM + 1e-8) {
    throw new Error('Invalid spacewalk tether.');
  }
  f.eva = { ...saved, position };
  if (!matches) {
    // Legacy anchors could be buried, in a sealed void or in an engine clearance.
    // Migrate to an installed hatch without discarding the suit's position.
    const exit = installed ?? resolveHatch(f) ?? hatches[0];
    if (!exit) throw new Error('Invalid spacewalk tether.');
    f.eva = { ...suit(f,exit.id,exit.normal), position };
    if (evaDistance(f) > f.eva.tetherM) moveSuit(f,new Vector3(),false,0);
  }
}

/** Distance from suit to a module centre, or to the hatch when no ID is passed. */
export function evaDistance(f, id) {
  if (!f.eva) throw new Error('Begin a spacewalk first.');
  const target = id ? centre(findPart(f, id)) : new Vector3(...f.eva.hatch);
  return target.distanceTo(new Vector3(...f.eva.position));
}

/** Restore the selected block in place. Replacing a destroyed tank leaves it empty. */
export function repair(f, id) {
  findPart(f, id);
  if (evaDistance(f, id) > REACH) throw new Error(`Move within ${REACH} m of the block.`);
  if (f.health[id] === 1) throw new Error('This block is healthy.');
  const replaced = !f.health[id];
  f.health[id] = 1;
  if (f.readings?.recovery) f.readings.heatInvalid = true;
  return replaced ? 'Replaced' : 'Repaired';
}

export function board(f) {
  if (evaDistance(f) > REACH) throw new Error('Move closer to the hatch or reel in the tether.');
  f.eva = null;
}

// The powered tether moves in the ship frame even during a total blackout.
export function moveSuit(f, direction, reel, dt) {
  const { hatch, position, tetherM } = f.eva;
  const endpoint = new Vector3(...hatch);
  const offset = new Vector3(...position).sub(endpoint);
  if (reel) {
    offset.setLength(Math.max(0, offset.length() - 8 * dt));
  } else {
    offset.addScaledVector(direction, 3.5 * dt).clampLength(0, tetherM);
  }
  f.eva.position = endpoint.add(offset).toArray();
  if (reel && evaDistance(f) <= 0.1) board(f);
}
