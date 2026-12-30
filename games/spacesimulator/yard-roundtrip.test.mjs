import test from 'node:test';
import assert from 'node:assert/strict';
import { Quaternion } from '../../src/vidgen/data/three/three.core.js';
import { starter, stats } from './yard-blueprint.mjs';
import { G, vehicle } from './yard-engineering.mjs';
import { EARTH_RADIUS, massCentre } from './yard-earth.mjs';
import { createFlight, inspectFlight, restoreFlight, stepFlight } from './yard-flight.mjs';
import { ION_ALTITUDE, ION_CIRCUMFERENCE, ION_PERIOD, ION_RADIUS, ION_SPEED } from './yard-ion.mjs';
import { groundContact } from './yard-launch.mjs';
import { startRoundTrip, advanceRoundTrip, cancelRoundTrip } from './yard-roundtrip.mjs';

const launch = (key='ionSwan',site='runway') => createFlight(starter(key),{ mode:'engineering',site });
const close = (a,b,epsilon=1e-6) => assert.ok(Math.abs(a-b)<epsilon,a+' ≠ '+b);

test('preflight rejects unsupported starts without spending anything', () => {
  assert.throws(()=>startRoundTrip(launch('ionSwan','orbit')), /Runway 36/);
  assert.throws(()=>startRoundTrip(launch('blackSwan')), /Ion Swan/);
  const f = launch();
  f.sun.eclipse = true;
  assert.throws(()=>startRoundTrip(f), /sunlight/);
  f.sun.eclipse = false;
  f.fuelKg[Object.keys(f.fuelKg)[0]] = 700;
  const before = structuredClone(f);
  assert.throws(()=>startRoundTrip(f), /xenon/);
  assert.deepEqual(f,before);
});

test('loss of required systems releases control and keeps the manual flight live', () => {
  const f = launch(), trip = startRoundTrip(f);
  assert.throws(()=>advanceRoundTrip(f,trip,NaN), /duration/);
  advanceRoundTrip(f,trip,.05);
  f.thermalReactor.status = 'scram';
  const before = structuredClone(f);
  advanceRoundTrip(f,trip,.1);
  assert.deepEqual(f,before);
  assert.match(trip.error,/reactor/);
  assert.ok(!trip.active && !f.result);
  stepFlight(f,{field:0});
  assert.ok(f.elapsed>before.elapsed);
});

function checkManual(f,trip) {
  const manual = structuredClone(f), controls = {...trip};
  cancelRoundTrip(manual,controls);
  assert.ok(!controls.active && controls.phase==='cancelled');
  assert.equal(controls.warp,1);
  assert.equal(controls.throttle,0);
  advanceRoundTrip(manual,controls,1);
  assert.deepEqual(manual,f);
  const resumed = restoreFlight(manual);
  stepFlight(resumed);
  assert.ok(resumed.elapsed>f.elapsed && !resumed.result);
  assert.equal(resumed.readings.thrustN,0);
  assert.deepEqual(resumed.fuelKg,f.fuelKg);
}

test('one engineering flight meets Meridian, coasts a lap, brakes and returns to its wheels', () => {
  const f = launch(), trip = startRoundTrip(f), bp = f.blueprint;
  const initial = inspectFlight(f), start = [...f.position];
  const tank = bp.parts.find(p=>p.type==='xenon').id;
  const ve = stats(bp.parts.find(p=>p.type==='ion')).ispS*G;
  const insertion = initial.massKg*(1-Math.exp(-ION_SPEED/ve));
  const reverse = (initial.massKg-insertion)*(1-Math.exp(-ION_SPEED/ve));
  const phases = [];
  let elapsed = 0, recovery = false, approach = false, closest = Infinity, sink;
  while (trip.active && elapsed<240) {
    const dt = trip.phase==='landing' ? .01 : .05;
    const fuel = f.fuelKg[tank], time = f.elapsed, throttle = trip.throttle;
    sink = -f.velocity[1];
    advanceRoundTrip(f,trip,dt);
    elapsed += dt;
    assert.ok(f.elapsed>=time && f.fuelKg[tank]<=fuel && f.blueprint===bp);
    assert.equal(trip.error,null);
    if (phases.at(-1)!==trip.phase) {
      phases.push(trip.phase);
      if (trip.active) checkManual(f,trip);
    }
    if (trip.phase==='insertion' || trip.phase==='braking') {
      const speed = -f.velocity[2];
      const centre = massCentre(f,vehicle(bp,f).com);
      close(centre.y,ION_ALTITUDE);
      const phase = trip.arcM/ION_RADIUS+(centre.z-start[2]-initial.com[2])/EARTH_RADIUS;
      close(Math.sin(phase),0);
      close(Math.cos(phase),1);
      assert.ok(speed>=0 && speed<=ION_SPEED && f.field==='hover');
      const braking = trip.phase==='braking';
      if (throttle && f.readings.thrustN) {
        assert.equal(f.readings.thrustN,3);
        close((fuel-f.fuelKg[tank])/(f.elapsed-time),3/ve,1e-9);
        close(Math.abs(f.quaternion[braking ? 1 : 3]),1);
      }
      if (!braking && trip.station.rangeM<150 && trip.station.speedMS>.15) approach = true;
    }
    if (['rendezvous','orbit','turn'].includes(trip.phase)) {
      close(f.fuelKg[tank],initial.fuelKg-insertion);
      close(-f.velocity[2],ION_SPEED);
      close(f.position[1],ION_ALTITUDE);
      assert.equal(f.field+f.readings.liftN+f.readings.thrustN,0);
      if (trip.phase==='rendezvous') {
        assert.ok(trip.rendezvous && trip.station.rangeM<60 && trip.station.speedMS<.1);
        assert.ok(trip.station.offset[1]>23 && trip.station.offset[2]<0);
      }
      closest = Math.min(closest,trip.station.rangeM);
    }
    if (trip.phase==='reentry' && f.readings.recovery.reentryRecoveredKW>0) recovery = true;
  }
  assert.deepEqual(phases,['climb','insertion','rendezvous','orbit','turn','braking','descent','reentry','landing','landed']);
  assert.ok(approach && recovery && trip.recoveredKJ>100);
  close(closest,24,.01);
  assert.ok(trip.orbitComplete && trip.coastS>=ION_PERIOD && trip.arcM>1000*ION_CIRCUMFERENCE);
  assert.ok(f.elapsed>(insertion+reverse)*ve/3+ION_PERIOD);
  close(f.fuelKg[tank],initial.fuelKg-insertion-reverse);
  assert.equal(f.result,'Landed');
  assert.ok(groundContact(vehicle(bp,f),new Quaternion(...f.quaternion),f).wheel);
  close(sink,.5,.02);
  start.forEach((value,i)=>close(f.position[i],value,.01));
  assert.ok(Object.values(f.health).every(h=>h===1));
});
