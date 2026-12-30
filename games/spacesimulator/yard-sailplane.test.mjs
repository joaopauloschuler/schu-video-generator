import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, exportBlueprint, isSailplane, starter, stats } from './yard-blueprint.mjs';
import { createDraft } from './yard-draft.mjs';
import { analyze, createFlight, inspectFlight, restoreFlight, stage } from './yard-flight.mjs';
import { createLibrary } from './yard-library.mjs';
import { separatedStages } from './yard-separation.mjs';
import { centrelineX } from './yard-spatial.mjs';

const air = { environment:'air', mode:'engineering', position:[0,.65,0], field:1 };
const designs = { albatross:1, dragonfly:1, condor:2, blackSwan:2 };

for (const [key,count] of Object.entries(designs)) {
  test(key + ' lifts on internal devices alone within the engineering limits', () => {
    const bp = starter(key);
    const collectors = bp.parts.filter(p => stats(p).intakeKW);
    assert.equal(collectors.length, count);
    assert.ok(bp.parts.every(p => stats(p).group === 'Sailplane'));
    const depth = key==='blackSwan' ? 1.08 : .65;
    assert.equal(bp.parts.filter(p => stats(p).gearDepthM === depth).length, 2);
    const f = createFlight(bp, air);
    const r = inspectFlight(f);
    assert.equal(r.thrustN + r.rcsN + r.fuelKg, 0);
    assert.equal(r.com[0], 0);
    assert.ok(r.canLaunch && r.cost < r.budget && r.powerKW < r.outputKW);
    if (key==='blackSwan') {
      assert.ok(r.heatKW > r.coolingKW && r.heatKW-r.solar.chargeLossKW < r.coolingKW);
      f.thermalKWh[bp.parts.find(p=>p.type==='swanKeel').id] = r.thermalBattery.capacityKWh;
      const full = inspectFlight(f);
      assert.ok(full.heatKW < full.coolingKW);
      assert.deepEqual(full.warnings,[]);
    } else assert.ok(r.heatKW < r.coolingKW);
    assert.ok(r.contra.relief > 1.35 && r.liftM2 > 0);
    assert.equal(restoreFlight(JSON.parse(JSON.stringify(f))).field, 1);
    f.health[collectors[0].id] = 0;
    assert.equal(inspectFlight(f).contra.intakeKW, r.contra.intakeKW - stats(collectors[0]).intakeKW);
    assert.equal(analyze(bp, { ...air, field:0 }).contra.liftN, 0);
  });
}

test('released panels stay mirrored about the original cockpit', () => {
  const bp = starter('albatross');
  const panel = bp.parts.find(p => p.at[0] === -2);
  const f = createFlight(edit(bp, {op:'stage', id:panel.id, stage:1, mirror:true}), air);
  const wings = separatedStages(f,stage(f));
  assert.equal(wings.length, 2);
  for (const { blueprint } of wings) assert.equal(centrelineX(blueprint), centrelineX(bp));
});

test('renaming, editing, saving and importing preserve the air trial choice by hardware', () => {
  let text = null;
  const storage = { getItem:() => text, setItem:(_,data) => { text = data; } };
  const library = createLibrary(() => storage), draft = createDraft(library);
  draft.configure({ mode:'engineering' });
  for (const key of Object.keys(designs)) {
    draft.configure({ environment:'orbit' });
    draft.open(starter(key), true);
    assert.equal(draft.options.environment, 'air');
    draft.change({ op:'rename', name:'Test' });
    draft.select(draft.bp.parts.find(part => part.at[0] === 2).id);
    draft.change({ op:'stage', stage:1 }, true);
    draft.save();
    const saved = library.load(draft.bp.id);
    const restored = createDraft(createLibrary(() => storage));
    assert.deepEqual(restored.bp, saved);
    assert.equal(restored.options.environment, 'air');
    draft.configure({ environment:'orbit' });
    draft.open(library.import(exportBlueprint(saved)));
    assert.notEqual(draft.bp.id, saved.id);
    assert.deepEqual(draft.bp.parts, saved.parts);
    assert.ok(isSailplane(draft.bp) && draft.report.canLaunch);
    assert.deepEqual(draft.options, { mode:'engineering', environment:'air' });
    assert.equal(isSailplane(edit(draft.bp,{op:'add',type:'rcs',at:[0,1,0]})), false);
  }
  assert.equal(isSailplane(starter('cirrus')), false);
});
