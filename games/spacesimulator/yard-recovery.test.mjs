import test from 'node:test';
import assert from 'node:assert/strict';
import { Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { edit, newBlueprint, starter } from './yard-blueprint.mjs';
import { analyze, createFlight, inspectFlight, restoreFlight, stage, STEP, stepFlight } from './yard-flight.mjs';
import { vehicle } from './yard-engineering.mjs';
import { flightReport } from './yard-hud.mjs';
import { runSystems } from './yard-systems.mjs';

const near = (a,b) => assert.ok(Math.abs(a-b)<1e-8,a+' != '+b);
const add = (bp,type,at,options) => edit(bp,{op:'add',type,at,...options});
const rocket = add(add(newBlueprint(),'tank',[0,0,1]),'chemical',[0,0,2]);
const craft = add(rocket,'contra',[-1,0,0],{stage:1});
const bank = add(craft,'thermalBattery',[1,0,0]);
const id = (bp,type) => bp.parts.find(p=>p.type===type).id;

test('a vacuum burn cools the engine and generates power without subsidizing its own start',()=>{
  const forecast = analyze(craft,{mode:'engineering'});
  assert.ok(forecast.errors.some(e=>e.includes('idle power')));
  near(forecast.outputKW,0);
  near(forecast.burn.outputKW,.4*.8*14);
  near(forecast.heatKW,1+14*.2+14*.8*.04);
  const f = createFlight(craft,{gravity:0});
  f.batteryKWh = 0;
  stepFlight(f,{throttle:1});
  near(f.readings.thrustN+f.readings.contra.outputKW+f.batteryKWh,0);
  f.batteryKWh = 1;
  stepFlight(f,{throttle:1});
  const {heatKW,liftN,outputKW,powerKW,recovery} = f.readings;
  near(heatKW,forecast.heatKW);
  near(f.heat,heatKW*STEP/(.5*forecast.dryMassKg));
  near(recovery.engineRecoveredKW,11.2);
  near(outputKW,forecast.burn.outputKW);
  near(liftN,0);
  near(f.batteryKWh,1+(outputKW-powerKW)*STEP/3600);
  stepFlight(f);
  near(f.readings.contra.outputKW+f.readings.recovery.engineKW,0);
});

test('paused instruments retain measured heat across gravity changes and clear it on rerouting',()=>{
  const f = createFlight(add(bank,'solarThermal',[0,1,0]));
  stepFlight(f,{throttle:1});
  const stored = {...f.thermalKWh};
  f.gravity = 0;
  const paused = flightReport(f);
  near(paused.contra.liftN,0);
  near(paused.contra.outputKW,f.readings.contra.outputKW);
  near(paused.heatReadings.recovery.drawKW,11.2);
  for (const setting of [{bypassRecovery:true},{holdHeat:true},{field:0},{sun:{...f.sun,eclipse:true}}]) {
    assert.equal(flightReport({...f,...setting}).heatReadings,undefined);
  }
  assert.deepEqual(f.thermalKWh,stored);
  stepFlight(f,{throttle:1,bypassRecovery:true});
  near(flightReport(f).heatReadings.heatKW,f.readings.heatKW);
  near(flightReport(f).heatReadings.recovery.drawKW,0);
});

test('recovery follows delivered duty through throttle, damage, power and fuel limits',()=>{
  const f = createFlight(craft);
  f.health[id(craft,'chemical')]=.5;
  stepFlight(f,{throttle:.5});
  near(f.readings.recovery.engineKW,14*.25);
  f.batteryKWh = 2.25*STEP/3600;
  stepFlight(f,{throttle:1});
  near(f.readings.allocation.drive,.25);
  near(f.readings.recovery.engineRecoveredKW,14*.5*.25*.8);
  f.batteryKWh=1;
  f.fuelKg[id(craft,'tank')]=.01;
  stepFlight(f,{throttle:1});
  assert.ok(f.readings.thrustN>0 && f.readings.thrustN<110000);
  near(f.readings.recovery.engineRecoveredKW,14*.8*f.readings.thrustN/220000);
  stepFlight(f,{throttle:1});
  near(f.readings.recovery.engineRecoveredKW,0);
});

test('drag and engine waste share healthy collectors ahead of air, with losses left on the hull',()=>{
  const options = {environment:'air',position:[0,1200,0],velocity:[0,0,-450]};
  const f = createFlight(bank,options);
  const report = inspectFlight(f);
  f.health[id(bank,'contra')]=.25;
  const bypass = restoreFlight(f);
  stepFlight(f,{throttle:1,field:.25});
  stepFlight(bypass,{throttle:1,field:.25,bypassRecovery:true});
  const {recovery:r,contra,thermalBattery:b,heatKW} = f.readings;
  const drag = .5*contra.densityKgM3*450**3*report.dragM2*.000003;
  near(r.reentryKW,drag);
  near(r.engineKW,14);
  near(r.drawKW,contra.intakeKW*.25);
  near(contra.externalDrawKW,contra.heatDrawKW);
  near(b.chargeKW+r.drawKW,150*.25);
  near(r.storedKW,b.chargeKW*.9);
  near(b.storedKWh,r.storedKW*STEP/3600);
  near(r.engineRecoveredKW/14,r.reentryRecoveredKW/drag);
  near(r.engineRecoveredKW+r.reentryRecoveredKW,r.drawKW+r.storedKW);
  near(heatKW,1+14+drag+contra.wasteKW-r.drawKW-r.storedKW);
  near(bypass.readings.heatKW,1+14+drag+bypass.readings.contra.wasteKW);
  near(bypass.readings.thermalBattery.chargeKW,0);
  assert.ok(f.heat<bypass.heat);
  near(f.readings.dragN,bypass.readings.dragN);
});

test('Black Swan can bank actual drag heat while gliding, until the reserve fills',()=>{
  const f = createFlight(starter('blackSwan'),{
    field:0,position:[0,50000,0],velocity:[0,-1500,0],sun:{eclipse:true},
  });
  stepFlight(f);
  const {recovery:r,contra,thermalBattery:b} = f.readings;
  near(contra.liftN+contra.outputKW+r.drawKW,0);
  assert.ok(r.reentryKW>0 && b.storedKWh>0);
  near(r.reentryRecoveredKW,.9*.8*r.reentryKW);
  near(b.storedKWh,r.reentryRecoveredKW*STEP/3600);
  f.thermalKWh[id(f.blueprint,'swanKeel')]=2;
  stepFlight(f);
  near(f.readings.recovery.reentryRecoveredKW,0);
});

test('forecasts and save/restore conserve inventory, long burns meter available capacity once',()=>{
  const f = createFlight(bank,{field:0});
  const cell = id(bank,'thermalBattery');
  f.thermalKWh[cell]=11.99;
  const before = JSON.stringify(f);
  const preview = inspectFlight(f);
  assert.ok(preview.burn.recovery.storedKW>0);
  assert.equal(JSON.stringify(f),before);
  const ship = vehicle(f.blueprint,f);
  const result = runSystems(f,ship,{throttle:1},new Vector3(),new Vector3(),60);
  near(f.thermalKWh[cell],12);
  near(ship.report.recovery.storedKW,.01*3600/60);
  near(result.heatKW,1+ship.report.recovery.engineKW-.6);
  stepFlight(f,{bypassRecovery:true});
  const copy = restoreFlight(JSON.parse(JSON.stringify(f)));
  assert.equal(copy.bypassRecovery,true);
  assert.throws(()=>restoreFlight({...f,bypassRecovery:1}),/thermal/);
  assert.equal(restoreFlight({...f,bypassRecovery:undefined}).bypassRecovery,false);
  stepFlight(f,{field:1});
  stepFlight(copy,{field:1});
  assert.deepEqual(copy,f);
});

test('no collector, broken collectors, RCS, ion drives and reactor waste cannot charge recovery',()=>{
  const f = createFlight(bank);
  f.health[id(bank,'contra')]=0;
  stepFlight(f,{throttle:1});
  near(f.readings.thermalBattery.chargeKW+f.readings.contra.outputKW,0);
  near(f.readings.heatKW,15);
  stage(f);
  stepFlight(f,{throttle:1});
  assert.equal(f.readings.recovery,undefined);
  assert.equal(f.bypassRecovery,undefined);
  near(f.readings.thermalBattery.chargeKW,0);
  near(f.readings.heatKW,15);
  let bp = add(add(newBlueprint(),'xenon',[0,0,1]),'ion',[0,0,2]);
  bp = add(add(add(bp,'reactor',[0,1,0]),'rcs',[0,-1,0]),'contra',[1,0,0]);
  const g = createFlight(bp);
  stepFlight(g,{throttle:1,right:1});
  assert.ok(g.readings.thrustN && g.readings.rcsN);
  near(g.readings.heatKW,1+155+24+.2);
  near(g.readings.contra.heatDrawKW,0);
});
