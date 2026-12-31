import test from 'node:test';
import assert from 'node:assert/strict';
import { starter } from './yard-blueprint.mjs';
import { inspectFlight } from './yard-flight.mjs';
import { G } from './yard-contra.mjs';
import { createVoyage,restoreVoyage,stepVoyage,STEP } from './universe-voyage.mjs';
import { surfaceField,range,VENT } from './universe-surface.mjs';
import { launchPose,guideAscent,stepAscent,PAD,ORBIT } from './universe-ascent.mjs';

const plan={world:'mars',site:'tharsis',month:1,north:-60,south:20,west:-20,east:20,growth:0,report:{phase:0}};
const field=surfaceField(plan,()=>[.5,.53,.48,.39]);
const flight=pose=>({pose,plan,field});
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,a+' != '+b);
const fuel=f=>Object.values(f.fuelKg).reduce((a,b)=>a+b,0);

test('vertical burns use one systems step, retain the grid origin and survive a saved voyage',()=>{
  const v=createVoyage(starter('cirrus')),f=v.flight;
  v.here='mars';
  v.autopilot=true;
  const c=launchPose(),initial=fuel(f),{massKg}=inspectFlight(f);
  c.throttle=1;
  c.field=.5;
  f.batteryKWh=0;
  const origin=f.position=[15,300,-274];
  stepVoyage(v,{ascent:flight(c)});
  assert.ok(c.vy>0 && c.y>PAD.y && c.readings.thrustN>0);
  close(c.readings.contra.level,.5);
  assert.ok(c.readings.recovery.engineRecoveredKW>0);
  close(c.readings.recovery.reentryRecoveredKW,0);
  close(c.vy,((c.readings.thrustN+c.readings.contra.liftN)/massKg+c.tow-3.71)*STEP);
  close(f.elapsed,STEP);
  close(f.batteryKWh,(24+c.readings.contra.outputKW-c.readings.powerKW)*STEP/3600);
  assert.deepEqual(f.position,origin);
  assert.ok(fuel(f)<initial);
  const copy=restoreVoyage(JSON.parse(JSON.stringify(v)));
  assert.equal(copy.flight.environment,'orbit');
  close(fuel(copy.flight),fuel(f));
});

test('loaned Cirrus crosses the basin and hovers over the vent without thrust',()=>{
  const v=createVoyage(),c=launchPose(true),ascent=flight(c);
  const initial=fuel(v.flight);
  c.field=1;
  stepVoyage(v,{ascent});
  assert.equal(fuel(v.flight),initial);
  close(v.flight.elapsed,STEP);
  const cold=c.readings.contra;
  assert.ok(cold.relief>1 && c.vy>0);
  close(cold.liftN/cold.heatDrawKW,1000*3.71/G);
  guideAscent(c,'vent');
  for (let i=0;i<18/STEP;i++) stepAscent(v.flight,ascent);
  assert.ok(range(c,VENT)<1);
  assert.ok(Math.abs(c.vy)<.02);
  assert.ok(c.readings.contra.availableKW>cold.availableKW*2);
  close(c.readings.thrustN,0);
  close(c.tow,0);
  const hoveringFuel=fuel(c.loan);
  for (let i=0;i<1/STEP;i++) stepAscent(v.flight,ascent);
  assert.equal(fuel(c.loan),hoveringFuel);
  c.field=1;
  c.guide=null;
  stepAscent(v.flight,ascent);
  assert.ok(c.vy>0 && c.readings.contra.relief>1);
  Object.assign(c,{y:ORBIT});
  stepAscent(v.flight,ascent);
  close(c.readings.contra.ambientKW,0);
  close(c.readings.contra.heatDrawKW,c.readings.recovery.equipmentDrawKW);
});

test('loaned Cirrus cuts thrust at orbital insertion and can start down again',()=>{
  const v=createVoyage();
  for (const manual of [false,true]) {
    const c=launchPose(true),ascent=flight(c);
    Object.assign(c,{y:ORBIT-1,vy:240,parkedOnPad:false});
    if (manual) c.throttle=1;
    else guideAscent(c,'orbit');
    stepVoyage(v,{ascent});
    const remaining=fuel(c.loan);
    stepVoyage(v,{ascent});
    assert.equal(c.y,ORBIT);
    assert.equal(c.readings.thrustN,0);
    assert.equal(c.tow,0);
    assert.equal(fuel(c.loan),remaining);
    guideAscent(c,'land');
    stepVoyage(v,{ascent});
    assert.ok(c.y<ORBIT && c.vy<0);
  }
});

test('the tender carries a station to orbit, through a manual diversion and back to its pad',()=>{
  const v=createVoyage(starter('station')),c=launchPose(),ascent=flight(c);
  guideAscent(c,'orbit');
  stepAscent(v.flight,ascent);
  assert.ok(c.tow>0);
  for (let i=0;i<18/STEP && c.y<ORBIT;i++) stepAscent(v.flight,ascent);
  assert.equal(c.y,ORBIT);
  const descent=launchPose(false,true);
  const down=flight(descent);
  for (let i=0;i<4/STEP;i++) stepAscent(v.flight,down);
  assert.ok(descent.y<ORBIT-10);
  for (let i=0;i<2/STEP;i++) stepAscent(v.flight,down,{forward:1,right:1});
  assert.ok(range(descent,PAD)>10 && descent.guide==='hover');
  guideAscent(descent,'land');
  for (let i=0;i<24/STEP && !descent.parkedOnPad;i++) stepAscent(v.flight,down);
  assert.ok(descent.parkedOnPad);
  assert.equal(descent.y,PAD.y);
  assert.equal(range(descent,PAD),0);
  assert.equal(descent.guide,null);
});

test('manual pitch and lift leave the view independent and brake holds the current height',()=>{
  const v=createVoyage(),c=launchPose(),ascent=flight(c);
  Object.assign(c,{y:100,parkedOnPad:false});
  stepAscent(v.flight,ascent,{pitch:-1,roll:1});
  assert.ok(c.vy<0 && c.bank<0 && c.yaw<0);
  assert.equal(c.pitch,0);
  for (let i=0;i<30;i++) stepAscent(v.flight,ascent,{up:1});
  assert.ok(c.vy>0);
  const height=c.y;
  stepAscent(v.flight,ascent,{brake:true});
  assert.equal(c.hold,height);
  assert.equal(c.guide,'hover');
  stepAscent(v.flight,ascent,{thrust:1});
  assert.ok(c.throttle>0 && !c.guide);
});
