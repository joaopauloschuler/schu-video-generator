import test from 'node:test';
import assert from 'node:assert/strict';
import { starter } from './yard-blueprint.mjs';
import { STEP, createFlight, startEVA, stepFlight } from './yard-flight.mjs';
import { canTestGravity, pilotControls } from './yard-controls.mjs';
import { force, kW, reading } from './yard-ui.mjs';

test('gravity presets start in orbital test flights with a device', () => {
  const options = {trial:true}, flight = createFlight(starter('cirrus'),{field:0});
  assert.ok(canTestGravity({options,flight}));
  assert.ok(!canTestGravity({options:{},flight}));
  assert.ok(!canTestGravity({options,flight:createFlight(starter())}));
  assert.ok(!canTestGravity({options,flight:{...flight,environment:'air'}}));
  assert.ok(!canTestGravity({options,flight:{...flight,ion:{}}}));
});

test('the pilot can restore local gravity after reentry with a preset', () => {
  const options = {trial:true};
  const flight = createFlight(starter('blackSwan'),{site:'orbit', gravity:0, velocity:[0,-1000,0]});
  flight.position[1] = 100001;
  stepFlight(flight);
  assert.equal(flight.environment,'air');
  assert.ok(canTestGravity({options,flight}));
  delete flight.gravity;
  assert.ok(!canTestGravity({options,flight}));
});

test('field readings distinguish weak inputs and forces from zero', () => {
  assert.equal(reading(1e-6,2),'0.000001');
  assert.equal(force(.00107),'1.07 mN');
  assert.equal(force(0),'0 N');
  assert.equal(kW(.00001),'0.00001 kW');
  assert.equal(kW(0),'0 kW');
});

test('the flight clock carries fractions, caps a slow frame and stops inside a tick', () => {
  const f=createFlight(starter());
  let ticks=0;
  const pilot=pilotControls(f,() => {
    ticks++;
    if (ticks===18) pilot.clear();
  });
  pilot.advance(0);
  pilot.advance(4);
  assert.equal(ticks,0);
  pilot.advance(9);
  assert.equal(ticks,1);
  pilot.advance(3000);
  assert.equal(ticks,16);
  pilot.advance(3100);
  assert.equal(ticks,18);
  pilot.advance(8100);
  assert.equal(ticks,18);
  pilot.advance(8110);
  assert.equal(ticks,19);
});

test('independent taps, pointers and key holds drive the real editor blueprint', () => {
  const bp=starter();
  const f=createFlight(bp);
  const pilot=pilotControls(f,input => stepFlight(f,input));
  assert.equal(f.blueprint,bp);
  pilot.toggleTranslation();
  pilot.advance(0);
  pilot.press(1,'KeyW');
  pilot.press(2,'KeyD');
  pilot.release(2);
  pilot.advance(100);
  assert.ok(f.velocity[0]>0 && -f.velocity[2]>f.velocity[0]);
  pilot.release(1);
  pilot.press('KeyB','KeyB');
  pilot.setThrottle(.9);
  pilot.advance(220);
  assert.equal(pilot.throttle,0);
  assert.deepEqual(f.velocity,[0,0,0]);
  pilot.clear();
  pilot.toggleTranslation();
  pilot.press('KeyA','KeyA');
  pilot.press('Equal','Equal');
  pilot.advance(220);
  pilot.advance(320);
  assert.ok(f.omega[2]>0 && f.readings.thrustN>0);
  assert.equal(bp.parts.length,10);
});

test('cut cancels queued and held throttle increases without dropping steering', () => {
  const f=createFlight(starter());
  const pilot=pilotControls(f,input => stepFlight(f,input));
  pilot.advance(0);
  pilot.setThrottle(.7);
  pilot.press('KeyQ','KeyQ');
  pilot.press('Equal','Equal');
  pilot.cut();
  pilot.advance(100);
  assert.equal(pilot.throttle,0);
  assert.equal(f.readings.thrustN,0);
  assert.ok(f.omega[1]>0);
  pilot.release('Equal');
  pilot.press('Equal','Equal');
  pilot.advance(200);
  assert.ok(f.readings.thrustN>0);
});

test('release and reboard cannot transfer pressed controls from suit to ship', () => {
  const f=createFlight(starter());
  startEVA(f);
  const pilot=pilotControls(f,input => {
    assert.ok(!input.throttle);
    stepFlight(f,input);
    if (!f.eva) pilot.clear();
  });
  pilot.advance(0);
  pilot.setThrottle(.5);
  pilot.press(2,'KeyR');
  pilot.advance(100);
  assert.ok(f.eva.position[1]>f.eva.hatch[1]);
  pilot.press(3,'KeyT');
  pilot.advance(200);
  assert.equal(f.eva,null);
  assert.ok(!pilot.active('KeyR') && !pilot.active('KeyT'));
  assert.ok(f.elapsed<.2-STEP);
});

test('air trial trim holds the winged explorer in stable flight', () => {
  const f=createFlight(starter('explorer'),{environment:'air'});
  const pilot=pilotControls(f,input => stepFlight(f,input));
  pilot.setThrottle(.07);
  for (let t=0;t<=7000;t+=100) pilot.advance(t);
  assert.ok(Math.abs(f.position[1]-1200)<25, 'altitude '+f.position[1]);
  assert.ok(Math.hypot(...f.omega)<.01);
});

test('each flight key rotates one body axis without spending thruster fuel', () => {
  for (const [code,axis,sign] of [
    ['KeyW',0,-1],['KeyS',0,1],['KeyA',2,1],['KeyD',2,-1],['KeyQ',1,1],['KeyE',1,-1],
    ['ArrowUp',0,1],['ArrowDown',0,-1],['ArrowLeft',1,1],['ArrowRight',1,-1],
  ]) {
    const f = createFlight(starter());
    const pilot = pilotControls(f,input => stepFlight(f,input));
    pilot.advance(0);
    pilot.press(code,code);
    pilot.advance(100);
    assert.ok(f.omega[axis]*sign>0,code);
    assert.ok(f.omega.every((n,i) => i===axis || Math.abs(n)<1e-8),code);
    assert.equal(f.readings.rcsN,0);
    assert.deepEqual(f.velocity,[0,0,0]);
  }
});

test('simultaneous holds build independently and quick taps return to neutral', () => {
  const samples = [], pilot = pilotControls(createFlight(starter()),input => samples.push(input));
  pilot.advance(0);
  pilot.press(1,'KeyS');
  pilot.press(2,'KeyD');
  pilot.press(3,'KeyQ');
  pilot.release(3);
  pilot.advance(100);
  const last = () => samples.at(-1);
  assert.ok(samples[0].pitch>0 && samples[0].pitch<last().pitch);
  assert.ok(last().roll===last().pitch && last().yaw===0);
  const tap = Math.max(...samples.map(s => -s.yaw));
  assert.ok(tap>0 && tap<last().pitch);
  pilot.press(4,'KeyA');
  pilot.advance(200);
  assert.equal(last().roll,0);
  pilot.advance(300);
  assert.equal(last().pitch,.75);
  pilot.release(1);
  pilot.advance(400);
  assert.equal(last().pitch,0);
});

test('switching to docking rejects held steering and accepts fresh translation with arrows', () => {
  let input;
  const pilot = pilotControls(createFlight(starter()),data => { input=data; });
  pilot.advance(0);
  pilot.press('KeyW','KeyW');
  pilot.press('KeyB','KeyB');
  pilot.toggleTranslation();
  pilot.advance(10);
  assert.equal(input.forward,0);
  assert.ok(input.brake);
  pilot.release('KeyB');
  pilot.press(1,'KeyW');
  pilot.press(2,'KeyA');
  pilot.press(3,'KeyR');
  pilot.press(4,'ArrowRight');
  pilot.advance(50);
  assert.deepEqual([input.forward,input.right,input.up],[1,-1,1]);
  assert.ok(input.yaw>0 && input.pitch===0 && input.roll===0);
  pilot.toggleTranslation();
  pilot.advance(65);
  assert.equal(input.pitch,0);
  assert.equal(input.roll,0);
  assert.equal(input.forward,0);
});

test('Universe away from the helm and expedition readers retain their movement keys', () => {
  let input;
  const f = createFlight(starter());
  const step = data => { input=data; };
  const pilot = pilotControls(f,step);
  pilot.advance(0,false);
  for (const key of ['KeyW','KeyD','ArrowUp']) pilot.press(key,key);
  pilot.advance(10,false);
  assert.deepEqual([input.forward,input.right,input.pitch,input.roll],[1,1,.75,0]);
  const mission = pilotControls(f,step,{
    enabled:code => code==='KeyW', tap:() => false, read:held => ({up:held('KeyW')}),
  });
  mission.advance(0);
  mission.press(1,'KeyW');
  mission.advance(10);
  assert.deepEqual(input,{up:true});
});
