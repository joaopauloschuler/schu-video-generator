import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, exportBlueprint, importBlueprint, starter, stats } from './yard-blueprint.mjs';
import { pilotControls } from './yard-controls.mjs';
import { G } from './yard-engineering.mjs';
import { createFlight, inspectFlight, STEP } from './yard-flight.mjs';
import {
  createIonFlight, stepIonFlight, planIonInsertion, startIonInsertion, cancelIonInsertion,
  ION_MU, ION_RADIUS, ION_SPEED, ION_PERIOD, ION_CIRCUMFERENCE,
} from './yard-ion.mjs';

const bp = starter('ionSwan');
const day = 86400;
const close = (a,b,tolerance=1e-8) => assert.ok(Math.abs(a-b)<tolerance,a+' != '+b);
const ion = bp.parts.find(p => p.type==='ion');
const tank = bp.parts.find(p => p.type==='xenon');
const ve = stats(ion).ispS*G, flow = stats(ion).thrustN/ve;

test('editable Ion Swan and imported copies start in sunlit hover without changing Test flight', () => {
  const copy = importBlueprint(exportBlueprint(bp));
  assert.equal(copy.parts.length,30);
  assert.equal(starter('blackSwan').parts.length,18);
  const f = createIonFlight({...copy,name:'A refit'},{mode:'engineering'});
  const r = inspectFlight(f);
  assert.deepEqual(f.position,[0,200000,0]);
  assert.equal(r.contra.ambientKW,0);
  assert.ok(r.solar.heatKW>0 && r.thermalReactor.storedKW>0);
  close(r.solar.drawKW,0);
  close(r.recovery.equipmentDrawKW,r.massKg*G/1000);
  close(r.contra.heatDrawKW,r.recovery.equipmentDrawKW);
  close(r.thermalReactor.drawKW,0);
  close(r.contra.liftN,r.massKg*ION_MU/ION_RADIUS**2);
  close(r.massKg,2537.796875);
  stepIonFlight(f,0,day);
  close(f.ion.arc+f.ion.speed,0);
  close(f.fuelKg[tank.id],stats(tank).fuelKg);
  close(inspectFlight(f).thermalBattery.storedKWh,2);
  assert.equal(createFlight(copy).ion,undefined);
});

test('half throttle, cut and restart spend only the commanded mass and integrate the arc', () => {
  const f = createIonFlight(bp), initial = inspectFlight(f);
  stepIonFlight(f,.5,day);
  const r = inspectFlight(f);
  const fraction = flow*day*.5/initial.massKg;
  close(f.ion.speed,ve*Math.log(initial.massKg/r.massKg));
  close(f.ion.arc,day*(ve-(1-fraction)*f.ion.speed/fraction),.01);
  close(f.readings.thrustN,1.5);
  close(r.contra.liftN/r.massKg+f.ion.speed**2/ION_RADIUS,r.gravity);
  const { speed, arc } = f.ion;
  stepIonFlight(f,0,day);
  close(f.ion.arc,arc+speed*day,.001);
  close(f.ion.speed,speed);
  close(inspectFlight(f).massKg,r.massKg);
  stepIonFlight(f,1,day/2);
  const full = stepIonFlight(createIonFlight(bp),1,day);
  close(full.ion.speed,f.ion.speed);
  close(full.fuelKg[tank.id],f.fuelKg[tank.id]);
  close(f.elapsed,2.5*day);
  assert.equal(f.position[1],200000);
});

test('the full burn ends at circular speed with stable field-off, engine-off coast', () => {
  const f = createIonFlight(bp), initial = inspectFlight(f);
  stepIonFlight(f,1,70*day);
  assert.equal(f.result,null);
  assert.ok(f.ion.coast);
  const burned = initial.massKg*(1-Math.exp(-ION_SPEED/ve));
  close(f.ion.cutoff,burned/flow,.0001);
  close(f.ion.speed**2/ION_RADIUS,initial.gravity);
  close(f.fuelKg[tank.id],initial.fuelKg-burned);
  const { arc } = f.ion;
  const period = 2*Math.PI*ION_RADIUS/ION_SPEED;
  stepIonFlight(f,1,period);
  close(f.ion.arc-arc,2*Math.PI*ION_RADIUS,.0001);
  close(f.field+f.readings.thrustN+f.readings.liftN+inspectFlight(f).contra.outputKW,0);
  close(f.fuelKg[tank.id],initial.fuelKg-burned);
  assert.ok(!f.ion.auto && !f.ion.verified);
});

test('auto insertion replans from a manual burn and measures only the unpowered lap', () => {
  const f = createIonFlight(bp);
  const plan = planIonInsertion(f);
  close(plan.xenonKg,inspectFlight(f).massKg*(1-Math.exp(-ION_SPEED/ve)));
  close(plan.burnS,plan.xenonKg/flow);
  stepIonFlight(f,.5,day);
  const partial = planIonInsertion(f);
  close(partial.burnS,plan.burnS-day/2,.0001);
  close(partial.availableKg,plan.availableKg-day*flow/2);
  const before = structuredClone(f);
  startIonInsertion(f);
  assert.equal(f.ion.warp,day);
  assert.ok(f.ion.auto);
  assert.deepEqual({...f,ion:before.ion},before);
  stepIonFlight(f,0,partial.burnS-1);
  assert.ok(!f.ion.coast && !f.ion.verified);
  assert.equal(f.ion.coastArc,0);
  assert.equal(f.readings.thrustN,3);
  stepIonFlight(f,0,11);
  assert.ok(f.ion.auto && f.ion.coast);
  assert.equal(f.ion.warp,1000);
  close(f.ion.coastArc,10*ION_SPEED,.01);
  close(f.ion.cutoff,plan.burnS+day/2,.0001);
  close(f.fuelKg[tank.id],plan.availableKg-plan.xenonKg);
  const { arc } = f.ion;
  stepIonFlight(f,1,ION_PERIOD-11);
  assert.ok(!f.ion.verified);
  stepIonFlight(f,1,1.01);
  assert.ok(f.ion.verified && !f.ion.auto && !f.result);
  assert.equal(f.ion.warp,1);
  close(f.ion.arc-arc,(ION_PERIOD-9.99)*ION_SPEED,.0001);
  close(f.field+f.readings.thrustN+f.readings.liftN,0);
  close(f.fuelKg[tank.id],plan.availableKg-plan.xenonKg);
});

test('a planned step ending exactly at circular speed cannot trigger a zero-duration burn', () => {
  const f = createIonFlight(bp);
  f.ion.speed = ION_SPEED-1;
  startIonInsertion(f);
  stepIonFlight(f,0,planIonInsertion(f).burnS);
  stepIonFlight(f,0,1);
  assert.ok(f.ion.coast && !f.result);
  close(f.ion.coastArc,ION_SPEED,.001);
});

test('an exactly sufficient xenon load makes cutoff and a split lap verifies on its final step', () => {
  for (const deltaV of [10,50]) {
    const f = createIonFlight(bp);
    f.ion.speed = ION_SPEED-deltaV;
    f.fuelKg[tank.id] = inspectFlight(f).dryMassKg*Math.expm1(deltaV/ve);
    startIonInsertion(f);
    stepIonFlight(f,0,planIonInsertion(f).burnS+1);
    assert.equal(f.result,null);
    assert.ok(f.ion.coast);
    close(f.fuelKg[tank.id],0);
    cancelIonInsertion(f);
    startIonInsertion(f);
    for (let i=0;i<11;i++) stepIonFlight(f,1,ION_PERIOD/12);
    assert.ok(f.ion.auto && !f.ion.verified);
    stepIonFlight(f,1,ION_PERIOD/12);
    assert.ok(f.ion.verified && !f.ion.auto);
    assert.equal(f.ion.coastArc,ION_CIRCUMFERENCE);
    assert.equal(f.ion.warp,1);
  }
});

test('cancel restores manual flight without restarting on a later tick or warp change', () => {
  const f = createIonFlight(bp);
  f.ion.warp = 3600;
  startIonInsertion(f);
  assert.equal(f.ion.warp,3600);
  const pilot = pilotControls(f,input => stepIonFlight(f,input.throttle,STEP*f.ion.warp));
  pilot.setThrottle(1);
  pilot.advance(0);
  pilot.press('Minus','Minus');
  pilot.advance(20);
  assert.equal(pilot.throttle,1);
  assert.ok(f.ion.speed>0);
  const { speed } = f.ion;
  cancelIonInsertion(f);
  pilot.cut();
  assert.equal(f.ion.warp,1);
  f.ion.warp = day;
  pilot.advance(100);
  assert.equal(f.ion.speed,speed);
  assert.ok(!f.ion.auto && !f.ion.verified);
  pilot.setThrottle(.5);
  pilot.advance(120);
  assert.equal(f.readings.thrustN,1.5);
});

test('preflight refuses short fuel, fading power and overheating without spending inventory', () => {
  for (const [type,error] of [['xenon',/xenon/],['reactor',/power/],['cooler',/Overheating/]]) {
    const f = createIonFlight(bp);
    if (type==='xenon') f.fuelKg[tank.id] = 3;
    else for (const p of bp.parts) if (p.type===type) f.health[p.id] = type==='reactor' ? .7 : 0;
    const before = structuredClone(f);
    assert.throws(() => startIonInsertion(f),error);
    assert.deepEqual(f,before);
  }
});

test('a failed burn, cancelled coast or loss of coast power cannot verify an orbit', () => {
  const f = createIonFlight(bp);
  startIonInsertion(f);
  f.fuelKg[tank.id] = 20*flow;
  stepIonFlight(f,0,60);
  assert.match(f.result,/Xenon/);
  assert.ok(!f.ion.auto && !f.ion.verified);

  const orbit = createIonFlight(bp);
  orbit.ion.speed = ION_SPEED-.01;
  startIonInsertion(orbit);
  stepIonFlight(orbit,0,60);
  assert.ok(orbit.ion.coast && orbit.ion.auto);
  cancelIonInsertion(orbit);
  stepIonFlight(orbit,0,ION_PERIOD);
  assert.ok(!orbit.ion.verified && !orbit.ion.auto);
  startIonInsertion(orbit);
  assert.equal(orbit.ion.coastArc,0);
  stepIonFlight(orbit,0,ION_PERIOD-100);
  orbit.batteryKWh = 0;
  for (const p of bp.parts) if (p.type==='reactor') orbit.health[p.id] = 0;
  stepIonFlight(orbit,0,120);
  assert.match(orbit.result,/power/);
  assert.ok(!orbit.ion.verified && !orbit.ion.auto);
});

test('long steps use the actual thermal budget and stop at resource boundaries', () => {
  const f = createIonFlight(bp);
  stepIonFlight(f,0,720);
  close(f.readings.recovery.equipmentStoredKW,2*3600/720);
  close(f.readings.thermalReactor.storedKW,0);
  f.sun.eclipse = true;
  f.holdHeat = true;
  f.thermalReactor.status = 'stopped';
  stepIonFlight(f,1,720);
  assert.equal(f.result,null);
  close(f.readings.recovery.engineDrawKW,24*.8);
  close(f.readings.thermalReactor.heatKW,0);
  const fuel = f.fuelKg[tank.id];
  f.bypassRecovery = true;
  stepIonFlight(f,1,720);
  assert.match(f.result,/lift/);
  close(f.fuelKg[tank.id],fuel);

  const low = createIonFlight(bp);
  low.fuelKg[tank.id] = 17*flow;
  stepIonFlight(low,1,720);
  assert.match(low.result,/Xenon/);
  close(low.elapsed,17);
  close(low.fuelKg[tank.id],0);
  assert.ok(!low.ion.coast);

  const dry = createIonFlight(bp);
  dry.fuelKg[tank.id] = 0;
  stepIonFlight(dry,1,720);
  assert.match(dry.result,/xenon/);
  close(dry.elapsed,0);

  for (const type of ['reactor','cooler']) {
    const broken = createIonFlight(bp);
    for (const p of bp.parts) if (p.type===type) broken.health[p.id]=0;
    stepIonFlight(broken,1,720);
    assert.match(broken.result,type==='reactor' ? /power/ : /Overheating/);
    assert.ok(broken.elapsed<10 && !broken.ion.coast);
  }
});

test('fading field power can exhaust the battery or exceed its discharge rate before cutoff', () => {
  const keel = bp.parts.find(p => p.type==='swanKeel');
  const withoutStorage = edit(bp,{op:'replace',id:keel.id,type:'truss'});
  for (const [ship,throttle,charge] of [[bp,.66,.0972],[withoutStorage,.81452,4]]) {
    const f = createIonFlight(ship);
    f.health[ship.parts.find(p => p.type==='reactor').id] = 0;
    f.ion.speed = ION_SPEED-.5;
    f.batteryKWh = charge;
    const slow = structuredClone(f);
    for (let t=0;t<720 && !slow.result;t++) stepIonFlight(slow,throttle,1);
    stepIonFlight(f,throttle,720);
    assert.match(f.result,/power/);
    assert.ok(!f.ion.coast && f.ion.speed<ION_SPEED);
    close(f.elapsed,slow.elapsed,1);
  }
});

test('a battery that only covers the last burn cannot certify an unpowered coast', () => {
  const f = createIonFlight(bp);
  for (const p of bp.parts) if (p.type==='reactor') f.health[p.id]=0;
  const burn = .1, throttle = .01;
  f.ion.speed = ION_SPEED + ve*Math.log1p(-flow*throttle*burn/inspectFlight(f).massKg);
  f.batteryKWh = 10.6*burn/3600;
  stepIonFlight(f,throttle,1);
  close(f.elapsed,burn,1e-6);
  assert.match(f.result,/power/);
  assert.ok(f.readings && !f.ion.coast);
});

test('reject invalid hardware and commands, isolate manual throttle and clear the warp clock', () => {
  assert.throws(() => createIonFlight(starter('blackSwan')),/ion drives/);
  assert.throws(() => createIonFlight(edit(bp,{op:'rotate',id:ion.id,axis:'x',turns:1})),/ion drives/);
  assert.throws(() => createIonFlight(bp,{loads:[{id:bp.root,massKg:10000,at:[0,0,0]}]}),/lift/);
  const f = createIonFlight(bp);
  for (const dt of [NaN,Infinity,-1]) assert.throws(() => stepIonFlight(f,1,dt),/Invalid/);
  stepIonFlight(f,1,0);
  assert.equal(f.elapsed,0);
  const pilot = pilotControls(f,input => stepIonFlight(f,input.throttle,STEP*f.ion.warp));
  f.ion.warp = day;
  pilot.setThrottle(1);
  pilot.press('KeyB','KeyB');
  pilot.advance(0);
  pilot.advance(9);
  assert.equal(f.elapsed,720);
  assert.ok(f.ion.speed>0);
  pilot.clear();
  pilot.advance(100000);
  assert.equal(f.elapsed,720);
});
