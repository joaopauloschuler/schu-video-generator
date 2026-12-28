import test from 'node:test';
import assert from 'node:assert/strict';
import { RUNWAY } from './departure.mjs';
import { edit, starter } from './yard-blueprint.mjs';
import { pilotControls } from './yard-controls.mjs';
import { STEP, createFlight, inspectFlight, restoreFlight, stepFlight } from './yard-flight.mjs';
import { RUNWAY_Z } from './yard-glide.mjs';

function fly(f,seconds,controls) {
  for (let i=0; i<seconds/STEP && !f.result; i++) stepFlight(f,controls);
}

for (const key of ['albatross','dragonfly','condor']) {
  test(key+' lifts from rest, hovers and glides without power to a runway landing', () => {
    const f = createFlight(starter(key),{mode:'engineering'});
    fly(f,1);
    assert.deepEqual(f.position,[0,.65,RUNWAY_Z]);
    assert.deepEqual(f.velocity,[0,0,0]);
    assert.equal(f.result,null);
    assert.equal(f.field,0);
    const report = inspectFlight(f);
    assert.equal(report.outputKW + report.contra.liftN,0);
    assert.deepEqual([...report.errors,...report.warnings],[]);
    assert.ok(f.batteryKWh < report.batteryKWh);
    stepFlight(f,{field:1});
    assert.ok(f.position[1] > .65 && f.velocity[1] > 0);
    assert.ok(f.readings.contra.outputKW > 0 && f.readings.contra.relief > 1);
    while (!f.result && f.position[1]<65 && f.elapsed<10) stepFlight(f);
    assert.ok(f.position[1]>=65);
    fly(f,8,{field:'hover'});
    assert.ok(Math.abs(f.velocity[1])<.1 && Math.abs(f.readings.contra.relief-1)<.01);
    assert.equal(f.position[2],RUNWAY_Z);
    const height = f.position[1], charge = f.batteryKWh;
    stepFlight(f,{field:0});
    fly(f,10);
    assert.ok(f.velocity[2] < -25 && f.velocity[1]<0 && f.velocity[1]>-2);
    assert.ok(f.position[1]<height && f.batteryKWh<charge);
    const { contra, thrustN, rcsN, liftN, dragN } = f.readings;
    assert.equal(contra.outputKW + contra.liftN + thrustN + rcsN,0);
    assert.deepEqual(f.fuelKg,{});
    assert.ok(liftN>0 && dragN>0 && liftN/dragN>18);
    assert.deepEqual(inspectFlight(f).warnings,[]);
    const copy = restoreFlight(JSON.parse(JSON.stringify(f)));
    for (const flight of [f,copy]) fly(flight,1);
    assert.deepEqual(copy,f);
    fly(f,70);
    assert.equal(f.result,'Landed');
    const range = RUNWAY_Z-f.position[2];
    assert.ok(range>600 && range<RUNWAY && Math.abs(f.position[0])<1);
    assert.ok(Object.values(f.health).every(h=>h===1));
  });
}

test('going directly from climb to glide keeps the heading and accepts a manual bank', () => {
  const f = createFlight(starter('condor'));
  fly(f,6,{field:1});
  fly(f,9,{field:0});
  assert.ok(f.velocity[2]<-25 && Math.abs(f.velocity[0])<.1);
  const pilot = pilotControls(f,controls=>stepFlight(f,controls));
  pilot.press(1,'KeyE');
  pilot.press(2,'Equal');
  for (let t=0;t<=2000;t+=100) pilot.advance(t);
  assert.equal(pilot.throttle,0);
  assert.ok(f.quaternion[2]<-.2 && f.velocity[0]>6);
  pilot.release(1);
  for (let t=2100;t<=4000;t+=100) pilot.advance(t);
  assert.ok(Math.abs(f.quaternion[2])<.03 && f.velocity[0]>6);
});

test('lifting a heavy refit needs enough field capacity and a low drop damages the gear', () => {
  const bp = starter('albatross');
  const heavy = edit(bp,{op:'add',type:'hull',at:[0,1,0]});
  assert.throws(()=>createFlight(heavy,{mode:'engineering'}),/lift/);
  const f = createFlight(bp,{position:[0,12,0]});
  fly(f,2);
  assert.equal(f.result,'Crashed');
  assert.ok(Object.values(f.health).some(h=>h<1));
});
