import { CATALOG, SCALES } from './yard-catalog.mjs';
import { connectedIds, MAX_CELL, rotated, sockets } from './yard-grid.mjs';
import { positionSection, section, sectionOffsets } from './yard-section.mjs';
import { STARTERS } from './yard-starters.mjs';

export { CATALOG, SCALES, PITCH, stats, isSailplane } from './yard-catalog.mjs';
export { connectedIds, links, sockets, orient, forward, rotated } from './yard-grid.mjs';

export const MAX_PARTS = 256;
export const MAX_JSON_LENGTH = 128 * 1024;
const MAX_HISTORY = 80;
const approved = new WeakSet();
const approvedParts = new WeakSet();

export function blueprintId() {
  return globalThis.crypto?.randomUUID?.() ?? `ship-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function exactFields(value, keys, kind) {
  if (!value || typeof value !== 'object' || Array.isArray(value) ||
      Object.keys(value).length !== keys.length || !keys.every(key => Object.hasOwn(value, key))) {
    throw new Error(`Invalid ${kind}. Expected only ${keys.join(', ')}.`);
  }
}

function validId(id) {
  return typeof id === 'string' && /^[a-z0-9][a-z0-9_-]{0,47}$/i.test(id) && !Object.hasOwn(Object.prototype, id);
}

function triple(vector, check) {
  return Array.isArray(vector) && vector.length === 3 && [0,1,2].every(i => check(vector[i]));
}

function validatePart(part, plane) {
  // Unchanged frozen blocks can be shared across the entire undo history.
  if (approvedParts.has(part)) return part;
  const fields = ['id', 'type', 'at', 'rotation', 'scale', 'stage'];
  const panel = CATALOG[part?.type]?.pressure;
  if (panel && Object.hasOwn(part,'side')) fields.push('side');
  exactFields(part, fields, 'block');
  const { id, type, at, rotation, scale, stage } = part;
  if (!validId(id)) throw new Error('Each block needs a short alphanumeric ID.');
  if (typeof type !== 'string' || !Object.hasOwn(CATALOG, type)) throw new Error('Choose a block from the catalog.');
  if (!triple(at, n => Number.isInteger(n) && Math.abs(n) <= MAX_CELL)) {
    throw new Error(`Snap the block to a whole grid cell within ±${MAX_CELL}.`);
  }
  if (!triple(rotation, n => [0,90,180,270].includes(n))) throw new Error('Use 0°, 90°, 180° or 270° on each axis.');
  if (!SCALES.includes(scale)) throw new Error('Choose half, standard or heavy size.');
  if (!Number.isInteger(stage) || stage < 0 || stage > 9) throw new Error('Choose a stage from 0 to 9.');
  // Remember the local handedness when a section rotates across the centreline.
  const side = Object.hasOwn(part,'side') ? part.side : at[0] < plane ? -1 : 1;
  if (side !== 1 && side !== -1) throw new Error('Choose the left or right wing.');
  const block = Object.freeze({ id, type, at: Object.freeze([...at]), rotation: Object.freeze([...rotation]),
    scale, stage, ...(panel && { side }) });
  approvedParts.add(block);
  return block;
}

/** Validate external data before editing, previewing or launching it. */
export function validateBlueprint(bp) {
  if (approved.has(bp)) return bp;
  exactFields(bp, ['version', 'id', 'name', 'root', 'parts'], 'blueprint');
  const { version, id, name, root } = bp;
  if (version !== 1) throw new Error('This Shipyard reads version 1 blueprints.');
  if (!validId(id)) throw new Error('The blueprint needs a short alphanumeric ID.');
  if (typeof name !== 'string' || !name.trim() || name.length > 64 || /[\p{Cc}<>]/u.test(name)) {
    throw new Error('Give the blueprint a plain name of 1 to 64 characters.');
  }
  if (!Array.isArray(bp.parts) || !bp.parts.length || bp.parts.length > MAX_PARTS) {
    throw new Error(`Build with 1 to ${MAX_PARTS} blocks.`);
  }
  const ids = new Set(), cells = new Set(), parts = [];
  const plane = bp.parts.find(p => p?.id===root)?.at?.[0];
  for (const raw of bp.parts) {
    const part = validatePart(raw,plane);
    const cell = part.at.join();
    if (ids.has(part.id)) throw new Error(`Duplicate block ID ${part.id}.`);
    if (cells.has(cell)) throw new Error(`Cell ${cell} is occupied. Choose an empty cell.`);
    ids.add(part.id);
    cells.add(cell);
    parts.push(part);
  }
  const command = parts.find(part => part.id === root);
  if (!command || !CATALOG[command.type].control) throw new Error('Set a command block as the root.');
  if (command.stage !== 0) throw new Error('Keep the root on stage 0.');
  const design = Object.freeze({ version, id, name: name.trim(), root, parts: Object.freeze(parts) });
  const connected = connectedIds(design);
  const isolated = parts.find(part => !connected.has(part.id));
  if (isolated) {
    throw new Error(`${CATALOG[isolated.type].name} at ${isolated.at.join()} is disconnected. Join a face to the ship.`);
  }
  approved.add(design);
  return design;
}

export function importBlueprint(text) {
  if (typeof text !== 'string' || text.length > MAX_JSON_LENGTH) throw new Error('Choose a blueprint under 128K characters.');
  let design;
  try { design = JSON.parse(text); }
  catch { throw new Error('Invalid JSON. Paste one complete blueprint.'); }
  return validateBlueprint(design);
}

export function sameDesign(a, b) {
  return a === b || JSON.stringify(a) === JSON.stringify(b);
}

export const exportBlueprint = bp => JSON.stringify(validateBlueprint(bp), null, 2);

function makePart(id, { type, at, rotation = [0,0,0], scale = 1, stage = 0 }) {
  return { id, type, at, rotation, scale, stage };
}

export function newBlueprint(name = 'Untitled', type = 'cockpit') {
  const part = makePart('p1', { type, at: [0,0,0] });
  return validateBlueprint({ version: 1, id: blueprintId(), name, root: part.id, parts: [part] });
}

export function starter(key = 'tug') {
  if (!Object.hasOwn(STARTERS, key)) throw new Error('Choose a Shipyard starter.');
  const layout = STARTERS[key]();
  const parts = layout.parts.map((part, i) => makePart(`p${i + 1}`, part));
  const root = parts.find(part => CATALOG[part.type].control).id;
  return validateBlueprint({ version: 1, id: blueprintId(), name: layout.name, root, parts });
}

function nextId(parts) {
  const ids = new Set(parts.map(part => part.id));
  let i = parts.length + 1;
  while (ids.has(`p${i}`)) i++;
  return `p${i}`;
}

function reflected(part, plane) {
  const [x,y,z] = part.at, [rx, ry, rz] = part.rotation;
  return { ...part, ...(part.side && {side:-part.side}), at: [2 * plane - x, y, z], rotation: [rx, (360 - ry) % 360, (360 - rz) % 360] };
}

function changePart(part, command) {
  switch (command.op) {
    case 'move': return { ...part, at: command.at };
    case 'rotate': return { ...part, rotation: rotated(part, command.axis, command.turns) };
    case 'resize': return { ...part, scale: command.scale };
    case 'stage': return { ...part, stage: command.stage };
    case 'replace': {
      const replacement = { ...part, type:command.type };
      if (!CATALOG[command.type]?.pressure) delete replacement.side;
      return replacement;
    }
    case 'delete': return null;
    default: throw new Error('Unknown Shipyard edit.');
  }
}

function moveSection(bp, { id, ids, at, rotation, mirror }) {
  if (mirror) throw new Error('Move one section at a time. Turn off symmetry.');
  if (!triple(at, Number.isInteger)) throw new Error('Choose a whole grid cell for the pivot.');
  if (!triple(rotation, n => [0,90,180,270].includes(n))) throw new Error('Rotate in quarter turns.');
  const group = section(bp,id,ids);
  const moved = positionSection(sectionOffsets(group,rotation),at);
  const placed = new Map(moved.map(p => [p.id,p]));
  const design = validateBlueprint({ ...bp, parts:bp.parts.map(p => placed.get(p.id) ?? p) });
  if (!sockets(group.remainder).some(socket => socket.at.join() === at.join())) {
    throw new Error('Attach the pivot to a free face on the ship.');
  }
  return design;
}

/** A failed command leaves the entire ship unchanged, including its mirrored side. */
export function edit(blueprint, command) {
  const bp = validateBlueprint(blueprint);
  const { op, id, mirror } = command;
  if (op === 'rename') return validateBlueprint({ ...bp, name: command.name });
  if (op === 'root') return validateBlueprint({ ...bp, root: id });
  if (op === 'section') return moveSection(bp,command);
  const plane = bp.parts.find(part => part.id === bp.root).at[0];
  const source = bp.parts.find(part => part.id === id);
  if (op !== 'add' && !source) throw new Error('Select a block on the ship.');
  if (op === 'add' || op === 'mirror') {
    const parts = [...bp.parts];
    const block = op === 'add' ? validatePart(makePart(nextId(parts), command),plane) : source;
    if (op === 'add') parts.push(block);
    if (op === 'mirror' && block.at[0] === plane) throw new Error('Select a block off the centreline to mirror it.');
    if ((mirror || op === 'mirror') && block.at[0] !== plane) {
      parts.push({ ...reflected(block, plane), id: nextId(parts) });
    }
    return validateBlueprint({ ...bp, parts });
  }
  if (id === bp.root && op === 'delete') throw new Error('Set a different command block as root before removing this one.');
  const changed = op === 'delete' ? null : validatePart(changePart(source, command),plane);
  let partner;
  if (mirror && source.at[0] !== plane) {
    const opposite = reflected(source, plane).at.join();
    partner = bp.parts.find(part => part.at.join() === opposite && part.type === source.type);
    if (!partner) throw new Error('No matching block opposite. Turn off symmetry or mirror the block first.');
  }
  const parts = bp.parts.map(part => {
    if (part === source) return changed;
    if (part === partner) {
      if (op === 'move') return { ...partner, at: reflected(changed, plane).at };
      if (op === 'rotate') return { ...partner, rotation: reflected(changed, plane).rotation };
      return changePart(partner, command);
    }
    return part;
  }).filter(Boolean);
  return validateBlueprint({ ...bp, parts });
}

/** History is local to one design. Preview via edit() without spending undo steps. */
export function createEditor(initial) {
  let blueprint = validateBlueprint(initial);
  const past = [], future = [];
  function restore(from, to) {
    if (from.length) {
      to.push(blueprint);
      blueprint = from.pop();
    }
    return blueprint;
  }
  return {
    get blueprint() { return blueprint; },
    get canUndo() { return past.length > 0; },
    get canRedo() { return future.length > 0; },
    apply(command) {
      const next = edit(blueprint, command);
      past.push(blueprint);
      if (past.length > MAX_HISTORY) past.shift();
      future.length = 0;
      blueprint = next;
      return blueprint;
    },
    undo: () => restore(past, future),
    redo: () => restore(future, past),
  };
}
