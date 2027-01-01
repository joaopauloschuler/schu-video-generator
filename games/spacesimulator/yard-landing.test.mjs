import test from 'node:test';
import assert from 'node:assert/strict';
import { Euler, Quaternion } from '../../src/vidgen/data/three/three.core.js';
import { starter } from './yard-blueprint.mjs';
import { pilotControls } from './yard-controls.mjs';
import { vehicle } from './yard-engineering.mjs';
import { STEP, createFlight, restoreFlight, stepFlight } from './yard-flight.mjs';
import { glideInstruments } from './yard-hud.mjs';
import { groundContact, setFlightSurface } from './yard-launch.mjs';
import { startSoaring, ZONE, RINGS } from './yard-soaring.mjs';
import { RUNWAY_Z } from './yard-glide.mjs';

const bp = starter('albatross');
const save = f => JSON.parse(JSON.stringify(f));

function touchdown({site,velocity=[0,-1,-28],pitch=0,bank=0,omega,assist=false}={}) {
  const q = new Quaternion().setFromEuler(new Euler(pitch,0,bank,'YXZ'));
  const f = createFlight(bp,{site,position:[0,1,0]});
  if (site) f.grounded = false;
  f.velocity = velocity;
  f.quaternion = q.toArray();
  if (omega) f.omega = omega;
  const contact = groundContact(vehicle(bp,f),q,f);
  f.position[1] = contact.height+.0001;
  stepFlight(f,{assist});
  return f;
}

function fly(f,seconds,keys='',assist=false) {
  let speed = Math.hypot(...f.velocity);
  const pilot = pilotControls(f,input => {
    stepFlight(f,input);
    const next = Math.hypot(...f.velocity);
    if (f.rolling) assert.ok(next<=speed && f.velocity[1]===0);
    speed = next;
    assert.equal(f.readings.rcsN+f.readings.thrustN+f.readings.contra.liftN,0);
  });
  pilot.assist = assist;
  for (const key of keys) pilot.press(key,'Key'+key);
  for (let i=0;i<=seconds*10 && !f.result;i++) pilot.advance(i*100);
}

test('B steepens a manual or assisted approach without using propulsion', () => {
  for (const assist of [false,true]) {
    const clean = createFlight(bp,{position:[0,500,0],velocity:[0,-1,-30]});
    const braking = restoreFlight(save(clean));
    stepFlight(clean,{assist});
    stepFlight(braking,{assist,brake:true});
    assert.ok(braking.readings.dragN>3*clean.readings.dragN);
    assert.ok(braking.readings.liftN<.9*clean.readings.liftN);
    fly(clean,1,'',assist);
    fly(braking,1,'B',assist);
    assert.ok(braking.velocity[1]<clean.velocity[1]-.5);
    assert.ok(Math.hypot(...braking.velocity)<Math.hypot(...clean.velocity));
  }
});

test('a manual final approach with a short brake input reaches a controlled stop', () => {
  const f = createFlight(bp,{position:[0,5,0],velocity:[0,-1,-30]});
  fly(f,.5,'B');
  assert.ok(!f.rolling && f.position[1]>3 && f.velocity[1]<-1);
  fly(f,6);
  assert.ok(f.rolling && f.velocity[2]<-22);
  fly(f,8,'B');
  assert.equal(f.result,'Landed');
  assert.ok(Object.values(f.health).every(h=>h===1));
});

test('wheel contact keeps forward speed, a saved roll continues and B shortens it', () => {
  for (const [site,assist] of [['runway',false],[undefined,true]]) {
    const f = touchdown({site,assist});
    assert.equal(f.result,null);
    assert.ok(f.rolling && f.grounded && -f.velocity[2]>27 && !f.velocity[1]);
    const delayed = restoreFlight(save(f));
    fly(f,1,'B',assist);
    const resumed = restoreFlight(save(f));
    for (const flight of [f,resumed]) fly(flight,8,'B',assist);
    assert.deepEqual(resumed,f);
    assert.equal(f.result,'Landed');
    assert.ok(!f.rolling && Object.values(f.health).every(h=>h===1));
    assert.equal(Math.hypot(...f.velocity,...f.omega),0);
    fly(delayed,5,'',assist);
    assert.ok(delayed.rolling && delayed.position[2]<f.position[2]);
    fly(delayed,12,'B',assist);
    assert.equal(delayed.result,'Landed');
    assert.ok(delayed.position[2]<f.position[2]-60);
    assert.throws(()=>restoreFlight({...save(f),rolling:true}),/rollout/);
  }
});

test('Q and E steer in opposite directions with limited lateral acceleration', () => {
  for (const [key,side] of [['Q',-1],['E',1]]) {
    const f = touchdown({site:'runway'});
    fly(f,1,key);
    assert.ok(f.position[0]*side>.25 && f.quaternion[1]*side<0);
    assert.ok(f.velocity[0]*side>.5 && Math.abs(f.velocity[0])<3);
    assert.ok(Math.abs(f.omega[1])<.12 && !f.omega[0] && !f.omega[2]);
    const copy = restoreFlight(save(f));
    for (const flight of [f,copy]) fly(flight,1,key+'B');
    assert.deepEqual(copy,f);
  }
});

test('an orbital launch can resume its landing roll after reentry and reload at rest', () => {
  const f = touchdown({site:'orbit',velocity:[0,-1,-3]});
  assert.equal(f.environment,'air');
  assert.ok(f.rolling);
  const resumed = restoreFlight(save(f));
  assert.equal(resumed.site,'orbit');
  fly(resumed,1,'B');
  assert.equal(restoreFlight(save(resumed)).result,'Landed');
  assert.throws(()=>restoreFlight({...save(f),rolling:undefined}),/ground state/);
});

test('sink at the wheel, sideslip, excessive speed, pitch or bank damage the touching part', () => {
  for (const approach of [
    {velocity:[0,-4,-26]}, {velocity:[4,-1,-26]}, {velocity:[0,-1,-50]}, {velocity:[0,-1,9]},
    {pitch:-.09}, {bank:.11}, {pitch:-.01,omega:[-1.5,0,0]},
  ]) {
    const f = touchdown(approach);
    assert.equal(f.result,'Crashed',JSON.stringify(approach));
    assert.ok(Object.values(f.health).some(h=>h<1));
  }
  for (const side of [-1,1]) {
    const f = touchdown({bank:-side*.15});
    const tip = bp.parts.find(p=>p.type==='longTip' && Math.sign(p.at[0])===side);
    assert.ok(f.position[1]>.8 && f.health[tip.id]<1 && f.result==='Crashed');
  }
});

test('a low tip can catch raised terrain during the roll', () => {
  const f = touchdown({site:'runway'});
  setFlightSurface(f,(flight,x)=>x>8 ? 1.5 : 0);
  stepFlight(f,{assist:false});
  const tip = bp.parts.find(p=>p.type==='longTip' && p.at[0]>0);
  assert.ok(!f.rolling && f.result==='Crashed' && f.health[tip.id]<1);
});

test('Silent Flight judges the first contact even if the roll would cross a zone boundary', () => {
  for (const [distance,result] of [[ZONE.start-1,'Landed short'],[ZONE.end-1,'Landed']]) {
    const run = startSoaring(bp);
    run.released = 0;
    run.gateIndex = RINGS.length;
    run.flight.position = [0,.651,RUNWAY_Z-distance];
    run.flight.velocity = [0,-1,-27];
    run.step();
    assert.equal(run.flight.result,result);
    assert.ok(!run.flight.rolling && run.distance<distance+28*STEP);
  }
});

test('the cockpit identifies corrective rudder and suppresses stall warnings during release', () => {
  const f = createFlight(bp,{position:[0,500,0],velocity:[2,-1,-29]});
  stepFlight(f,{assist:false});
  const read = () => glideInstruments(f,false,true);
  assert.match(read().readout,/AoA .*Slip .*° E .*Sink .*m\/s .*Airbrake/);
  f.readings.glider.slip *= -1;
  assert.match(read().readout,/° Q/);
  f.readings.glider.stalled = true;
  assert.match(read().hint,/STALL .*W/);
  f.glideReleaseS = 1;
  assert.doesNotMatch(read().hint,/STALL/);
  f.readings.glider.vertical = true;
  assert.deepEqual(read(),{});
  assert.match(glideInstruments(touchdown(),false,true).hint,/Rollout .*Q\/E .*Braking/);
});
