import { composed, connectedIds, links, MAX_CELL, orient, reserved, sockets } from './yard-grid.mjs';

/** Include anything that would be stranded by lifting the chosen blocks. */
export function branch(bp, ids) {
  const picked = new Set(ids);
  const retained = connectedIds({ root:bp.root, parts:bp.parts.filter(p => !picked.has(p.id)) });
  return bp.parts.filter(p => !retained.has(p.id)).map(p => p.id);
}

/** A section has a pivot and leaves an independently connected ship. */
export function section(bp, id, ids) {
  if (!Array.isArray(ids) || !ids.includes(id)) throw new Error('Choose a pivot in the section.');
  const picked = new Set(ids);
  if (picked.has(bp.root)) throw new Error('Keep the command root on the ship. Choose another block.');
  const parts = bp.parts.filter(p => picked.has(p.id));
  if (parts.length !== ids.length) throw new Error('Select each installed block only once.');
  if (connectedIds({ root:id, parts }).size !== parts.length) {
    throw new Error('Keep the section connected. Tap a block that shares a face.');
  }
  const remainder = { ...bp, parts:bp.parts.filter(p => !picked.has(p.id)) };
  if (connectedIds(remainder).size !== remainder.parts.length) {
    throw new Error('That would leave a loose block. Keep it in the section.');
  }
  return { id, ids, parts, remainder, pivot:parts.find(p => p.id === id) };
}

/** Keyboard and touch alternative to picking a neighbour in the 3D view. */
export function sectionChoices(bp, { id, ids }) {
  const picked = new Set(ids), choices = new Set(ids);
  for (const [a,b] of links(bp)) {
    if (picked.has(a.id)) choices.add(b.id);
    if (picked.has(b.id)) choices.add(a.id);
  }
  return bp.parts.filter(p => choices.has(p.id) && p.id !== id && p.id !== bp.root);
}

/** Preserve each block's local axes as well as its offset from the pivot. */
export function sectionOffsets({ parts, pivot }, rotation) {
  const turn = { rotation };
  return parts.map(p => ({
    ...p, rotation:composed(p,turn),
    at:orient(turn,p.at.map((n,i) => n-pivot.at[i])),
  }));
}

const translate = (offset, at) => offset.map((n,i) => n+at[i]);

export function positionSection(offsets, at) {
  return offsets.map(p => ({ ...p, at:translate(p.at,at) }));
}

/** Check only contacts between the two rigid pieces while listing sockets. */
export function sectionSockets(remainder, offsets) {
  const solid = new Set(remainder.parts.map(p => p.at.join()));
  const blocked = new Set(solid), panels = new Set(solid);
  for (const p of remainder.parts) for (const cell of reserved(p)) {
    blocked.add(cell.join());
    if (p.side) panels.add(cell.join());
  }
  const clearance = offsets.flatMap(p => reserved(p).map(cell => ({ cell, avoid:p.side ? blocked : panels })));
  const seen = new Set();
  return sockets(remainder).filter(({ at }) => {
    const key = at.join();
    if (seen.has(key)) return false;
    seen.add(key);
    for (const part of offsets) {
      const cell = translate(part.at,at);
      if (cell.some(n => Math.abs(n)>MAX_CELL) || blocked.has(cell.join())) return false;
    }
    return clearance.every(({cell,avoid}) => !avoid.has(translate(cell,at).join()));
  });
}
