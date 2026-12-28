import assert from 'node:assert/strict';
import test from 'node:test';
import {
  CATALOG, connectedIds, createEditor, edit, exportBlueprint, forward, importBlueprint, links,
  MAX_JSON_LENGTH, MAX_PARTS, newBlueprint, orient, rotated, SCALES, sockets, starter, stats, validateBlueprint,
} from './yard-blueprint.mjs';
import { createLibrary } from './yard-library.mjs';

test('every starter round trips, balances thrust and survives dropping its boosters', () => {
  for (const key of ['tug', 'station', 'explorer', 'carrier', 'cirrus']) {
    const bp = starter(key);
    assert.deepEqual(importBlueprint(exportBlueprint(bp)), bp);
    assert.notEqual(starter(key).id, bp.id);
    const core = { ...bp, parts: bp.parts.filter(p => !p.stage) };
    for (const design of [bp, core]) {
      assert.equal(connectedIds(design).size, design.parts.length);
      for (const axis of [0,1]) {
        let offset = 0, torque = 0;
        for (const part of design.parts) {
          const spec = stats(part);
          offset += part.at[axis] * (spec.massKg + spec.fuelKg);
          torque += part.at[axis] * spec.thrustN;
          if (spec.thrustN) {
            assert.deepEqual(forward(part), [0,0,-1]);
            assert.ok(design.parts.some(p => stats(p).fuelKg && stats(p).fuel === spec.fuel));
          }
        }
        if (key !== 'station') assert.equal(offset, 0);
        assert.equal(torque, 0);
      }
      const sum = field => design.parts.reduce((total, part) => total + stats(part)[field], 0);
      assert.ok(sum('outputKW') >= sum('powerKW'));
      assert.ok(sum('coolingKW') >= sum('heatKW'));
      if (key !== 'station') assert.ok(sum('thrustN') > 0);
    }
  }
});

test('the catalog gives all drives compatible tankage and scales footprint independently of pitch', () => {
  for (const [type, spec] of Object.entries(CATALOG)) {
    if (spec.thrustN) {
      assert.ok(spec.ispS > 0);
      assert.ok(Object.values(CATALOG).some(t => t.fuel === spec.fuel && t.fuelKg > 0));
    }
    for (const scale of SCALES) {
      const block = stats({ type, scale });
      assert.equal(block.massKg, spec.massKg * scale ** 3);
      assert.equal(block.thrustN, spec.thrustN * scale ** 2);
      assert.ok(block.price > 0 && block.maxLoadN > 0);
    }
  }
  const bp = edit(newBlueprint(), { op: 'add', type: 'tank', at: [0,0,1], scale: 0.5 });
  const large = edit(bp, { op: 'resize', id: bp.root, scale: 1.25 });
  assert.deepEqual(links(large), [[large.parts[0], large.parts[1]]]);
});

test('quarter turns track global axes across all 24 distinct orientations', () => {
  const poses = new Set();
  for (const x of [0,90,180,270]) {
    for (const y of [0,90,180,270]) {
      for (const z of [0,90,180,270]) {
        const part = { rotation: [x,y,z] };
        const basis = p => [forward(p), orient(p, [0,1,0])];
        poses.add(basis(part).join());
        const turn = { rotation: rotated(part, 'x') };
        const back = { rotation: rotated(turn, 'x', -1) };
        assert.deepEqual(basis(part), basis(back));
      }
    }
  }
  assert.equal(poses.size, 24);
  assert.deepEqual(forward({ rotation: [0,90,0] }), [-1,0,0]);
  assert.deepEqual(forward({ rotation: [90,0,0] }), [0,1,0]);
});

test('snap ports enforce clearance, connectivity and single occupancy after editing', () => {
  const bp = edit(newBlueprint(), { op: 'add', type: 'chemical', at: [0,0,1] });
  const add = at => edit(bp, { op: 'add', type: 'truss', at });
  assert.throws(() => add([0,0,0]), /occupied/);
  assert.throws(() => add([1,1,0]), /disconnected/);
  assert.throws(() => add([0,0,2]), /aft/);
  assert.equal(sockets(bp).length, 9);
  const turned = edit(bp, { op: 'rotate', id: 'p2', axis: 'y' });
  assert.ok(!sockets(turned).some(s => s.at.join() === '1,0,1'));
  assert.throws(() => edit(turned, { op: 'rotate', id: 'p2', axis: 'y' }), /aft/);
  const branch = add([1,0,1]);
  assert.throws(() => edit(branch, { op: 'delete', id: 'p2' }), /disconnected/);
  assert.throws(() => edit(bp, { op: 'stage', id: bp.root, stage: 1 }), /root/);
  assert.throws(() => edit(bp, { op: 'delete', id: bp.root }), /root/);
  const dual = edit(bp, { op: 'replace', id: 'p2', type: 'bridge' });
  const transferred = edit(dual, { op: 'root', id: 'p2' });
  assert.equal(edit(transferred, { op: 'delete', id: bp.root }).root, 'p2');
});

test('mirrored changes and history are atomic, including failures and redo branches', () => {
  const editor = createEditor(newBlueprint());
  const at = [1,0,0];
  const pair = editor.apply({ op: 'add', type: 'rcs', at, mirror: true });
  at[0] = 5;
  assert.deepEqual(pair.parts.map(p => p.at[0]), [0,1,-1]);
  const common = { id: 'p2', mirror: true };
  const spun = editor.apply({ ...common, op: 'rotate', axis: 'y' });
  assert.deepEqual(forward(spun.parts[1]), [-1,0,0]);
  assert.deepEqual(forward(spun.parts[2]), [1,0,0]);
  assert.throws(() => { pair.parts[1].at[0] = 7; }, TypeError);
  assert.equal(editor.undo(), pair);
  assert.throws(() => editor.apply({ ...common, op: 'move', at: [0,0,1] }), /occupied/);
  assert.equal(editor.redo(), spun);
  const staged = editor.apply({ ...common, op: 'stage', stage: 2 });
  assert.deepEqual(staged.parts.map(p => p.stage), [0,2,2]);
  assert.equal(editor.undo(), spun);
  assert.equal(editor.apply({ ...common, op: 'delete' }).parts.length, 1);
  assert.equal(editor.canRedo, false);
  const single = editor.apply({ op: 'add', type: 'wing', at: [-1,0,0] });
  assert.throws(() => editor.apply({ ...common, op: 'delete' }), /No matching/);
  const mirrored = editor.apply({ op: 'mirror', id: single.parts[1].id });
  assert.deepEqual(mirrored.parts[2].at, [1,0,0]);
  editor.apply({ op: 'move', id: single.parts[1].id, at: [0,0,1] });
  assert.deepEqual(editor.blueprint.parts[1].at, [0,0,1]);
});

test('sockets only offer cells inside the build grid', () => {
  const bp = newBlueprint();
  const corner = edit(bp, { op: 'move', id: bp.root, at: [64,-64,64] });
  const open = sockets(corner);
  assert.equal(open.length, 3);
  for (const { at } of open) edit(corner, { op: 'add', type: 'truss', at });
});

test('malformed and excessive imports cannot inject engineering data or invalid blocks', () => {
  const bp = starter();
  const first = bp.parts[0];
  for (const invalid of [null, 42, { ...bp, id: '__proto__' }, { ...bp, name: ' ' }, { ...bp, version: 8 },
    { ...bp, root: 'absent' }, { ...bp, parts: [] }, { ...bp, parts: Array(MAX_PARTS + 1).fill(first) }]) {
    assert.throws(() => importBlueprint(JSON.stringify(invalid)));
  }
  for (const change of [{ type: 'constructor' }, { at: [1.2,0,0] }, { at: [0,0,65] }, { scale: '1' },
    { rotation: [0,45,0] }, { stage: -1 }, { stage: 10 }, { massKg: -42 }, { id: bp.root }]) {
    const parts = [{ ...first, ...change }, ...bp.parts.slice(1)];
    assert.throws(() => importBlueprint(JSON.stringify({ ...bp, parts })));
  }
  assert.throws(() => validateBlueprint({ ...bp, parts: [,first] }));
  assert.throws(() => importBlueprint('['), /JSON/);
  assert.throws(() => importBlueprint(' '.repeat(MAX_JSON_LENGTH + 1)), /128K/);
});

function memory(initial = null) {
  let value = initial;
  return () => ({ getItem: () => value, setItem(key, text) { value = text; } });
}

test('autosave leaves unreadable or newer libraries intact', () => {
  const ship = starter();
  for (const raw of ['{', JSON.stringify({ version: 2, designs: [ship] })]) {
    const storage = memory(raw);
    const library = createLibrary(storage);
    library.saveDraft(ship);
    assert.equal(library.draft, ship);
    assert.equal(library.saved, false);
    assert.equal(storage().getItem(), raw);
  }
});

test('named files and unsaved changes reload separately, even with identical imported IDs', () => {
  const storage = memory();
  const library = createLibrary(storage);
  const saved = library.save(starter());
  const copy = library.copy(saved.id);
  const imported = library.import(exportBlueprint(saved));
  assert.equal(new Set([saved.id, copy.id, imported.id]).size, 3);
  library.saveDraft(edit(saved, { op: 'resize', id: saved.root, scale: 0.5 }));
  library.rename(saved.id, 'Repair skiff');
  library.delete(copy.id);
  const restored = createLibrary(storage);
  assert.equal(restored.saved, true);
  assert.equal(restored.list.length, 2);
  assert.equal(restored.draft.name, 'Repair skiff');
  assert.equal(restored.draft.parts[1].scale, 0.5);
  assert.equal(restored.load(saved.id).parts[1].scale, 1);
  assert.throws(() => restored.load(copy.id));
  restored.delete(saved.id);
  assert.equal(createLibrary(storage).draft, null);
});

test('quota, corruption and a second tab can never silently replace another good design', () => {
  const ship = starter();
  const storage = memory(JSON.stringify({ version: 1, designs: [null, ship] }));
  const first = createLibrary(storage), second = createLibrary(storage);
  assert.deepEqual(first.load(ship.id), ship);
  first.rename(ship.id, 'Original');
  second.rename(ship.id, 'Conflict');
  assert.equal(second.saved, false);
  assert.equal(createLibrary(storage).load(ship.id).name, 'Original');
  for (const target of [() => { throw new Error(); }, () => ({ getItem: () => null, setItem() { throw new Error(); } })]) {
    const library = createLibrary(target);
    library.save(ship);
    library.saveDraft(ship);
    assert.equal(library.draft, ship);
    assert.equal(library.load(ship.id), ship);
    assert.equal(library.saved, false);
  }
});
