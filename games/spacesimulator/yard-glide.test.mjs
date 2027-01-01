import test from 'node:test';
import assert from 'node:assert/strict';
import { RUNWAY } from './departure.mjs';
import { edit, starter } from './yard-blueprint.mjs';
import { pilotControls } from './yard-controls.mjs';
import { STEP, createFlight, inspectFlight, restoreFlight, stepFlight } from './yard-flight.mjs';
import { riseField, RUNWAY_Z } from './yard-glide.mjs';

function fly(f,seconds,controls) {
  for (let i=0; i<seconds/STEP && !f.result; i++) stepFlight(f,controls);
}

for (const key of ['albatross','dragonfly','condor','blackSwan']) {
  test(key+' lifts from rest, hovers and glides without power to a runway landing', () => {
    const f = createFlight(starter(key),{mode:'engineering'});
    fly(f,1);
    const depth = key==='blackSwan' ? 1.08 : .65;
    assert.deepEqual(f.position,[0,depth,RUNWAY_Z]);
    assert.deepEqual(f.velocity,[0,0,0]);
    assert.equal(f.result,null);
    assert.equal(f.field,0);
    const report = inspectFlight(f);
    assert.equal(report.outputKW + report.contra.liftN,0);
    const warnings = key==='blackSwan' ? ['Solar charging warms the hull. Stow panels if heat rises.'] : [];
    assert.deepEqual(report.errors,[]);
    assert.deepEqual(report.warnings,warnings);
    assert.ok(f.batteryKWh < report.batteryKWh);
    stepFlight(f,{field:riseField(report)});
    assert.ok(f.position[1] > depth && f.velocity[1] > 0);
    assert.ok(f.readings.contra.outputKW > 0 && f.field < 1);
    assert.ok(Math.abs(f.readings.contra.relief-1.47)<.001);
    while (!f.result && f.position[1]<65 && f.elapsed<10) stepFlight(f);
    assert.ok(f.position[1]>=65);
    fly(f,8,{field:'hover'});
    assert.ok(Math.abs(f.velocity[1])<.1 && Math.abs(f.readings.contra.relief-1)<.01);
    assert.equal(f.position[2],RUNWAY_Z);
    const height = f.position[1], charge = f.batteryKWh;
    stepFlight(f,{field:0});
    fly(f,10);
    const minSpeed = key==='blackSwan' ? 23 : 25;
    assert.ok(f.velocity[2] < -minSpeed && f.velocity[1]<0 && f.velocity[1]>-2);
    assert.ok(f.position[1]<height && f.batteryKWh<charge);
    const { contra, thrustN, rcsN, liftN, dragN } = f.readings;
    assert.equal(contra.outputKW + contra.liftN + thrustN + rcsN,0);
    assert.deepEqual(f.fuelKg,{});
    assert.ok(liftN>0 && dragN>0 && liftN/dragN>18);
    assert.deepEqual(inspectFlight(f).warnings,warnings);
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

test('Black Swan climbs through thin air and holds altitude on 1 AU sunlight alone', () => {
  const bp = starter('blackSwan');
  for (const altitude of [12000,50000,100000,200000]) {
    const f = createFlight(bp,{mode:'engineering',position:[0,altitude,0],field:'hover',holdHeat:true});
    const r = inspectFlight(f);
    assert.ok(r.canLaunch && r.solar.areaM2>30 && r.solar.drawKW>0);
    assert.equal(r.thermalBattery.storedKWh,0);
    f.batteryKWh = 0;
    fly(f,.5);
    assert.deepEqual(f.position,[0,altitude,0]);
    assert.ok(f.batteryKWh>0 && f.readings.thermalBattery.chargeKW>0);
    fly(f,.5,{field:1,throttle:1,forward:1,right:1});
    assert.ok(f.position[1]>altitude && f.velocity[1]>2);
    assert.equal(Math.hypot(f.velocity[0],f.velocity[2]),0);
    assert.ok(f.readings.contra.relief>1.4 && f.readings.heatKW<f.readings.coolingKW);
    assert.equal(f.readings.thermalBattery.dischargeKW,0);
  }
});

test('Black Swan stores spare heat, discharges in eclipse and loses lift with collectors retracted', () => {
  const f = createFlight(starter('blackSwan'),{mode:'engineering',position:[0,200000,0],field:'hover'});
  fly(f,1);
  const charged = f.readings.thermalBattery.storedKWh;
  assert.ok(charged>0);
  fly(f,.1,{sun:{eclipse:true}});
  assert.equal(f.readings.solar.heatKW,0);
  assert.ok(f.readings.thermalBattery.storedKWh<charged);
  assert.deepEqual(f.position,[0,200000,0]);
  const copy = restoreFlight(JSON.parse(JSON.stringify(f)));
  assert.deepEqual(copy.thermalKWh,f.thermalKWh);
  assert.deepEqual(copy.sun,f.sun);
  fly(copy,f.readings.thermalBattery.enduranceS+.1,{sun:{eclipse:false,mode:'stowed'}});
  assert.equal(copy.readings.solar.projectedM2,0);
  assert.equal(copy.readings.thermalBattery.storedKWh,0);
  assert.ok(copy.velocity[1]<0 && copy.readings.contra.relief<.03);
  assert.ok(Math.abs(copy.readings.contra.heatDrawKW-.25*.8)<1e-8);
  stepFlight(copy,{sun:{mode:'fixed'}});
  const fixed = copy.readings.solar.heatKW;
  assert.ok(fixed>0);
  stepFlight(copy,{sun:{mode:'tracking'}});
  assert.ok(copy.readings.solar.heatKW>fixed && copy.readings.contra.relief>1);
});

test('going directly from climb to glide keeps the heading and levels the bank under Assist', () => {
  const f = createFlight(starter('condor'));
  fly(f,6,{field:riseField(inspectFlight(f))});
  fly(f,9,{field:0});
  assert.ok(f.velocity[2]<-25 && Math.abs(f.velocity[0])<.1);
  const pilot = pilotControls(f,controls=>stepFlight(f,controls));
  pilot.assist = true;
  pilot.press(1,'KeyD');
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
  const heavy = edit(bp,{op:'add',type:'tank',at:[0,1,0]});
  assert.throws(()=>createFlight(heavy,{mode:'engineering'}),/lift/);
  const f = createFlight(bp,{position:[0,12,0]});
  fly(f,2);
  assert.equal(f.result,'Crashed');
  assert.ok(Object.values(f.health).some(h=>h<1));
});

test('assisted rudder changes heading without commanding bank', () => {
  const f = createFlight(starter('condor'),{position:[0,500,0],velocity:[0,0,-30]});
  const pilot = pilotControls(f,input => stepFlight(f,input));
  pilot.assist = true;
  pilot.toggleTranslation();
  assert.equal(pilot.translate,false);
  pilot.press(1,'KeyE');
  for (let t=0;t<=1000;t+=100) pilot.advance(t);
  assert.ok(f.quaternion[1]<-.03 && Math.abs(f.quaternion[2])<.01);
});

test('thin air removes aerodynamic torque while powered attitude control remains', () => {
  const spin = altitude => {
    const f = createFlight(starter('blackSwan'),{position:[0,altitude,0],velocity:[0,0,-30]});
    stepFlight(f,{roll:.3,assist:false});
    return -f.omega[2];
  };
  const thin = spin(200000);
  assert.ok(thin>0 && thin<spin(300));
  const f = createFlight(starter('blackSwan'),{position:[0,200000,0],field:'hover'});
  fly(f,.5,{roll:.3,pitch:.2});
  assert.ok(f.quaternion[2]<0 && f.quaternion[0]>0);
  assert.ok(Math.hypot(...f.velocity)<1e-10);
  fly(f,.5,{field:0});
  assert.ok(f.velocity[1]<-4 && Math.hypot(f.velocity[0],f.velocity[2])<1e-6);
  assert.ok(f.quaternion[0]>0 && f.quaternion[2]<0);
});
