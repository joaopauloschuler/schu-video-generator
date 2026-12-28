import { CATALOG, orient, PITCH } from './yard-blueprint.mjs';
import { exteriorSockets } from './yard-grid.mjs';

const sides = [[0,1,0],[1,0,0],[-1,0,0],[0,-1,0],[0,0,1],[0,0,-1]];

/** Match part-local face priorities to an available ship-space normal. */
export function preferredFace(part, open, directions) {
  for (const direction of directions) {
    const normal = orient(part,direction);
    const face = open.find(v => v.every((n,i) => n === normal[i]));
    if (face) return face;
  }
  return null;
}

/** Face centres in ship coordinates, in metres from the grid origin. */
export const faceCenter = (part, normal, offset = PITCH / 2) =>
  part.at.map((n,i) => n * PITCH + normal[i] * offset);

/** Exclude occupied cells and equipment clearances, even on the edge of the editor grid. */
export function hullOpenings(bp) {
  const exposed = new Map(bp.parts.map(p => [p.id,[]]));
  for (const { id, normal } of exteriorSockets(bp)) exposed.get(id).push(normal);
  const locks = [], escapes = [];
  let service;
  for (const part of bp.parts) {
    const { id, type } = part;
    const open = exposed.get(id);
    if (!open.length) continue;
    const normal = preferredFace(part,open,sides);
    const hatch = { id, normal, position:faceCenter(part,normal) };
    if (type === 'airlock') locks.push({ ...hatch, kind:'airlock' });
    else if (id === bp.root || CATALOG[type].crew) {
      const exit = { ...hatch, kind:'escape' };
      if (id === bp.root) escapes.unshift(exit);
      else escapes.push(exit);
    } else if (!service) {
      service = { ...hatch, kind:'service' };
    }
  }
  // A buried command module can still dispatch a service unit via the outer hull.
  if (!escapes.length && service) escapes.push(service);
  return { exposed, hatches:[...locks,...escapes] };
}

/** Prefer a requested working exit, then working airlocks, then capsule escape hatches. */
export function resolveHatch(f, preferred) {
  const { hatches } = hullOpenings(f.blueprint);
  const working = hatches.filter(h => f.health[h.id] > 0);
  // A manual escape hatch still opens after loss of the last command system.
  return working.find(h => h.id === preferred) ?? working[0] ?? hatches.find(h => h.kind === 'escape') ?? null;
}
