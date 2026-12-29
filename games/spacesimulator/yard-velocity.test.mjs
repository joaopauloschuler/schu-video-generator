import test from 'node:test';
import assert from 'node:assert/strict';
import { Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { starter } from './yard-blueprint.mjs';
import { pilotControls } from './yard-controls.mjs';
import { canCoast, createFlight, startEVA, stepFlight, worldDirection } from './yard-flight.mjs';
import { canHoldVelocity, velocityAim } from './yard-velocity.mjs';

const orbit = options => createFlight(starter('tug'),{site:'orbit',...options});
const facing = f => new Vector3(...worldDirection(f,[0,0,-1])).dot(new Vector3(...f.velocity).normalize());

test('a half turn and a switch back use the wheels, keeping a circular coast available once settled', () => {
  const f = orbit(), fuel = {...f.fuelKg};
  let input;
  const pilot = pilotControls(f,data => { input=data; stepFlight(f,input); });
  pilot.advance(0);
  let ms = 0;
  for (const mode of ['retrograde','prograde']) {
    const before = facing(f);
    pilot.toggleVelocityHold(mode);
    assert.equal(facing(f),before);
    pilot.advance(ms+=10);
    assert.ok(Math.abs(before-facing(f))<.001);
    assert.ok(!canCoast(f,input));
    for (let i=0;i<80 && !canCoast(f,input);i++) pilot.advance(ms+=100);
    assert.equal(pilot.velocityHold,mode);
    assert.ok(facing(f)*(mode==='prograde' ? 1 : -1)>.99996);
    assert.ok(canCoast(f,input));
    stepFlight(f,input,1);
    assert.equal(f.readings.thrustN+f.readings.rcsN,0);
  }
  assert.deepEqual(f.fuelKg,fuel);
  pilot.toggleVelocityHold('prograde');
  assert.equal(pilot.velocityHold,null);
});

test('the nose tracks a changing oblique descent during accelerated coast', () => {
  const f = orbit({velocity:[3000,-900,-5100]});
  const input = {velocityHold:'prograde'};
  f.quaternion = velocityAim(f,'prograde').align;
  const start = [...f.quaternion];
  for (let i=0;i<70;i++) stepFlight(f,input,1);
  assert.ok(f.velocity[1]<-1100 && facing(f)>.99999);
  assert.notDeepEqual(f.quaternion,start);
  assert.ok(!canCoast(f,{...input,throttle:.1}));
});

test('Black Swan can reverse its heading with the field off', () => {
  const f = createFlight(starter('blackSwan'),{site:'orbit'});
  const input = {velocityHold:'retrograde'};
  for (let i=0;i<2400 && !canCoast(f,input);i++) stepFlight(f,input);
  assert.ok(canCoast(f,input));
});

test('vertical tracking works through the pole and releases at a stop even across a warped step', () => {
  const f = orbit({velocity:[0,4,0]});
  f.quaternion = velocityAim(f,'prograde').align;
  for (const x of [-.001,0,.001]) {
    f.velocity[0] = x;
    assert.ok(velocityAim(f,'prograde').aligned);
  }
  const pilot = pilotControls(f,input => stepFlight(f,input,1));
  pilot.toggleVelocityHold('prograde');
  pilot.advance(0);
  pilot.advance(10);
  assert.ok(f.velocity[1]<-1);
  assert.equal(pilot.velocityHold,null);
});

test('steering, EVA and Assist release the hold, while translation and throttle stay independent', () => {
  const f = orbit();
  let input;
  const pilot = pilotControls(f,data => { input=data; });
  const aim = () => pilot.toggleVelocityHold('retrograde');
  pilot.advance(0);
  aim();
  pilot.press('KeyW','KeyW');
  assert.equal(pilot.velocityHold,null);
  pilot.toggleTranslation();
  aim();
  pilot.press(1,'KeyW');
  pilot.setThrottle(.2);
  pilot.advance(20);
  assert.equal(input.velocityHold,'retrograde');
  assert.deepEqual([input.forward,input.throttle],[1,.2]);
  pilot.press(2,'KeyE');
  assert.equal(pilot.velocityHold,null);
  pilot.release(2);
  aim();
  assert.equal(pilot.velocityHold,'retrograde');
  pilot.assist = false;
  assert.equal(pilot.velocityHold,null);
  aim();
  assert.equal(pilot.velocityHold,null);
  pilot.assist = true;
  aim();
  startEVA(f);
  pilot.clear();
  assert.equal(pilot.velocityHold,null);
  assert.ok(!canHoldVelocity(f));
});

test('a hold can start immediately after steering is released, even during stick centring', () => {
  let input;
  const pilot = pilotControls(orbit(),data => { input=data; });
  pilot.advance(0);
  pilot.press(1,'KeyA');
  pilot.advance(100);
  pilot.toggleVelocityHold('prograde');
  assert.equal(pilot.velocityHold,null);
  pilot.release(1);
  pilot.toggleVelocityHold('prograde');
  pilot.advance(110);
  assert.deepEqual([input.velocityHold,input.roll],['prograde',0]);
  pilot.press(2,'KeyQ');
  pilot.release(2);
  pilot.toggleVelocityHold('retrograde');
  pilot.advance(120);
  assert.deepEqual([input.velocityHold,input.yaw],['retrograde',0]);
});

test('holds require a moving, airborne Earth test flight', () => {
  const f = orbit();
  for (const changes of [{site:undefined},{ion:{}},{grounded:true},{result:'Landed'},{velocity:[0,.49,0]}]) {
    const pilot = pilotControls({...f,...changes},() => {});
    pilot.toggleVelocityHold('prograde');
    assert.equal(pilot.velocityHold,null);
  }
  const pilot = pilotControls(f,() => {});
  pilot.toggleVelocityHold('prograde');
  f.velocity = [0,0,0];
  pilot.advance(0);
  pilot.advance(10);
  assert.equal(pilot.velocityHold,null);
});
