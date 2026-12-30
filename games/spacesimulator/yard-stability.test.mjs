import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, newBlueprint, starter } from './yard-blueprint.mjs';
import { createDraft } from './yard-draft.mjs';
import { analyze, createFlight, inspectFlight, stepFlight } from './yard-flight.mjs';
import { flightStability, fullThrustStability, loadPercent } from './yard-stability.mjs';

const offset = (type='truss') => edit(starter('tug'),{op:'add',type,at:[0,1,0]});
const display = (f,controls) => flightStability(inspectFlight(f),f.readings,controls);

test('full thrust previews distinguish wheel load, immediate overload and balanced drives', () => {
  const draft = createDraft({ draft:starter('tug'), list:[], saveDraft() {} });
  draft.start('truss');
  const preview = fullThrustStability(draft.preview([0,1,0]).report);
  assert.equal(loadPercent(preview.load),'43%');
  assert.equal(preview.hold,'≈14 s');
  assert.equal(preview.warn,false);
  assert.equal(fullThrustStability(draft.report).hold,'Balanced');
  assert.equal(fullThrustStability(analyze(newBlueprint())).hold,'No main thrust');
  const excessive = fullThrustStability(analyze(offset('hull')));
  assert.ok(excessive.load>1 && excessive.warn);
  assert.equal(excessive.hold,'No hold');
});

test('command wheels count down from current load and still warn with zero torque at saturation', () => {
  const f = createFlight(offset(),{site:'orbit'});
  stepFlight(f,{throttle:1});
  const start = display(f);
  assert.equal(loadPercent(start.load),'43%');
  assert.equal(start.status,'Hold ≈14 s');
  const { wheelCapacityNms, torqueNm } = inspectFlight(f);
  f.wheelMomentumNms[0] = wheelCapacityNms-3*torqueNm[0];
  stepFlight(f,{throttle:1});
  assert.equal(display(f).action,'Lower throttle');
  stepFlight(f,{throttle:.25});
  assert.ok(display(f).load < start.load/3);
  assert.equal(display(f).time,'≈12 s');
  f.wheelMomentumNms[0] = wheelCapacityNms;
  stepFlight(f,{throttle:1});
  const full = display(f);
  assert.equal(full.load,0);
  assert.ok(full.visible && full.demandNm>0);
  assert.equal(full.status,'Saturated');
  assert.equal(full.axis,'X');
  assert.equal(full.action,'Cut thrust');
  assert.equal(full.time,'0 s');
});

test('a full axis at rest is distinct from a blocked request and can still unload', () => {
  const f = createFlight(starter());
  const capacity = inspectFlight(f).wheelCapacityNms;
  f.wheelMomentumNms[0] = capacity;
  stepFlight(f,{torqueNm:[1e-12,0,0]});
  assert.equal(display(f).axis,'X');
  assert.equal(display(f).status,'Full');
  stepFlight(f,{torqueNm:[0,3000,0]});
  assert.equal(display(f).status,'Hold ≈36 s');
  stepFlight(f,{torqueNm:[-6000,0,0]});
  assert.equal(display(f).status,'Hold ≈36 s');
  assert.equal(display(f).tone,'');
});

test('coasting shows active steering torque, including torque on an unblocked axis', () => {
  const f = createFlight(starter('tug'));
  const manual = { assist:false, steering:true };
  stepFlight(f,{assist:false,yaw:1});
  const turn = display(f,manual);
  assert.ok(turn.visible && !f.readings.thrustN);
  assert.equal(turn.action,'Turning');
  assert.equal(loadPercent(turn.load),'85%');
  stepFlight(f,{assist:false});
  assert.equal(display(f,manual).visible,false);

  f.wheelMomentumNms[0] = inspectFlight(f).wheelCapacityNms;
  stepFlight(f,{assist:false,pitch:-1,yaw:1});
  const blocked = display(f,manual);
  assert.equal(blocked.axis,'X');
  assert.equal(blocked.status,'Saturated');
  assert.equal(loadPercent(blocked.load),'85%');
  stepFlight(f,{assist:false,pitch:-1,yaw:1e-15});
  assert.equal(display(f,manual).load,0);
});

test('manual input and unassisted burns do not promise a hold or signal a false overload', () => {
  const f = createFlight(offset('hull'));
  stepFlight(f,{throttle:1});
  assert.equal(display(f).status,'Overload');
  assert.equal(display(f).load,1);
  assert.equal(display(f,{steering:true}).status,'Max torque');
  assert.equal(display(f,{steering:true}).tone,'');
  stepFlight(f,{throttle:1,assist:false});
  assert.equal(display(f,{assist:false}).status,'Assist off');
  assert.equal(display(f,{assist:false}).action,'No hold');
});

test('power and damage reduce available torque, including loss of command', () => {
  const bp = edit(newBlueprint(),{op:'add',type:'cmg',at:[1,0,0]});
  const f = createFlight(bp);
  f.health[bp.parts[1].id] = .5;
  stepFlight(f);
  assert.equal(display(f).limitNm,90000);
  assert.equal(display(f).visible,false);
  f.batteryKWh = 0;
  stepFlight(f);
  assert.equal(display(f).status,'No power');
  assert.equal(display(f).load,0);
  f.health[bp.root] = 0;
  stepFlight(f);
  assert.equal(display(f).status,'No command');
});
