import { CATALOG, PITCH } from './yard-catalog.mjs';
import { wingPoints } from './yard-wings.mjs';

export const MAX_CELL = 64;
const AXES = ['x', 'y', 'z'];
const FACES = [[1,0,0], [0,1,0], [0,0,1], [-1,0,0], [0,-1,0], [0,0,-1]];
const CLEARANCE = { nose: [0,0,-1], aft: [0,0,1], below: [0,-1,0], above: [0,1,0] };

function quarterTurn(vector, axis) {
  const [x,y,z] = vector;
  if (axis === 0) return [x, -z || 0, y];
  if (axis === 1) return [z, y, -x || 0];
  return [-y || 0, x, z];
}

/** Three.js XYZ Euler degrees, applied in reverse order to a local vector. */
export function orient({ rotation }, vector) {
  for (let axis = 2; axis >= 0; axis--) {
    const turns = (rotation[axis] / 90 % 4 + 4) % 4;
    if (!Number.isInteger(turns)) throw new Error('Rotate in quarter turns.');
    for (let i = 0; i < turns; i++) vector = quarterTurn(vector, axis);
  }
  return [...vector];
}

export const forward = part => orient(part, CLEARANCE.nose);

// Two axes identify each of the 24 proper orientations of a cube.
const rotations = new Map();
for (const x of [0,90,180,270]) {
  for (const y of [0,90,180,270]) {
    for (const z of [0,90,180,270]) {
      const rotation = [x,y,z];
      const key = [forward({ rotation }), orient({ rotation }, FACES[1])].join();
      if (!rotations.has(key)) rotations.set(key, rotation);
    }
  }
}

/** Rotate around a ship axis, even after a previous quarter turn. */
export function rotated(part, axis, turns = 1) {
  const index = AXES.indexOf(axis);
  if (index < 0 || !Number.isInteger(turns)) throw new Error('Choose an axis and whole quarter turns.');
  let basis = [forward(part), orient(part, FACES[1])];
  for (let count = (turns % 4 + 4) % 4; count > 0; count--) {
    basis = basis.map(vector => quarterTurn(vector, index));
  }
  return [...rotations.get(basis.join())];
}

/** Apply the same ship-axis turn to an already oriented block. */
export function composed(part, turn) {
  if (turn.rotation.every(n => n === 0)) return part.rotation;
  const basis = [forward(part), orient(part, FACES[1])].map(vector => orient(turn, vector));
  return [...rotations.get(basis.join())];
}

function neighbor(at, direction) {
  return at.map((n, i) => n + direction[i]);
}

const footprints = new Map();

// Reserve the complete travel of the moving panel on the two-metre grid.
// Cache the local footprint for each size, then turn it with the hardpoint.
export function reserved(part) {
  const spec = CATALOG[part.type];
  if (spec.clearance) return [neighbor(part.at, orient(part, CLEARANCE[spec.clearance]))];
  if (!spec.pressure) return [];
  const key = part.type+part.scale;
  if (!footprints.has(key)) {
    const cells = new Map(), steps = part.type==='swingWing' ? 32 : 0;
    for (let i=0;i<=steps;i++) {
      for (const point of wingPoints({...part,side:1},steps ? i/steps : 0,.32)) {
        const cell = point.map(n => Math.round(n/PITCH));
        if (cell.some(Boolean)) cells.set(cell.join(),cell);
      }
    }
    footprints.set(key,[...cells.values()]);
  }
  return footprints.get(key).map(([x,y,z]) => neighbor(part.at,orient(part,[part.side*x,y,z])));
}

/** Undirected mechanical joints. Each adjacent pair occurs exactly once. */
export function links({ parts }) {
  const cells = new Map(parts.map(part => [part.at.join(), part]));
  const joints = [];
  const panels = new Set(), keepClear = new Set();
  for (const part of parts) {
    const { name, clearance, pressure } = CATALOG[part.type];
    for (const cell of reserved(part)) {
      const key = cell.join(), obstruction = cells.get(key);
      if (panels.has(key) || (pressure && (obstruction || keepClear.has(key)))) {
        throw new Error(`Keep wing space clear at ${key}. Move or rotate ${name}.`);
      }
      if (obstruction) {
        throw new Error(`Keep the ${clearance} face of ${name} clear. Move ${CATALOG[obstruction.type].name} or rotate ${name}.`);
      }
      (pressure ? panels : keepClear).add(key);
    }
    for (const direction of FACES.slice(0, 3)) {
      const other = cells.get(neighbor(part.at, direction).join());
      if (other) joints.push([part, other]);
    }
  }
  return joints;
}

/** Cells reachable through an exposed hardpoint. A corner can have two sockets. */
export function sockets({ parts }, limit = MAX_CELL) {
  const unavailable = new Set();
  for (const part of parts) {
    unavailable.add(part.at.join());
    for (const cell of reserved(part)) unavailable.add(cell.join());
  }
  const open = [];
  for (const part of parts) {
    for (const normal of FACES) {
      const at = neighbor(part.at, normal);
      if (at.some(n => Math.abs(n) > limit)) continue;
      if (!unavailable.has(at.join())) open.push({ id: part.id, at, normal: [...normal] });
    }
  }
  return open;
}

/** A vacant hardpoint in a sealed void cannot serve as a window or EVA exit. */
export function exteriorSockets(bp) {
  const solid = new Set(bp.parts.map(p => p.at.join()));
  const rows = new Set(bp.parts.map(p => p.at.slice(1).join()));
  const outside = new Map();
  return sockets(bp, Infinity).filter(({ at }) => {
    const queue = new Map([[at.join(),at]]);
    let open = false;
    for (const [key,cell] of queue) {
      if (outside.has(key)) { open = outside.get(key); break; }
      // An empty row has a clear line to space along X.
      if (!rows.has(cell.slice(1).join()) || Math.abs(cell[0]) > MAX_CELL) { open = true; break; }
      for (const direction of FACES) {
        const next = neighbor(cell,direction);
        if (!solid.has(next.join())) queue.set(next.join(),next);
      }
    }
    for (const key of queue.keys()) outside.set(key,open);
    return open;
  });
}

/** Walk from the root. Filtering parts first also handles stage release or broken joints. */
export function connectedIds(bp) {
  const adjacent = new Map(bp.parts.map(part => [part.id, []]));
  for (const [a, b] of links(bp)) {
    adjacent.get(a.id).push(b.id);
    adjacent.get(b.id).push(a.id);
  }
  const ids = new Set();
  if (adjacent.has(bp.root)) ids.add(bp.root);
  for (const id of ids) {
    for (const neighborId of adjacent.get(id)) ids.add(neighborId);
  }
  return ids;
}
