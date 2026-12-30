import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { starter } from './yard-blueprint.mjs';
import { createFlight, inspectFlight, restoreFlight, STEP, stepFlight, canCoast } from './yard-flight.mjs';
import { EARTH_RADIUS, ATMOSPHERE, stepEarth } from './yard-earth.mjs';
import { ION_ALTITUDE, ION_MU, ION_PERIOD, ION_RADIUS, ION_SPEED } from './yard-ion.mjs';
import { flightPath } from './yard-trajectory.mjs';

const close = (actual,target,epsilon=1e-6) => assert.ok(Math.abs(actual-target)<epsilon,actual+' ≠ '+target);
const orbit = (orbitSpeed=100,key='tug') => createFlight(starter(key),{site:'orbit',orbitSpeed});
const path = f => flightPath(f,inspectFlight(f));
const roundTrip = f => restoreFlight(JSON.parse(JSON.stringify(f)));

test('orbit starts in unpowered circular flight with every field off', () => {
  for (const key of ['tug','cirrus','blackSwan','ionSwan','station']) {
    const f = orbit(100,key);
    const { gravity,altitude,contra } = inspectFlight(f);
    close(gravity,ION_MU/ION_RADIUS**2);
    close(altitude,ION_ALTITUDE);
    if (contra) assert.equal(f.field,0);
    assert.deepEqual(f.velocity,[0,0,-ION_SPEED]);
    stepFlight(f);
    assert.equal(f.readings.thrustN+f.readings.dragN+f.readings.liftN,0);
    close(f.velocity[1],0);
    const course = path(f);
    close(course.periodS,ION_PERIOD);
    close(course.apoapsisM,ION_ALTITUDE);
    close(course.periapsisM,ION_ALTITUDE);
    assert.equal(course.entry,undefined);
    assert.deepEqual(roundTrip(f).velocity,f.velocity);
  }
});

test('engineering checks the available field without activating it in orbit', () => {
  const f = createFlight(starter('blackSwan'),{site:'orbit',mode:'engineering'});
  assert.equal(f.field,0);
  const { contra,canLaunch } = inspectFlight(f);
  assert.ok(canLaunch && contra.availableKW>0);
  assert.equal(contra.liftN,0);
});

test('an oblique circular coast returns to the airfield after one lap', () => {
  const p = new Vector3(190,ION_ALTITUDE,-2100), v = new Vector3(.6*ION_SPEED,0,-.8*ION_SPEED);
  const start = p.clone(), zero = new Vector3();
  for (let i=0;i<600;i++) stepEarth(p,v,zero,ION_PERIOD/600);
  close(p.distanceTo(start),0,1e-5);
  close(v.length(),ION_SPEED);
});

test('an eccentric orbit conserves angular momentum and reaches the predicted apoapsis', () => {
  const f = orbit(110), course = path(f);
  close(course.periapsisM,ION_ALTITUDE);
  assert.ok(course.apoapsisM>3000000 && !course.escape);
  const p = new Vector3(...f.position), v = new Vector3(...f.velocity), zero = new Vector3();
  for (let i=0;i<4800;i++) stepEarth(p,v,zero,course.periodS/9600);
  close(p.y,course.apoapsisM,2);
  close((p.y+EARTH_RADIUS)*v.z,ION_RADIUS*f.velocity[2],.01);
  close(v.y,0,.005);
  assert.equal(path(orbit(142)).escape,true);
});

test('free fall and slow starts cross the atmosphere and preserve the launch site', () => {
  for (const speed of [0,90]) {
    const f = orbit(speed);
    const course = path(f);
    close(course.entry.radius,EARTH_RADIUS+ATMOSPHERE);
    close(course.points.at(-1).radius,EARTH_RADIUS);
    stepFlight(f,{},1);
    assert.ok(f.velocity[1]<-1 && f.position[1]<ION_ALTITUDE);
    for (let i=0;i<420 && canCoast(f);i++) stepFlight(f,{},1);
    assert.equal(f.environment,'air');
    assert.equal(roundTrip(f).site,'orbit');
    assert.throws(() => stepFlight(f,{},1),/coast/);
    stepFlight(f);
    assert.ok(f.readings.dragN>0 && f.readings.heatKW>0);
    f.position[1] = 1;
    stepFlight(f);
    assert.equal(f.result,'Crashed');
  }
});

test('near-vertical coasts reach the surface even with a small sideways drift', () => {
  const f = orbit(0);
  for (const climb of [0,500,-500]) {
    f.velocity = [.001,climb,0];
    const course = path(f), end = course.points.at(-1);
    assert.ok(course.phase<course.entry.angle && course.entry.angle<end.angle);
    close(end.radius,EARTH_RADIUS,.01);
  }
});

test('ground launches enter space with working engines and can return to air', () => {
  for (const site of ['runway','pad']) {
    const f = createFlight(starter('tug'),{site});
    f.grounded = false;
    f.position[1] = ATMOSPHERE-.1;
    f.velocity = [0,500,0];
    stepFlight(f);
    assert.equal(f.environment,'orbit');
    const restored = roundTrip(f);
    assert.equal(restored.site,site);
    const fuel = inspectFlight(restored).fuelKg;
    stepFlight(restored,{throttle:1});
    assert.ok(inspectFlight(restored).fuelKg<fuel);
    restored.velocity = [0,-1500,0];
    stepFlight(restored);
    assert.equal(restored.environment,'air');
  }
});

test('manual ion burns spend xenon and increase orbital energy', () => {
  const f = orbit(100,'ionSwan'), before = inspectFlight(f);
  assert.equal(canCoast(f,{throttle:.5}),false);
  stepFlight(f,{throttle:1});
  assert.ok(f.readings.thrustN>0);
  assert.ok(inspectFlight(f).propellant.xenon<before.propellant.xenon);
  assert.ok(-f.velocity[2]>ION_SPEED);
});

test('hover accounts for curvature and half weight relief gives a parabolic coast', () => {
  const f = orbit(100,'blackSwan');
  stepFlight(f,{field:'hover'});
  close(f.readings.contra.liftN,0);
  const full = inspectFlight({...f,field:1}).contra;
  f.field = .5/full.relief;
  const course = path(f);
  assert.ok(course.escape && course.parabolic);
  stepFlight(f);
  close(f.velocity[1],.5*ION_MU/ION_RADIUS**2*STEP);
  assert.deepEqual(f.omega,[0,0,0]);
  for (let i=0;i<120;i++) stepFlight(f,{},1);
  assert.ok(path(f).parabolic);
  const drop = orbit(0,'blackSwan');
  stepFlight(drop,{field:'hover'},1);
  close(drop.velocity[1],0);
  drop.gravity=0;
  stepFlight(drop,{field:1},1);
  assert.ok(drop.readings.contra.outputKW>0);
  assert.equal(drop.readings.contra.liftN,0);
  close(drop.position[1],ION_ALTITUDE);
  assert.equal(roundTrip(drop).gravity,0);
});

test('coast acceleration advances the heat and power inventories and stops under control', () => {
  const f = orbit(100,'blackSwan');
  const initial = f.batteryKWh;
  stepFlight(f,{},1);
  assert.ok(f.batteryKWh<initial && inspectFlight(f).thermalBattery.storedKWh>0);
  assert.equal(f.elapsed,1);
  assert.throws(() => stepFlight(f,{pitch:1},1),/coast/);
  f.gravity = 1.62;
  const predicted = path(f);
  assert.equal(predicted.preset,true);
  assert.ok(predicted.points.at(-1).radius>ION_RADIUS);
  stepFlight(f,{},1);
  assert.equal(inspectFlight(f).gravity,1.62);
});
