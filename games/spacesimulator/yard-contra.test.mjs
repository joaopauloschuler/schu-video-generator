import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, starter, newBlueprint, stats } from './yard-blueprint.mjs';
import { contraPerformance, G } from './yard-contra.mjs';
import { EARTH_DIRECTION } from './yard-solar.mjs';
import {
  STEP, analyze, createFlight, impact, inspectFlight, restoreFlight, stage, stepFlight,
} from './yard-flight.mjs';

const air = { environment:'air', mode:'engineering' };
const device = (bp,at,options) => edit(bp,{ op:'add',type:'contra',at,...options });
const near = (actual,target) => assert.ok(Math.abs(actual-target)<1e-7,actual+' != '+target);

test('one watt drawn from two available gives one newton at standard gravity', () => {
  for (const [gravity,liftN] of [[9.80665,1],[9.80665/4,.25],[0,0]]) {
    const c = contraPerformance({externalKW:.002,field:.5,massKg:1,gravity});
    assert.equal(c.heatDrawKW,.001);
    assert.equal(c.outputKW,.0004);
    assert.equal(c.liftN,liftN);
    assert.equal(c.relief,gravity ? 1/G : 0);
  }
});

test('the same heat supports the same mass from extremely weak fields through twice Earth gravity', () => {
  const massKg = 1000, externalKW = 1e-9;
  for (const gravity of [1e-30,1e-6,.001,1.62,G,2*G]) {
    const c = contraPerformance({externalKW,massKg,gravity});
    assert.equal(c.outputKW,.4*externalKW);
    near(c.liftN/(1000*externalKW*gravity/G),1);
    near(c.relief/(1000*externalKW/(massKg*G)),1);
    const hover = contraPerformance({externalKW:100,massKg,gravity,field:'hover'});
    near(hover.heatDrawKW,massKg*G/1000);
    near(hover.liftN/(massKg*gravity),1);
  }
});

test('a faint solar input lifts through the mass centre against orbital gravity and coasts at zero', () => {
  const bp = edit(device(newBlueprint(),[1,0,0]),{op:'add',type:'solarThermal',at:[0,1,0]});
  const f = createFlight(bp,{gravity:1e-12,sun:{distanceAU:100},quaternion:[1,0,0,0]});
  const {massKg,solar} = inspectFlight(f);
  const dv = STEP*1000*(solar.heatKW+.8)*f.gravity/(G*massKg);
  stepFlight(f,{assist:false});
  EARTH_DIRECTION.toArray().forEach((g,i) => near(f.velocity[i]/dv,-g));
  assert.deepEqual(f.omega,[0,0,0]);
  assert.equal(f.readings.thrustN,0);
  const {velocity} = f;
  f.gravity = 0;
  stepFlight(f);
  assert.deepEqual(f.velocity,velocity);
  near(f.readings.contra.outputKW,.4*(solar.heatKW+.8+f.readings.recovery.hullDrawKW));
  assert.equal(f.readings.contra.relief,0);
  assert.equal(f.readings.liftN,0);
});

test('heat intake falls in cold or thin air and stops in vacuum even at high temperature', () => {
  const ambient = { densityKgM3:1.225, temperatureK:288.15, massKg:3200 };
  const mild = contraPerformance(ambient);
  near(mild.heatDrawKW,stats({type:'contra'}).intakeKW);
  assert.equal(mild.wasteKW,0);
  near(mild.relief,mild.liftN/(ambient.massKg*G));
  for (const change of [{temperatureK:190},{densityKgM3:.07},{field:.4}]) {
    const cold = contraPerformance({...ambient,...change});
    assert.ok(cold.outputKW>0 && cold.outputKW<mild.outputKW);
    assert.ok(cold.liftN<mild.liftN && cold.heatDrawKW<mild.heatDrawKW);
  }
  assert.ok(contraPerformance({...ambient,temperatureK:320}).liftN>mild.liftN);
  for (const change of [{temperatureK:600,densityKgM3:0},{field:0},{intakeKW:0}]) {
    const idle = contraPerformance({...ambient,...change});
    assert.equal(idle.outputKW+idle.liftN+idle.wasteKW+idle.heatDrawKW,0);
  }
});

test('a single collector can lift a stationary inverted capsule and charge a flat battery', () => {
  const bp = device(newBlueprint(),[0,1,0]);
  const f = createFlight(bp,{...air,quaternion:[1,0,0,0]});
  f.heat=.4;
  f.batteryKWh=0;
  const { massKg,contra,outputKW,powerKW,heatKW } = inspectFlight(f);
  stepFlight(f);
  near(f.velocity[1],(contra.liftN / massKg - G)*STEP);
  near(f.batteryKWh,(outputKW-powerKW)*STEP/3600);
  near(f.readings.heatKW,heatKW);
  assert.ok(f.batteryKWh>0 && f.heat<.4 && f.velocity[1]>0);
  assert.equal(f.readings.thrustN,0);
  assert.equal(f.readings.allocation.control,1);
  const coast = createFlight(bp);
  coast.batteryKWh=0;
  coast.heat=.99;
  stepFlight(coast,{ field:1 });
  assert.ok(coast.batteryKWh>0 && coast.heat<.99);
  assert.equal(coast.readings.allocation.control,1);
  assert.ok(coast.readings.liftN>0);
  near(coast.readings.recovery.hullDrawKW+.8,coast.readings.contra.heatDrawKW);
});

test('scaled collectors respond individually to damage and staging', () => {
  const bp = device(device(newBlueprint(),[-1,0,0],{scale:.5,stage:1}),[1,0,0]);
  const f = createFlight(bp,air);
  const rating = stats({type:'contra'}).intakeKW;
  const id = bp.parts.at(-1).id;
  near(inspectFlight(f).contra.intakeKW,1.25*rating);
  impact(f,id,6);
  near(inspectFlight(f).contra.intakeKW,(.25+f.health[id])*rating);
  stage(f);
  near(inspectFlight(f).contra.intakeKW,f.health[id]*rating);
  impact(f,id,20);
  stepFlight(f);
  assert.equal(f.readings.contra.outputKW,0);
  assert.equal(f.readings.liftN,0);
  assert.ok(f.velocity[1]<0);
  const removable = createFlight(device(newBlueprint(),[0,1,0],{stage:1}),air);
  stepFlight(removable);
  stage(removable);
  stepFlight(removable);
  assert.equal(removable.readings.contra,undefined);
  assert.equal(removable.field,undefined);
  assert.equal(removable.readings.liftN,0);
});

test('Cirrus rises, holds altitude, coasts with field off and retains independent vacuum propulsion', () => {
  const bp = starter('cirrus');
  const f = createFlight(bp,air);
  assert.deepEqual(f.velocity,[0,0,0]);
  const report = analyze(bp,air);
  assert.ok(report.canLaunch && report.contra.relief>1 && report.heatKW<=report.coolingKW);
  near(Math.hypot(...report.torqueNm),0);
  near(report.com[0],0);
  stepFlight(f);
  assert.ok(f.velocity[1]>0);
  f.velocity[1]=0;
  stepFlight(f,{field:'hover'});
  near(f.readings.contra.relief,1);
  near(f.velocity[1],0);
  const copy = restoreFlight(JSON.parse(JSON.stringify(f)));
  stepFlight(copy);
  stepFlight(f);
  assert.deepEqual(copy,f);
  stepFlight(f,{field:0,throttle:.1});
  assert.ok(f.velocity[1]<0 && f.velocity[2]<0 && f.readings.thrustN>0);
  assert.equal(f.readings.contra.outputKW,0);
  assert.equal(restoreFlight(f).field,0);
  assert.throws(()=>restoreFlight({...f,field:2}),/Invalid/);
  const high = createFlight(bp,{...air,position:[0,25000,0],field:'hover'});
  stepFlight(high);
  assert.ok(high.velocity[1]<0 && high.readings.contra.level===1);
  const orbit = createFlight(bp,{mode:'engineering'});
  stepFlight(orbit,{throttle:1});
  assert.ok(orbit.readings.thrustN>0);
  near(orbit.readings.contra.heatDrawKW,.8*(stats({type:'chemical'}).heatKW+2+.4));
  stepFlight(orbit,{throttle:1,bypassRecovery:true});
  assert.ok(orbit.readings.thrustN>0);
  assert.equal(orbit.readings.contra.heatDrawKW,0);
});
