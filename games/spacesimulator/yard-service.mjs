import { Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { PITCH, connectedIds, orient, stats, validateBlueprint } from './yard-blueprint.mjs';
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
  f.batteryKWh *= after.report.batteryKWh / (before.report.batteryKWh || 1);
  f.blueprint = next;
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
  const block = stats(findPart(f, id));
  if (block.batteryKWh) {
    f.batteryKWh = Math.min(f.batteryKWh, vehicle(f.blueprint, f).report.batteryKWh);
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

/** Airlock, capsule escape hatch or remote service unit for uncrewed vehicles. */
export function startEVA(f) {
  if (f.eva) throw new Error('Already outside.');
  if (f.environment !== 'orbit') throw new Error('Start a spacewalk in orbit.');
  const parts = f.blueprint.parts;
  const part = parts.find(p => p.type === 'airlock') ?? findPart(f, f.blueprint.root);
  const at = centre(part);
  const directions = [[0,1,0],[1,0,0],[-1,0,0],[0,-1,0],[0,0,-1],[0,0,1]];
  const side = directions.map(v => orient(part, v)).find(v =>
    !parts.some(p => p.at.every((n,i) => n === part.at[i] + v[i])));
  const hatch = side ? at.addScaledVector(new Vector3(...side), 1.65) : at;
  const tetherM = Math.max(12, ...parts.map(p => centre(p).distanceTo(hatch) + 4));
  f.eva = { hatchId: part.id, hatch: hatch.toArray(), position: hatch.toArray(), tetherM };
  return f.eva;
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
