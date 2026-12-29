import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, newBlueprint, orient, rotated, sockets, starter } from './yard-blueprint.mjs';
import { createDraft } from './yard-draft.mjs';

function workbench(bp = starter()) {
  const saved = [];
  const draft = createDraft({ draft:bp, list:[], saveDraft:value => saved.push(value) });
  return { draft, saved };
}

test('a branch turns about its pivot in ship axes and costs one edit, including autosave', () => {
  let ship = newBlueprint();
  for (const [type,at,rotation,scale,stage] of [
    ['tank',[1,0,0],[90,90,180],1.25,2],
    ['dock',[1,1,0],[90,0,0],1,1],
    ['truss',[2,1,0],[270,180,90],.5,1],
  ]) ship = edit(ship,{ op:'add', type, at, rotation, scale, stage });
  const { draft,saved } = workbench(ship);
  const originalCentre = draft.report.com;
  draft.select('p2');
  draft.moveSection();
  assert.deepEqual(draft.section.ids,['p2','p3','p4']);
  draft.liftSection();
  const turns = [['x',1],['y',-1],['z',1]];
  for (const [axis,n] of turns) draft.change({ op:'rotate', axis, turns:n },true);
  const at = [0,0,1];
  const preview = draft.preview(at,true);
  assert.deepEqual(preview.part.map(p => p.at),[at,[0,-1,1],[0,-1,2]]);
  assert.equal(draft.canUndo,false);
  assert.equal(draft.bp,ship);
  assert.deepEqual(saved,[ship]);
  draft.place(at,true);
  const moved = draft.bp;
  assert.deepEqual(draft.report,preview.report);
  assert.notDeepEqual(draft.report.com,originalCentre);
  assert.equal(moved.parts[0],ship.parts[0]);
  assert.equal(moved.root,ship.root);
  assert.deepEqual(moved.parts.slice(1),preview.part);
  for (const [index,part] of ship.parts.entries()) {
    const next = moved.parts[index];
    for (const key of ['id','type','stage','scale']) assert.equal(next[key],part[key]);
    if (part.id === ship.root) continue;
    let expected = part;
    for (const [axis,n] of turns) expected = { rotation:rotated(expected,axis,n) };
    for (const basis of [[1,0,0],[0,1,0],[0,0,1]]) assert.deepEqual(orient(next,basis),orient(expected,basis));
  }
  assert.deepEqual(saved,[ship,moved]);
  draft.change({ op:'undo' });
  assert.equal(draft.bp,ship);
  assert.equal(draft.canUndo,false);
  draft.change({ op:'redo' });
  assert.equal(draft.bp,moved);
  assert.equal(draft.canRedo,false);
});

test('Swift’s multiply attached wing can be assembled from neighbours and repivoted', () => {
  const { draft } = workbench(starter('explorer'));
  draft.select('p15');
  draft.moveSection();
  assert.deepEqual(draft.section.ids,['p15']);
  assert.throws(() => draft.toggleSection('p21'),/adjacent/);
  draft.toggleSection('p17');
  draft.toggleSection('p17');
  assert.deepEqual(draft.section.ids,['p15']);
  for (const id of ['p17','p19','p23']) draft.toggleSection(id);
  assert.deepEqual(draft.section.ids,['p15','p17','p19','p21','p23','p25','p27']);
  assert.throws(() => draft.toggleSection('p23'),/connected/);
  assert.throws(() => draft.pivot('p16'),/pivot/);
  draft.pivot('p17');
  draft.liftSection();
  draft.place([-1,1,2]);
  assert.deepEqual(draft.bp.parts[14].at,[-1,1,3]);
  assert.deepEqual(draft.bp.parts[15].at,[2,0,3]);
  assert.deepEqual(draft.bp.parts[26].at,[-1,1,5]);
});

test('invalid selection, collisions, blocked faces and cancellation leave the draft untouched', () => {
  const { draft,saved } = workbench();
  const initial = draft.bp;
  draft.select(initial.root);
  assert.throws(() => draft.moveSection(),/root/);
  draft.select('p7');
  draft.moveSection();
  assert.deepEqual(draft.section.ids,['p7','p9']);
  draft.toggleSection('p5');
  draft.toggleSection('p5');
  assert.throws(() => draft.toggleSection('p9'),/loose/);
  assert.throws(() => draft.place([0,1,1]),/Lift/);
  draft.liftSection();
  assert.ok(draft.section.sockets.some(s => s.at.join() === '0,1,1'));
  assert.ok(!draft.section.sockets.some(s => s.at.join() === '1,0,-1'));
  for (const [at,reason] of [
    [[1,0,-1],/occupied/], [[1,0,-2],/nose/], [[-64,0,0],/64/],
    [[20,20,20],/disconnected/], [[0,.5,1],/whole/],
  ]) {
    assert.match(draft.preview(at).error,reason);
    assert.throws(() => draft.place(at),reason);
    assert.equal(draft.bp,initial);
  }
  draft.change({ op:'rotate',axis:'z' });
  draft.adjustSection();
  draft.cancel();
  assert.equal(draft.placing,undefined);
  assert.equal(draft.canUndo,false);
  assert.deepEqual(saved,[initial]);
});

test('socket hints agree with full validation through turns, including moving engine clearance', () => {
  const { draft } = workbench();
  draft.select('p3');
  draft.moveSection();
  draft.liftSection();
  for (const axis of ['x','x','y','z']) {
    draft.change({ op:'rotate',axis });
    const { id,ids,rotation,remainder,sockets:hints } = draft.section;
    const valid = new Set();
    for (const {at} of sockets(remainder)) {
      try { edit(draft.bp,{ op:'section',id,ids,rotation,at }); }
      catch { continue; }
      valid.add(at.join());
    }
    assert.ok(valid.size);
    assert.deepEqual(hints.map(s => s.at.join()),[...valid]);
  }
  const command = { op:'section',id:'p3',ids:['p3','p4'],at:[0,1,1],rotation:[0,0,0] };
  for (const [override,reason] of [
    [{ids:['p3']},/loose/], [{ids:['p3','p4','p9']},/connected/],
    [{ids:['p3','p4','p4']},/once/], [{rotation:[45,0,0]},/quarter/],
    [{mirror:true},/symmetry/],
  ]) assert.throws(() => edit(draft.bp,{ ...command,...override }),reason);
});
