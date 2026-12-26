import test from 'node:test';
import assert from 'node:assert/strict';
import { starter } from './yard-blueprint.mjs';
import { STEP, createFlight, startEVA, stepFlight } from './yard-flight.mjs';
import { pilotControls } from './yard-controls.mjs';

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
  pilot.press('KeyQ','KeyQ');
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
  assert.ok(f.omega[2]>0);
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
