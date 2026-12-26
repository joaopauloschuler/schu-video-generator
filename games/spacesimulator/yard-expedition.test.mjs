import assert from 'node:assert/strict';
import test from 'node:test';
import { edit, starter } from './yard-blueprint.mjs';
import { STEP } from './yard-flight.mjs';
import { EXPEDITIONS, startExpedition } from './yard-expedition.mjs';
import { expeditionLabels, expeditionPanel, expeditionPilot } from './yard-expedition-guidance.mjs';
import { subVialDelivered } from './europa-sub.mjs';
import { PROXIMA_LY } from './proxima-motion.mjs';
import { titanDiscovered } from './titan-survey.mjs';

function finish(run) {
  const f = run.flight;
  const stages = new Set();
  for (let i=0; !f.result && i<125/STEP; i++) {
    if (!stages.has(f.stage)) {
      stages.add(f.stage);
      assert.ok(expeditionLabels(f));
      const panel = expeditionPanel(f);
      assert.equal(panel.metrics.length,4);
      assert.ok(panel.message && panel.title);
      assert.doesNotMatch(JSON.stringify(panel),/NaN|undefined/);
    }
    run.step(expeditionPilot(f));
  }
  assert.ok(f.success,JSON.stringify([f.stage,f.elapsed,f.result,f.subX,f.subY,f.subDepth,f.trimX,f.trimY]));
  assert.match(expeditionPanel(f).message,/Mission complete/);
  const frozen = JSON.stringify(f);
  run.step({right:1});
  assert.equal(JSON.stringify(f),frozen);
  return f;
}

for (const {id,starter:key} of EXPEDITIONS) {
  test(id+' guides the unmodified starter through a fresh expedition',() => {
    const bp = starter(key);
    const f = finish(startExpedition(bp,id,{mode:'engineering'}));
    assert.equal(f.blueprint,bp);
    if (id==='titan') assert.ok(titanDiscovered(f,'island'));
    if (id==='europa') {
      assert.equal(f.loads[0].massKg,950);
      assert.ok(subVialDelivered(f) && f.iceLanded);
    }
    if (id==='proxima') assert.ok(f.patched && f.brakeRange && f.lightYears===PROXIMA_LY);
    assert.equal(startExpedition(bp,id).flight.result,null);
    assert.throws(() => startExpedition(starter('tug'),id),/Try/);
  });
}

test('a mounted ice moon sub supplies the dive battery without a second payload',() => {
  const bp = edit(starter('carrier'),{op:'add',type:'submarine',at:[0,1,2]});
  const run = startExpedition(bp,'europa');
  assert.equal(run.flight.loads.length,0);
  assert.match(run.equipment,/100%/);
  assert.ok(subVialDelivered(finish(run)));
});

test('Europa descent needs delivered thrust when the power bus is overloaded',() => {
  const lander = edit(starter('tug'),{op:'add',type:'cargo',at:[0,1,0]});
  const run = startExpedition(edit(lander,{op:'add',type:'laser',at:[0,1,1]}),'europa');
  run.step({right:1});
  assert.ok(run.flight.readings.allocation.drive < 1);
  assert.equal(run.flight.result,'Insufficient thrust');
});

test('manual pilots can lose the beam or crash short of the ice ring',() => {
  const bp = starter('carrier');
  const run = startExpedition(bp,'proxima');
  for (let i=0; i<9/STEP; i++) run.step({brake:true,right:1});
  assert.equal(run.flight.result,'Laser lock lost');
  assert.match(expeditionPanel(run.flight).message,/steer/i);
  const ice = startExpedition(bp,'europa');
  for (let i=0; i<12/STEP; i++) ice.step({forward:-1});
  assert.equal(ice.flight.result,'Fractured ice');
});
