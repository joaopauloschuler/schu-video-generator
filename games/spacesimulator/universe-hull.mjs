import { CATALOG, PITCH, forward, links, orient, validateBlueprint } from './yard-blueprint.mjs';
import { faceCenter, hullOpenings, preferredFace } from './yard-hatches.mjs';

function roomKind(part) {
  const spec = CATALOG[part.type];
  if (spec.control || spec.group === 'Living space' || ['science','cargo'].includes(part.type)) return 'cabin';
  if (['node','hull','adapter','dock'].includes(part.type)) return 'corridor';
  return 'duct';
}

function windows(part, exposed, hatch) {
  const order = [[1,0,0],[-1,0,0],[0,0,1],[0,1,0],[0,-1,0]];
  if (CATALOG[part.type].control) order.unshift([0,0,-1]);
  else order.push([0,0,-1]);
  const normal = preferredFace(part,exposed.filter(n => n !== hatch?.normal),order);
  if (!normal) return [];
  return [{ normal, position:faceCenter(part,normal), panoramic:part.type === 'bridge' }];
}

/** Build once per immutable blueprint. All vectors use ship axes and positions use metres. */
export function buildHull(blueprint) {
  const bp = validateBlueprint(blueprint);
  const { exposed, hatches } = hullOpenings(bp);
  const exits = new Map(hatches.map(h => [h.id,h]));
  const levels = [...new Set(bp.parts.map(p => p.at[1]))].sort((a,b) => a-b);
  const decks = levels.map((y,index) => ({ number:index+1, y:y*PITCH, ids:[] }));
  const rooms = bp.parts.map(part => {
    const { id, type, at } = part;
    const deck = decks[at[1] - levels[0]];
    deck.ids.push(id);
    const hatch = exits.get(id) ?? null;
    const kind = roomKind(part);
    return {
      id, type, part, name:CATALOG[type].name, kind, deck:deck.number,
      center:at.map(n => n*PITCH), forward:forward(part), up:orient(part,[0,1,0]),
      doors:[], hatch, windows:kind === 'cabin' ? windows(part,exposed.get(id),hatch) : [],
    };
  });
  const byId = new Map(rooms.map(r => [r.id,r]));
  const doors = [];
  for (const [a,b] of links(bp)) {
    const id = [a.id,b.id].sort().join(':');
    const normal = b.at.map((n,i) => n-a.at[i]);
    const position = faceCenter(a,normal);
    doors.push({ id, a:a.id, b:b.id, position });
    byId.get(a.id).doors.push({ id, to:b.id, normal, position });
    byId.get(b.id).doors.push({ id, to:a.id, normal:normal.map(n => -n || 0), position });
  }
  return { blueprint:bp, root:bp.root, rooms, byId, doors, decks, hatches };
}

function search(hull, start, goal, { blocked, closed } = {}) {
  const parent = new Map();
  if (hull.byId.has(start) && !blocked?.has(start)) parent.set(start,null);
  for (const id of parent.keys()) {
    if (id === goal) break;
    for (const door of hull.byId.get(id).doors) {
      if (closed?.has(door.id) || blocked?.has(door.to) || parent.has(door.to)) continue;
      parent.set(door.to,id);
    }
  }
  return parent;
}

/** Shortest room ID sequence including both ends. No route returns an empty array. */
export function route(hull, from, to, restrictions) {
  const parent = search(hull,from,to,restrictions);
  const path = [];
  for (let id = to; parent.has(id); id = parent.get(id)) path.push(id);
  return path.reverse();
}

/** Rooms sharing atmosphere through open doors, independent of walking hazards. */
export function pressureZone(hull, from, closed) {
  return new Set(search(hull,from,null,{ closed }).keys());
}

/** Return a new set of closed door IDs, sealing every exit from the breached room. */
export function isolate(hull, id, closed) {
  const next = new Set(closed);
  for (const door of hull.byId.get(id).doors) next.add(door.id);
  return next;
}
