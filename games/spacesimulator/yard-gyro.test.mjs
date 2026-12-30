import test from 'node:test';
import assert from 'node:assert/strict';
import { Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { edit, newBlueprint, starter, stats } from './yard-blueprint.mjs';
import { refit, weld } from './yard-assembly.mjs';
import { vehicle, wheelProjection, wheelTorque } from './yard-engineering.mjs';
import { STEP, canCoast, createFlight, impact, inspectFlight, restoreFlight, stage, stepFlight, worldDirection, worldPoint } from './yard-flight.mjs';
import { createIonFlight, startIonInsertion, stepIonFlight } from './yard-ion.mjs';

const near = (a,b) => assert.ok(Math.abs(a-b)<1e-7,a+' != '+b);
const add = (bp,type,at,scale=1) => edit(bp,{op:'add',type,at,scale});

test('both electric modules turn a heavy station faster in manual and assisted flight without RCS', () => {
  const station = starter('station');
  for (const assist of [true,false]) {
    const rates = [station,add(station,'reactionWheel',[1,0,2]),add(station,'cmg',[1,0,2])].map(bp => {
      const f = createFlight(bp,{mode:'engineering'});
      assert.equal(inspectFlight(f).rcsN,0);
      for (let i=0;i<12;i++) stepFlight(f,{yaw:1,assist});
      assert.deepEqual(f.velocity,[0,0,0]);
      return -f.omega[1];
    });
    assert.ok(rates[0]>0 && rates[1]>2*rates[0] && rates[2]>2*rates[1]);
  }
});

test('off-centre rotors turn around a coasting mass centre and leave monopropellant for braking', () => {
  const bp = add(add(starter(),'reactionWheel',[0,1,0]),'cmg',[1,1,0]);
  const f = createFlight(bp,{velocity:[1,2,-3]}), fuel = {...f.fuelKg};
  const {com} = inspectFlight(f), start = worldPoint(f,com);
  for (let i=0;i<60;i++) stepFlight(f,{pitch:.8,roll:1});
  assert.ok(Math.hypot(...f.omega)>.5);
  assert.deepEqual(f.fuelKg,fuel);
  assert.deepEqual(f.velocity,[1,2,-3]);
  assert.equal(f.readings.thrustN+f.readings.rcsN,0);
  worldPoint(f,com).forEach((v,i) => near(v,start[i]+f.velocity[i]*f.elapsed));
  stepFlight(f,{brake:true});
  assert.ok(f.readings.rcsN>0 && Math.hypot(...f.velocity)<Math.sqrt(14));
  assert.notDeepEqual(f.fuelKg,fuel);
});

test('torque follows Systems power, health and command availability while mass stays on board', () => {
  const bp = add(add(newBlueprint(),'cmg',[1,0,0]),'solar',[-1,0,0]);
  const gyro = bp.parts[1].id, panel = bp.parts[2].id;
  assert.throws(() => edit(bp,{op:'root',id:gyro}),/command/);
  function trial(damaged,speed,expectedNm,power,heat) {
    const f = createFlight(bp);
    f.batteryKWh = 0;
    if (damaged) impact(f,damaged,speed);
    const r = inspectFlight(f);
    near(r.massKg,610+380+84);
    stepFlight(f,{yaw:1,assist:false});
    near(f.readings.powerKW,power);
    near(f.readings.heatKW,heat);
    near(-f.omega[1],.85*expectedNm*STEP/r.inertia[1]);
  }
  trial(null,0,18000+144000*10/12,12,6);
  trial(gyro,5.5,18000+144000*.75,11,5.5);
  trial(gyro,12,18000,2,1);
  trial(panel,12,0,0,0);
  trial(bp.root,12,0,12,6);
});

test('scaled wheels stack and hold both velocity directions on a saved, RCS-free orbit', () => {
  const bp = add(add(newBlueprint(),'reactionWheel',[-1,0,0],.5),'cmg',[1,0,0],1.25);
  const f = createFlight(bp,{site:'orbit'}), r = inspectFlight(f);
  near(wheelTorque(r),18000+36000*.25+144000*1.25**2);
  near(r.powerKW,2+2*.25+12*1.25**2);
  near(r.heatKW,1+.8*.25+6*1.25**2);
  assert.equal(r.rcsN,0);
  const coast = restoreFlight(JSON.parse(JSON.stringify(f)));
  for (const velocityHold of ['retrograde','prograde']) {
    const controls = {velocityHold};
    for (let i=0;i<900 && !canCoast(f,controls);i++) {
      stepFlight(f,controls);
      stepFlight(coast);
    }
    assert.ok(canCoast(f,controls));
    f.velocity.forEach((v,i) => near(v,coast.velocity[i]));
    const centre = worldPoint(coast,r.com);
    worldPoint(f,r.com).forEach((v,i) => near(v,centre[i]));
  }
  assert.ok(f.batteryKWh<r.batteryKWh);
});

test('ion guidance can counter offset thrust with an add-on wheel when the command wheel is weak', () => {
  const bp = add(starter('ionSwan'),'reactionWheel',[0,1,0],.5);
  const wheel = bp.parts.find(p => stats(p).gyroNm);
  for (const health of [1,0]) {
    const f = createIonFlight(bp);
    f.health[bp.root] = 1e-7;
    f.health[wheel.id] = health;
    stepIonFlight(f,1,STEP);
    if (health) assert.equal(f.result,null);
    else assert.match(f.result,/Balance/);
  }
});

test('the offset tug turns immediately without Assist and after the command wheel fills with Assist', () => {
  const bp = add(starter('tug'),'truss',[0,1,0]);
  const f = createFlight(bp,{site:'orbit'}), manual = restoreFlight(f);
  const report = inspectFlight(f);
  const { marginNm,saturationS } = wheelProjection(report);
  assert.ok(marginNm>10000 && saturationS>13 && saturationS<15);
  stepFlight(manual,{throttle:1,assist:false});
  assert.ok(manual.omega[0]>0);
  near(manual.readings.wheelDuty,0);
  for (let i=0;i<10/STEP;i++) stepFlight(f,{throttle:1});
  near(f.omega[0],0);
  assert.ok(f.wheelMomentumNms[0]>report.torqueNm[0]*10);
  assert.ok(f.readings.wheelDuty>.4 && f.readings.wheelDemandNm[0]<0);
  near(f.readings.wheelDeliveredNm[0],f.readings.wheelDemandNm[0]);
  for (let i=0;i<6/STEP;i++) stepFlight(f,{throttle:1});
  near(f.wheelMomentumNms[0],report.wheelCapacityNms);
  near(f.readings.wheelDeliveredNm[0],0);
  assert.ok(f.omega[0]>1 && f.readings.thrustN>0 && wheelProjection(inspectFlight(f)).saturated);
});

test('a partial final impulse fills one axis, leaves cross-axis torque and lets reverse input unload', () => {
  const f = createFlight(starter('tug'));
  const capacity = inspectFlight(f).wheelCapacityNms;
  f.wheelMomentumNms = [capacity-3000*STEP,0,0];
  stepFlight(f,{torqueNm:[6000,0,0]});
  near(f.readings.wheelDeliveredNm[0],-3000);
  near(f.wheelMomentumNms[0],capacity);
  const report = inspectFlight(f);
  near(wheelProjection(report,[-6000,0,0]).saturationS,0);
  near(wheelProjection(report,[6000,0,0]).saturationS,2*capacity/6000);
  near(wheelProjection(report,[0,3000,0]).saturationS,capacity/3000);
  assert.ok(!wheelProjection(report,[0,3000,0],{control:0}).available);
  const excessive = wheelProjection(report,[0,20000,0]);
  assert.ok(excessive.marginNm<0 && !excessive.saturated && excessive.saturationS===0);
  stepFlight(f,{assist:false,pitch:-1,yaw:1});
  near(f.readings.wheelDeliveredNm[0],0);
  assert.ok(f.readings.wheelDeliveredNm[1]<0);
  stepFlight(f,{assist:false,pitch:1});
  assert.ok(f.wheelMomentumNms[0]<capacity);
});

test('stored momentum survives a cut, warped coast, blackout and JSON resume', () => {
  const bp = add(starter('tug'),'truss',[0,1,0]);
  const f = createFlight(bp,{site:'orbit'});
  stepFlight(f,{throttle:1});
  const stored = [...f.wheelMomentumNms];
  for (const p of bp.parts) if (p.type==='solar') impact(f,p.id,20);
  f.batteryKWh = 0;
  stepFlight(f,{},1);
  stepFlight(f,{pitch:1});
  assert.equal(f.readings.allocation.control,0);
  assert.deepEqual(f.wheelMomentumNms,stored);
  const copy = restoreFlight(JSON.parse(JSON.stringify(f)));
  assert.deepEqual(copy.wheelMomentumNms,stored);
  assert.deepEqual(restoreFlight({...f,wheelMomentumNms:undefined}).wheelMomentumNms,[0,0,0]);
  for (const wheelMomentumNms of [null,[0],[NaN,0,0],[0,1e8,0]]) {
    assert.throws(()=>restoreFlight({...f,wheelMomentumNms}));
  }
});

test('turns conserve the world angular momentum of hull and spinning rotors together', () => {
  const f = createFlight(starter('tug'),{omega:[.1,-.2,.3]});
  f.wheelMomentumNms = [9000,2000,-1000];
  const {inertia} = vehicle(f.blueprint,f);
  const total = () => worldDirection(f,new Vector3(...f.omega).applyMatrix3(inertia)
    .add(new Vector3(...f.wheelMomentumNms)).toArray());
  const initial = total();
  for (let i=0;i<120;i++) stepFlight(f,i<24 ? {assist:false,roll:1,pitch:.5} : {});
  total().forEach((n,i) => near(n,initial[i]));
});

test('wing control can steer without changing stored momentum', () => {
  const f = createFlight(starter('explorer'),{environment:'air'});
  stepFlight(f,{roll:.1});
  assert.ok(f.omega[2]<0);
  near(f.readings.wheelDuty,0);
  near(Math.hypot(...f.wheelMomentumNms),0);
});

test('capacity follows scaled working hardware, removed rotors leave with their share and welds rotate spin', () => {
  const core = add(newBlueprint(),'dock',[0,0,-1]);
  const bp = add(core,'reactionWheel',[1,0,0],.5), id = bp.parts.at(-1).id;
  const f = createFlight(edit(bp,{op:'stage',id,stage:1}));
  const base = inspectFlight(createFlight(core)).wheelCapacityNms;
  near(inspectFlight(f).wheelCapacityNms,base+216000/8);
  f.wheelMomentumNms = [0,0,(base+216000/8)/2];
  stage(f);
  near(f.wheelMomentumNms[2],base/2);
  refit(f,bp);
  near(f.wheelMomentumNms[2],base/2);
  impact(f,id,3);
  near(inspectFlight(f).wheelCapacityNms,base+.75*216000/8);
  const other = createFlight(add(core,'cmg',[1,0,0]));
  other.wheelMomentumNms = [5,6,7];
  weld(f,{flight:other,mount:{partId:core.parts[1].id,portId:core.parts[1].id}});
  assert.deepEqual(restoreFlight(f).wheelMomentumNms,[-5,6,base/2-7]);
});

test('ion guidance stops at the wheel reserve boundary inside a warped step without spending preview inventory', () => {
  const bp = starter('ionSwan');
  const f = createIonFlight(bp,{loads:[{id:bp.root,at:[0,5,0],massKg:1}]});
  const report = inspectFlight(f);
  f.wheelMomentumNms[0] = report.wheelCapacityNms-100*report.torqueNm[0];
  const before = structuredClone(f);
  assert.throws(()=>startIonInsertion(f),/saturation/);
  assert.deepEqual(f,before);
  stepIonFlight(f,1,720);
  assert.match(f.result,/saturation/);
  assert.ok(f.elapsed>99 && f.elapsed<=100);
  assert.ok(f.wheelMomentumNms[0]>before.wheelMomentumNms[0] && f.readings.wheelDuty>0);
});

test('warped ion steps catch a full wheel before draining xenon reverses the torque', () => {
  const bp = add(starter('ionSwan'),'xenon',[0,1,0],.5);
  // The load nearly balances the upper bottle. The mass centre crosses the
  // thrust line after the first gram drains from that bottle.
  const f = createIonFlight(bp,{loads:[{id:bp.root,at:[0,-12.3748,0],massKg:10}]});
  f.wheelMomentumNms[0] = inspectFlight(f).wheelCapacityNms-.0001;
  const slow = structuredClone(f);
  for (let i=0;i<720 && !slow.result;i++) stepIonFlight(slow,1,1);
  assert.match(slow.result,/saturation/);
  stepIonFlight(f,1,720);
  assert.match(f.result,/saturation/);
  assert.ok(Math.abs(f.elapsed-slow.elapsed)<1);
});
