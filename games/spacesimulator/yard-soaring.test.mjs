import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, starter } from './yard-blueprint.mjs';
import { RUNWAY_Z } from './yard-glide.mjs';
import { RINGS, ZONE, startSoaring } from './yard-soaring.mjs';

function flyUntil(run,until,input={},auto=false) {
  const {flight} = run;
  while (!until(run) && !flight.result && flight.elapsed<100) run.step(input,auto);
  assert.ok(until(run),flight.result || 'Timed out');
}

for (const key of ['albatross','dragonfly','condor']) {
  test(key+' completes Silent Flight on preset commands alone',() => {
    const bp = starter(key);
    const run = startSoaring(bp,{mode:'engineering',environment:'orbit'});
    const f = run.flight;
    assert.equal(f.blueprint,bp);
    assert.equal(f.environment,'air');
    run.step();
    assert.deepEqual(f.position,[0,.65,RUNWAY_Z]);
    assert.deepEqual(f.velocity,[0,0,0]);
    const commands = [];
    while (!f.result && f.elapsed<80) {
      const controls = run.step({},true);
      if (commands.at(-1)?.field!==controls.field) commands.push(controls);
      if (run.released!==null) {
        const {contra,thrustN,rcsN} = f.readings;
        assert.equal(contra.liftN+contra.outputKW+thrustN+rcsN,0);
      }
    }
    assert.deepEqual(commands,[{field:run.rise},{field:'hover'},{field:0}]);
    assert.equal(f.result,'Landed');
    assert.equal(run.gateIndex,RINGS.length);
    assert.ok(f.elapsed-run.released>30);
    assert.ok(run.distance>ZONE.start && run.distance<ZONE.end);
    assert.ok(Math.abs(f.position[0])<ZONE.halfWidth);
  });
}

test('a manual pilot has time to react, settle and glide',() => {
  for (const height of [59,80]) {
    const run = startSoaring(starter('dragonfly'));
    flyUntil(run,r=>r.flight.position[1]>=height,{field:run.rise});
    flyUntil(run,r=>r.ready,{field:'hover'});
    run.step({field:0});
    flyUntil(run,r=>r.flight.result);
    assert.equal(run.flight.result,'Landed');
  }
});

test('a low hover earns no gates and Auto-fly can recover above the initial cue',() => {
  for (const [key,height] of [['albatross',46],['albatross',51.5],['condor',55]]) {
    const run = startSoaring(starter(key));
    flyUntil(run,r=>r.flight.position[1]>=height,{field:run.rise});
    flyUntil(run,r=>r.lowHover || r.ready,{field:'hover'});
    assert.ok(run.flight.position[1]>65 && !run.ready);
    assert.equal(run.gateIndex,0);
    flyUntil(run,r=>r.flight.result,{},true);
    assert.equal(run.flight.result,'Landed');
  }
});

test('skipping Hover and even one powered tick after a gate end the attempt',() => {
  const bp = starter('condor');
  const early = startSoaring(bp);
  flyUntil(early,r=>r.flight.position[1]>=65,{field:early.rise});
  early.step({field:0});
  assert.equal(early.flight.result,'Hover missed');
  const run = startSoaring(bp);
  flyUntil(run,r=>r.gateIndex===1,{},true);
  run.step({field:'hover'});
  assert.equal(run.flight.result,'Power restored');
  run.step({field:0});
  assert.equal(run.gateIndex,1);
});

test('leaving the centre line misses a gate or the touchdown zone',() => {
  const bp = starter('albatross');
  for (const [gates,offset,result] of [[0,35,'Missed gate 1'],[2,21,'Off the runway']]) {
    const run = startSoaring(bp);
    flyUntil(run,r=>r.released!==null && r.gateIndex===gates,{},true);
    run.flight.position[0] = offset;
    flyUntil(run,r=>r.flight.result);
    assert.equal(run.flight.result,result);
  }
});

test('the draft requires sailplane wings and enough lift even in creative mode',() => {
  assert.throws(()=>startSoaring(starter('tug')),/sailplane/);
  const heavy = edit(starter('albatross'),{op:'add',type:'tank',at:[0,1,0]});
  assert.throws(()=>startSoaring(heavy),/field lift/);
});
