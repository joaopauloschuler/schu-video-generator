import test from 'node:test';
import assert from 'node:assert/strict';
import { newBlueprint, starter } from './yard-blueprint.mjs';
import { createDraft } from './yard-draft.mjs';
import { createLibrary } from './yard-library.mjs';

function fresh() {
  let text = null;
  const storage = { getItem:() => text, setItem:(_,data) => { text = data; } };
  const library = createLibrary(() => storage);
  const reload = () => createDraft(createLibrary(() => storage));
  return { library, draft:createDraft(library), reload };
}

test('a configured, mirrored preview forecasts the actual design without saving or spending history', () => {
  const { draft,library } = fresh();
  const initial = draft.bp;
  draft.configure({ mode:'engineering', environment:'air' });
  draft.start('truss');
  draft.change({ op:'rotate',axis:'x',turns:-1 });
  draft.change({ op:'resize',scale:1.25 });
  draft.change({ op:'stage',stage:3 });
  const at = [3,0,1];
  const { report } = draft.preview(at,true);
  assert.ok(report.massKg > draft.report.massKg);
  assert.equal(draft.canUndo,false);
  assert.equal(library.draft,initial);
  draft.place(at,true);
  assert.deepEqual(draft.report,report);
  assert.equal(draft.selected.stage,3);
  assert.equal(draft.selected.scale,1.25);
  assert.equal(draft.bp.parts.length,initial.parts.length+2);
  assert.equal(library.draft,draft.bp);
  draft.change({op:'undo'});
  assert.equal(draft.bp,initial);
  assert.equal(draft.selected,undefined);
  draft.change({op:'redo'});
  assert.deepEqual(draft.bp.parts.at(-1).at,[-3,0,1]);
});

test('invalid targets keep the tool armed, valid moves reuse the block and cancellation ends placement', () => {
  const { draft } = fresh();
  draft.open(newBlueprint());
  draft.start('chemical');
  const bad = [0,0,-1];
  assert.match(draft.preview(bad).error,/aft/);
  assert.throws(() => draft.place(bad),/aft/);
  assert.equal(draft.placing,'add');
  draft.place([0,0,1]);
  const id = draft.selected.id;
  draft.move();
  assert.match(draft.preview([0,0,0]).error,/occupied/);
  draft.place([1,0,0]);
  assert.equal(draft.selected.id,id);
  assert.equal(draft.bp.parts.length,2);
  draft.move();
  draft.cancel();
  assert.equal(draft.selected.id,id);
  assert.equal(draft.placing,undefined);
  draft.change({op:'delete'});
  assert.equal(draft.bp.parts.length,1);
});

test('restoring an edited draft preserves its saved version and unrelated history ends on open', () => {
  const { draft,library,reload } = fresh();
  assert.equal(reload().dirty,false);
  draft.change({ op:'rename',name:'Rover' });
  assert.equal(reload().dirty,true);
  draft.save();
  const saved = draft.bp;
  assert.equal(reload().named,true);
  draft.change({ op:'rename',name:'Exploration' });
  assert.equal(library.load(saved.id),saved);
  assert.equal(reload().bp.name,'Exploration');
  assert.equal(reload().dirty,true);
  draft.change({ op:'undo' });
  assert.equal(draft.dirty,false);
  draft.open(starter('station'),true);
  assert.equal(draft.canRedo,false);
  assert.equal(draft.canUndo,false);
  assert.equal(draft.dirty,false);
});

test('creative warnings become engineering launch gates without mutating the blueprint', () => {
  const { draft } = fresh();
  const blank = newBlueprint();
  draft.open(blank);
  assert.ok(draft.report.canLaunch);
  assert.ok(draft.report.warnings.length);
  draft.configure({ mode:'engineering' });
  assert.equal(draft.report.canLaunch,false);
  assert.ok(draft.report.errors.length);
  assert.equal(draft.bp,blank);
  assert.equal(draft.canUndo,false);
});
