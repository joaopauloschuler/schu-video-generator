import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, newBlueprint, starter, stats } from './yard-blueprint.mjs';
import { wheelTorque } from './yard-engineering.mjs';
import { STEP, canCoast, createFlight, impact, inspectFlight, restoreFlight, stepFlight, worldPoint } from './yard-flight.mjs';
import { createIonFlight, stepIonFlight } from './yard-ion.mjs';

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
