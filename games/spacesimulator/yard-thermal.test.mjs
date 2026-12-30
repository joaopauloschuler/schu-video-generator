import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, newBlueprint, stats } from './yard-blueprint.mjs';
import { analyze, STEP, createFlight, impact, inspectFlight, restoreFlight, stage, stepFlight } from './yard-flight.mjs';
import { refit, weld } from './yard-assembly.mjs';
import { G } from './yard-contra.mjs';
import { EARTH_DIRECTION } from './yard-solar.mjs';
import { RESTART_HEAT, TRIP_HEAT } from './yard-thermal.mjs';

const near = (a,b) => assert.ok(Math.abs(a-b)<1e-8,a+' != '+b);
const add = (bp,type,at,options) => edit(bp,{op:'add',type,at,...options});
const core = add(newBlueprint(),'contra',[1,0,0]);
const reactor = (bp,options) => add(bp,'thermalReactor',[0,0,1],options);
const ship = add(reactor(core),'radiator',[-1,0,0]);
const hybrid = add(ship,'solarThermal',[0,1,0]);
const rating = stats({type:'thermalReactor'}).thermalKW;
const command = (f,action) => stepFlight(f,{thermalReactor:{action}});

test('thermal reactors alone feed only hull heat, never engines or the electric bus', () => {
  const f = createFlight(reactor(newBlueprint()));
  f.batteryKWh=0;
  const r = inspectFlight(f);
  assert.equal(r.outputKW+r.thrustN,0);
  near(r.thermalReactor.unusedKW,rating);
  stepFlight(f,{throttle:1});
  assert.equal(f.readings.liftN+f.readings.thrustN+f.batteryKWh,0);
  near(f.readings.heatKW,rating);
  near(f.heat,rating*STEP/(r.dryMassKg*.5));
  command(f,'stop');
  assert.equal(f.readings.heatKW,0);
  command(f,'restart');
  near(f.readings.heatKW,rating);
});

test('off-centre device in eclipse lifts an asymmetric payload through the mass centre with Assist off', () => {
  const f = createFlight(hybrid,{mode:'engineering',sun:{eclipse:true},quaternion:[1,0,0,0],
    loads:[{id:hybrid.root,massKg:830,at:[11,3,-6]}]});
  const r = inspectFlight(f);
  assert.ok(r.heatKW<r.coolingKW && r.contra.liftN>0 && r.com[0]>2);
  near(r.solar.heatKW,0);
  near(r.thermalReactor.drawKW,rating-.8);
  near(r.outputKW,.4*rating);
  f.batteryKWh=0;
  stepFlight(f,{assist:false});
  near(f.batteryKWh,(r.outputKW-r.powerKW)*STEP/3600);
  const dv = STEP*r.contra.liftN/r.massKg;
  EARTH_DIRECTION.toArray().forEach((g,i) => near(f.velocity[i],-g*dv));
  assert.deepEqual(f.omega,[0,0,0]);
  assert.deepEqual(f.quaternion,[1,0,0,0]);
  const deep = createFlight(add(ship,'dock',[0,0,-1]),{mode:'engineering',gravity:0});
  stepFlight(deep,{thermalReactor:{level:.25}});
  near(deep.readings.contra.outputKW,.4*(.25*rating+.8));
  near(deep.readings.liftN,0);
});

test('at high altitude reactor heat stays constant while lift follows local gravity', () => {
  const bp = reactor(core,{stage:1});
  const options = {environment:'air',position:[0,6371000,0]};
  const report = analyze(bp,options);
  near(report.gravity,G/4);
  near(report.thermalReactor.drawKW,rating-.8);
  const f = createFlight(bp,options);
  stepFlight(f);
  near(f.readings.liftN,rating*1000/4);
  near(f.velocity[1],STEP*(f.readings.liftN/report.massKg-G/4));
  const gravity = inspectFlight(f).gravity;
  stage(f);
  near(inspectFlight(restoreFlight(f)).gravity,gravity);
});

test('air, solar and reactor heat share healthy intake in order, without recycling waste', () => {
  const f = createFlight(hybrid,{environment:'air',position:[0,5000,0]});
  impact(f,core.parts[1].id,3);
  const { solar,contra:c,thermalReactor:t,heatKW } = inspectFlight(f);
  assert.ok(c.ambientKW>0 && solar.drawKW>0 && t.drawKW>0 && t.unusedKW>0);
  near(c.heatDrawKW,c.intakeKW);
  near(c.heatDrawKW,.8+c.ambientKW+solar.drawKW+t.drawKW);
  near(solar.drawKW,solar.heatKW);
  near(t.drawKW+t.unusedKW,rating);
  stepFlight(f);
  near(f.readings.heatKW,heatKW);
  near(heatKW,stats(core.parts[0]).heatKW-.8+t.unusedKW);
  stepFlight(f,{field:.1});
  near(f.readings.thermalReactor.unusedKW,rating);
  near(f.readings.solar.unusedKW,solar.heatKW);
  const { recovery } = f.readings;
  near(f.readings.contra.externalDrawKW,recovery.hullDrawKW+.8+recovery.reentryRecoveredKW);
  impact(f,core.parts[1].id,20);
  stepFlight(f,{field:1});
  near(f.readings.contra.outputKW,0);
  near(f.readings.thermalReactor.unusedKW,rating);
});

test('emergency shutdown immediately cuts heat, leaves solar available and blocks a hot restart', () => {
  const f = createFlight(hybrid);
  f.heat=.7;
  command(f,'scram');
  assert.equal(f.thermalReactor.status,'scram');
  near(f.readings.thermalReactor.heatKW,0);
  near(f.readings.contra.heatDrawKW,f.readings.solar.heatKW+f.readings.recovery.hullDrawKW+.8);
  stepFlight(f,{thermalReactor:{level:.3},sun:{eclipse:true}});
  command(f,'restart');
  near(f.readings.contra.heatDrawKW,f.readings.recovery.hullDrawKW+.8);
  near(f.readings.thermalReactor.heatKW,0);
  f.heat=RESTART_HEAT;
  command(f,'restart');
  near(f.readings.contra.heatDrawKW,.3*rating+f.readings.recovery.hullDrawKW+.8);
});

test('surplus trips the reactor, survives save and cools on a radiator before manual restart', () => {
  const f = createFlight(ship);
  f.heat=TRIP_HEAT-1e-6;
  stepFlight(f,{field:0});
  assert.equal(f.thermalReactor.status,'tripped');
  const copy = restoreFlight(JSON.parse(JSON.stringify(f)));
  command(copy,'restart');
  assert.equal(copy.readings.thermalReactor.heatKW,0);
  assert.ok(copy.heat<f.heat);
  copy.heat=RESTART_HEAT+1e-6;
  stepFlight(copy,{field:1});
  assert.ok(copy.heat<RESTART_HEAT);
  near(copy.readings.thermalReactor.heatKW,0);
  near(copy.readings.contra.outputKW,.4*(copy.readings.recovery.hullDrawKW+.8));
  command(copy,'restart');
  near(copy.readings.contra.outputKW,.4*rating);
  for (const thermalReactor of [null,{},undefined,{level:2,status:'running'},{level:1,status:'hot'}]) {
    assert.throws(()=>restoreFlight({...f,thermalReactor}),/reactor/);
  }
  assert.throws(()=>stepFlight(copy,{thermalReactor:{level:NaN}}),/Invalid/);
});

test('area, health, staging and refits control available reactor capacity without changing older ships', () => {
  const f = createFlight(core);
  assert.ok(!('thermalReactor' in restoreFlight(f)));
  const bp = reactor(core,{scale:.5,stage:1});
  const id = bp.parts.at(-1).id;
  refit(f,bp);
  impact(f,id,2);
  near(inspectFlight(f).thermalReactor.heatKW,.25*rating*f.health[id]);
  command(f,'scram');
  refit(f,edit(bp,{op:'resize',id,scale:1.25}));
  assert.equal(f.thermalReactor.status,'scram');
  near(inspectFlight(f).thermalReactor.capacityKW,1.25**2*rating*f.health[id]);
  impact(f,id,20);
  command(f,'restart');
  near(f.readings.thermalReactor.heatKW,0);
  stage(f);
  stepFlight(f);
  assert.equal(f.thermalReactor,undefined);
  assert.equal(f.readings.thermalReactor,undefined);
  near(f.readings.contra.outputKW,.4*(f.readings.recovery.hullDrawKW+.8));
});

test('a welded reactor bank retains shutdown and shares the remaining intake after a restart', () => {
  const bp = add(ship,'dock',[0,0,-1]);
  const host = createFlight(bp);
  const guest = createFlight(add(reactor(newBlueprint()),'dock',[0,0,-1]));
  stepFlight(host,{thermalReactor:{level:.75}});
  command(guest,'scram');
  weld(host,{flight:guest,mount:{partId:bp.parts.at(-1).id,portId:guest.blueprint.parts.at(-1).id}});
  const copy = restoreFlight(host);
  assert.equal(copy.thermalReactor.status,'scram');
  near(inspectFlight(copy).thermalReactor.heatKW,0);
  command(copy,'restart');
  const { thermalReactor,contra } = copy.readings;
  near(thermalReactor.capacityKW,2*rating);
  near(thermalReactor.heatKW,1.5*rating);
  near(copy.readings.recovery.equipmentDrawKW,2*.8);
  near(thermalReactor.drawKW+copy.readings.recovery.hullDrawKW+2*.8,contra.intakeKW);
  near(thermalReactor.unusedKW,thermalReactor.heatKW-thermalReactor.drawKW);
});
