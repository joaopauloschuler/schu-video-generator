import test from 'node:test';
import assert from 'node:assert/strict';
import { Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { edit, newBlueprint, starter, stats } from './yard-blueprint.mjs';
import { STEP, createFlight, impact, inspectFlight, repair, restoreFlight, stage, startEVA, stepFlight } from './yard-flight.mjs';
import { G, vehicle } from './yard-engineering.mjs';
import { refit, replenish, weld } from './yard-assembly.mjs';
import { runSystems } from './yard-systems.mjs';
import { EARTH_DIRECTION } from './yard-solar.mjs';
import { course, createVoyage, performVoyage } from './universe-voyage.mjs';

const near = (a,b) => assert.ok(Math.abs(a-b)<1e-9,a+' != '+b);
const add = (bp,type,at,options) => edit(bp,{op:'add',type,at,...options});
const battery = (bp,options) => add(bp,'thermalBattery',[1,0,0],options);
const core = add(newBlueprint(),'contra',[-1,0,0]);
const craft = battery(add(core,'solarThermal',[0,1,0]));
const charge = f => inspectFlight(f).thermalBattery.storedKWh;

function run(f,dt) {
  const ship = vehicle(f.blueprint,f);
  const systems = runSystems(f,ship,{},new Vector3(),new Vector3(),dt);
  return { ...ship.report, ...systems };
}

test('surplus solar and equipment heat charge, hold reserves it, and the device takes just the deficit', () => {
  const f = createFlight(craft,{ field:0,holdHeat:true });
  const snapshot = JSON.stringify(f);
  const r = inspectFlight(f);
  near(r.thermalBattery.chargeKW,r.solar.heatKW+.8);
  near(charge(f),0);
  assert.equal(JSON.stringify(f),snapshot);
  stepFlight(f);
  near(charge(f),r.thermalBattery.chargeKW*.9*STEP/3600);
  run(f,10);
  const stored = charge(f);
  stepFlight(f,{field:1,sun:{eclipse:true}});
  near(f.readings.contra.heatDrawKW,.8+f.readings.recovery.hullDrawKW);
  near(charge(f),stored);
  stepFlight(f,{holdHeat:false,field:.4,sun:{eclipse:false}});
  const { contra,thermalBattery:b,solar,recovery } = f.readings;
  near(contra.heatDrawKW,.4*contra.intakeKW);
  near(solar.drawKW,solar.heatKW);
  near(b.dischargeKW,contra.heatDrawKW-solar.drawKW-recovery.hullDrawKW-recovery.drawKW);
  near(b.chargeKW,0);
  near(charge(f),stored-b.dischargeKW*STEP/3600);
  near(b.enduranceS,charge(f)*3600/b.dischargeKW);
  stepFlight(f,{field:0});
  assert.ok(charge(f)>b.storedKWh);
});

test('solar storage losses reach the hull once while rejected sunlight stays outside', () => {
  const f = createFlight(craft,{field:0});
  f.health[craft.parts.at(-1).id] = .05;
  const preview = inspectFlight(f);
  stepFlight(f);
  const {solar,thermalBattery:b,recovery:r,heatKW} = f.readings;
  near(b.chargeKW,7.5);
  near(solar.chargeLossKW,(7.5-.8)*.1);
  near(solar.heatKW,solar.storedKW+solar.chargeLossKW+solar.unusedKW);
  assert.ok(solar.unusedKW>0);
  near(heatKW,1-r.equipmentStoredKW+solar.chargeLossKW);
  near(heatKW,preview.heatKW);
  near(f.heat,heatKW*STEP/(.5*preview.dryMassKg));
  stepFlight(f,{field:1,sun:{eclipse:true}});
  near(f.readings.recovery.hullDrawKW,150*heatKW*STEP/(.5*preview.dryMassKg));
});

test('automatic hover uses the reserve only for lift missing from air, sunlight and equipment', () => {
  const f = createFlight(craft,{environment:'air',field:0,position:[0,30000,0],sun:{distanceAU:2}});
  run(f,5);
  const stored = charge(f);
  stepFlight(f,{field:'hover'});
  const { contra,thermalBattery,solar } = f.readings;
  near(contra.relief,1);
  assert.ok(contra.ambientKW>0 && solar.drawKW>0 && thermalBattery.dischargeKW>0);
  near(contra.heatDrawKW,contra.ambientKW+solar.drawKW+.8+thermalBattery.dischargeKW);
  near(charge(f),stored-thermalBattery.dischargeKW*STEP/3600);
  f.position[1]=1;
  stepFlight(f);
  near(f.readings.thermalBattery.dischargeKW,0);
  near(f.readings.thermalBattery.chargeKW,solar.heatKW);
});

test('input limits apply per cell, charging losses warm the reactor and a full bank stops taking heat', () => {
  const bp = battery(add(newBlueprint(),'thermalReactor',[0,0,1]),{scale:.5});
  const f = createFlight(bp);
  f.batteryKWh = 0;
  const r = inspectFlight(f);
  const b = r.thermalBattery;
  near(b.capacityKWh,12/8);
  near(b.chargeKW,150/4);
  near(r.thermalReactor.unusedKW,150-b.chargeKW*.9);
  stepFlight(f);
  near(f.readings.heatKW,r.thermalReactor.unusedKW);
  near(f.batteryKWh+f.readings.liftN+f.readings.thrustN,0);
  const before = charge(f);
  const full = run(f,600);
  near(charge(f),b.capacityKWh);
  near(full.heatKW,150-(b.capacityKWh-before)*3600/600);
  near(inspectFlight(f).thermalReactor.unusedKW,150);
  near(run(f,1).thermalBattery.chargeKW,0);
});

test('a long step spends the last joule once and neither air nor hull heat charges the bank', () => {
  const f = createFlight(craft,{field:0,bypassRecovery:true});
  stepFlight(f);
  const available = charge(f);
  f.sun.eclipse = true;
  f.field = 1;
  const r = run(f,2);
  near(r.thermalBattery.dischargeKW,available*3600/2);
  near(r.outputKW,.4*r.thermalBattery.dischargeKW);
  assert.equal(charge(f),0);
  assert.equal(run(f,2).outputKW,0);
  assert.throws(()=>run(f,-1),/duration/);
  const hot = createFlight(battery(add(core,'solar',[0,0,1])),
    {environment:'air',position:[0,1,0],field:.5});
  hot.heat=.75;
  stepFlight(hot);
  assert.equal(hot.readings.contra.wasteKW,0);
  near(hot.readings.recovery.hullDrawKW,75-.8);
  near(hot.readings.heatKW,.2);
  near(charge(hot),0);
});

test('a destroyed or empty battery cannot contribute its transfer rating to another cell', () => {
  const bp = add(battery(core,{scale:.5}),'thermalBattery',[0,0,1]);
  const f = createFlight(bp);
  const id = bp.parts.at(-2).id;
  f.thermalKWh[id]=1;
  impact(f,id,3);
  near(inspectFlight(f).thermalBattery.dischargeKW,150*.25*f.health[id]);
  impact(f,id,20);
  stepFlight(f);
  near(f.readings.thermalBattery.dischargeKW,0);
  near(f.readings.contra.heatDrawKW,.8);
  near(charge(f),0);
});

test('solar and reactor heat supply the device first, then charge the battery without double counting', () => {
  const f = createFlight(add(craft,'thermalReactor',[0,0,1]));
  stepFlight(f);
  const {thermalBattery:b,solar,thermalReactor:t,contra,heatKW} = f.readings;
  near(contra.heatDrawKW,.8+solar.drawKW+t.drawKW);
  near(t.storedKW,.9*(t.heatKW-t.drawKW));
  near(heatKW,stats(f.blueprint.parts[0]).heatKW-.8+t.unusedKW);
  near(b.storedKWh,t.storedKW*STEP/3600);
  near(b.dischargeKW,0);
  stepFlight(f,{field:0,thermalReactor:{level:.4}});
  near(f.readings.thermalBattery.chargeKW,60+solar.heatKW+.8);
  near(f.readings.solar.storedKW,.9*solar.heatKW);
  near(f.readings.thermalReactor.unusedKW,6);
});

test('stored heat lifts through the centre of mass in eclipse, follows local gravity and gives no free thrust', () => {
  const bp = battery(core,{scale:.5});
  for (const environment of ['air','orbit']) {
    const f = createFlight(bp,{environment,position:[0,6371000,0],quaternion:[1,0,0,0]});
    f.thermalKWh[bp.parts.at(-1).id] = 1;
    const r = inspectFlight(f);
    near(r.thermalBattery.dischargeKW,150/4);
    stepFlight(f,{assist:false});
    assert.deepEqual(f.omega,[0,0,0]);
    if (environment==='air') {
      near(r.gravity,G/4);
      near(f.readings.liftN,1000*(150/4+.8)/4);
      near(f.velocity[1],STEP*(f.readings.liftN/r.massKg-G/4));
    } else {
      const dv = STEP*f.readings.liftN/r.massKg;
      EARTH_DIRECTION.toArray().forEach((g,i) => near(f.velocity[i],-g*dv));
    }
    f.gravity=0;
    stepFlight(f);
    near(f.readings.liftN+f.readings.thrustN,0);
    assert.ok(f.readings.contra.outputKW>0);
  }
});

test('inventory and hold survive save, validate against damaged capacity and respect refits and EVA repair', () => {
  const bp = battery(core);
  const id = bp.parts.at(-1).id;
  const f = createFlight(bp,{holdHeat:true});
  f.thermalKWh[id]=12;
  impact(f,id,6);
  const copy = restoreFlight(JSON.parse(JSON.stringify(f)));
  assert.equal(copy.holdHeat,true);
  near(charge(copy),12*f.health[id]);
  near(inspectFlight(copy).thermalBattery.inputLimitKW,0);
  for (const thermalKWh of [undefined,null,{},[],{wrong:1},{[id]:12},{[id]:-1},{[id]:NaN},{[id]:'0'}]) {
    assert.throws(()=>restoreFlight({...f,thermalKWh}));
  }
  assert.throws(()=>restoreFlight({...f,holdHeat:1}));
  startEVA(copy);
  copy.eva.position=[2,0,0];
  repair(copy,id);
  near(charge(copy),charge(f));
  impact(copy,id,20);
  repair(copy,id);
  near(charge(copy),0);
  refit(f,edit(bp,{op:'resize',id,scale:.5}));
  near(charge(f),1.5*f.health[id]);
  const left = charge(f);
  replenish(f);
  refit(f,bp);
  near(charge(f),left);
  refit(f,core);
  assert.ok(!('thermalKWh' in restoreFlight(f)));
  refit(f,bp);
  near(charge(f),0);
});

test('welding remaps each battery and staging removes only its own heat', () => {
  const docked = stage => add(battery(newBlueprint(),{stage}),'dock',[0,0,-1]);
  const host = createFlight(docked(0)), guest = createFlight(docked(1),{holdHeat:true});
  const id = host.blueprint.parts[1].id;
  host.thermalKWh[id]=1;
  guest.thermalKWh[id]=4;
  const ids = weld(host,{flight:guest,mount:{partId:host.blueprint.parts.at(-1).id,portId:guest.blueprint.parts.at(-1).id}});
  near(host.thermalKWh[ids.get(id)],4);
  near(charge(restoreFlight(host)),5);
  assert.equal(host.holdHeat,true);
  stage(host);
  near(charge(restoreFlight(host)),1);
  const single = createFlight(battery(core,{stage:1}));
  stage(single);
  assert.ok(!('holdHeat' in restoreFlight(single)));
});

test('the transit quote leaves the battery intact and departure meters exactly one second', () => {
  const bp = add(add(starter('tug'),'thermalBattery',[0,1,0]),'contra',[0,-1,0]);
  for (const bypass of [false,true]) {
    const v = createVoyage(bp), f = v.flight;
    f.bypassRecovery = bypass;
    f.thermalKWh[Object.keys(f.thermalKWh)[0]] = .01;
    assert.equal(course(v,'mars').drive,'main');
    near(charge(f),.01);
    performVoyage(v,{op:'depart',to:'mars'});
    near(charge(f),bypass ? 0 : .01+150*.9/3600);
  }
});
