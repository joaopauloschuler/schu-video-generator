import assert from 'node:assert/strict';
import test from 'node:test';
import { ORBIT_ALTITUDE, ROTATE, departure } from './departure.mjs';
import { STEP, newFlight, step } from './flight.mjs';
import { journeyFlight, validSnapshot } from './journey.mjs';
import { missionPilot } from './mission-pilot.mjs';
import { MISSIONS, missionFlight } from './missions.mjs';
import { CAPACITY, MARS_DOCK, EUROPA_DOCK } from './odyssey-flight.mjs';
import { pilotControls } from './yard-controls.mjs';
import { starter } from './yard-blueprint.mjs';

function controls(flight) {
  const pilot = missionPilot(flight);
  function hold(seconds, ...codes) {
    for (const code of codes) assert.ok(pilot.press(code, code), code);
    for (let i = 0; i < Math.round(seconds / STEP) && pilot.mode && !flight.result; i++) pilot.tick();
    for (const code of codes) pilot.release(code);
  }
  function until(done, limit = 40) {
    const end = flight.elapsed + limit;
    while (!done() && flight.elapsed < end && pilot.mode && !flight.result) pilot.tick();
    assert.ok(done(), JSON.stringify(flight));
  }
  return { pilot, hold, until };
}

test('Shipyard and mission clocks produce the same stick, translation and throttle samples', () => {
  for (const environment of ['air', 'orbit']) {
    const flight = environment === 'air' ? journeyFlight() : newFlight();
    const pilot = missionPilot(flight);
    let samples = 0;
    const yard = pilotControls({ environment, blueprint: starter('explorer') }, input => {
      assert.deepEqual(pilot.tick(), input);
      samples++;
    });
    yard.advance(0);
    for (const controller of [pilot, yard]) {
      controller.press(1, 'KeyS');
      controller.press('KeyA', 'KeyA');
      controller.press('Equal', 'Equal');
      controller.press(2, 'KeyE');
      controller.release(2);
      controller.press(null, 'KeyR');
    }
    yard.advance(100);
    assert.ok(pilot.active('KeyR') && !pilot.active('KeyE'));
    for (const controller of [pilot, yard]) {
      controller.toggleTranslation();
      controller.press(3, 'KeyW');
      controller.press(4, 'KeyD');
      controller.press('KeyQ', 'KeyQ');
    }
    yard.advance(200);
    assert.ok(!pilot.active('KeyR') && !pilot.active('KeyA') && !pilot.active('KeyS'));
    for (const controller of [pilot, yard]) {
      controller.cut();
      controller.assist = false;
      controller.toggleTranslation();
    }
    yard.advance(300);
    assert.equal(pilot.throttle, 0);
    assert.ok(!pilot.active('KeyW') && !pilot.active('KeyD') && pilot.active('KeyQ'));
    for (const controller of [pilot, yard]) {
      controller.setThrottle(.75);
      controller.press(5, 'KeyB');
    }
    yard.advance(400);
    assert.equal(pilot.throttle, 0);
    assert.equal(samples, 48);
  }
});

test('the throttle takes four seconds and cut forgets queued and held increases', () => {
  const flight = journeyFlight();
  const { hold, pilot } = controls(flight);
  hold(2, 'NumpadAdd');
  assert.ok(Math.abs(flight.throttle - .5) < 1e-10);
  hold(2, 'Equal');
  assert.ok(Math.abs(flight.throttle - 1) < 1e-10);
  hold(1, 'NumpadSubtract');
  assert.ok(Math.abs(flight.throttle - .75) < 1e-10);
  pilot.press(null, 'Equal');
  pilot.press(5, 'NumpadAdd');
  hold(.3, 'KeyX');
  assert.equal(flight.throttle, 0);
  assert.equal(pilot.release(5), false);
  pilot.setThrottle(.75);
  assert.equal(flight.throttle, .75);
  hold(.2, 'KeyB');
  assert.equal(flight.throttle, 0);
});

test('rudder steers the wheels. In flight bank, rudder and jets make independent corrections', () => {
  const flight = { ...newFlight(), ...departure(), speed: 40 };
  const { hold, pilot } = controls(flight);
  hold(.5, 'KeyD', 'KeyR');
  assert.equal(flight.altitude, 0);
  assert.equal(flight.crossTrack, 0);
  hold(.5, 'KeyQ');
  assert.ok(flight.crossTrack < 0 && pilot.pose.yaw < 0);
  assert.equal(flight.bank, 0);
  hold(.5, 'Space');
  Object.assign(flight, { stage: 'climb', altitude: 100, speed: 95, crossTrack: 0 });
  hold(.5, 'KeyD');
  assert.ok(flight.bank > 0 && flight.crossTrack > 0);
  assert.equal(pilot.pose.yaw, 0);
  hold(.5, 'Space');
  assert.equal(flight.bank, 0);
  const track = flight.crossTrack;
  hold(.5, 'KeyE');
  assert.ok(flight.crossTrack > track && pilot.pose.yaw > 0);
  hold(.5, 'Space');
  hold(.5, 'KeyR');
  assert.ok(flight.altitude > 100);
  assert.equal(flight.pitch, 0);
  hold(1.5, 'KeyF');
  assert.ok(flight.altitude < 100);
  hold(0, 'KeyZ');
  const speed = flight.speed;
  hold(.5, 'KeyW', 'KeyA');
  assert.ok(flight.speed > speed && pilot.pose.drift < 0);
  assert.equal(flight.pitch, 0);
  assert.equal(flight.bank, 0);
});

test('rotation is inertial without Assist. With Assist, Level realigns independently of braking', () => {
  const flight = newFlight();
  const { hold, pilot } = controls(flight);
  pilot.assist = false;
  hold(.4, 'KeyE', 'KeyS', 'KeyA');
  const turned = pilot.pose;
  assert.ok(turned.omega[0] > 0 && turned.omega[1] < 0 && turned.omega[2] > 0);
  hold(.6);
  assert.ok(pilot.pose.angle > turned.angle);
  assert.deepEqual(flight, { ...newFlight(), elapsed: flight.elapsed });
  pilot.assist = true;
  pilot.setThrottle(.6);
  hold(.2);
  assert.ok(flight.vx > 0 && flight.vy > 0 && flight.closing > 0);
  hold(.5, 'KeyB');
  assert.deepEqual([flight.vx, flight.vy, flight.closing], [0, 0, 0]);
  assert.ok(pilot.pose.angle > 8);
  pilot.setThrottle(.1);
  hold(1, 'Space');
  assert.equal(pilot.pose.angle, 0);
  assert.ok(flight.closing > 0 && pilot.throttle === .1);
});

test('record and restore keep the pose, settings and rates without transferring holds or adding save fields', () => {
  const flight = newFlight();
  const { hold, pilot } = controls(flight);
  hold(.7, 'KeyD');
  pilot.toggleTranslation();
  pilot.setThrottle(.5);
  pilot.press(1, 'KeyR');
  const saved = pilot.record();
  hold(.1);
  assert.ok(flight.vx > 0 && flight.vy > 0);
  pilot.restore(saved);
  assert.deepEqual(pilot.record(), saved);
  assert.deepEqual(pilot.commands(), []);
  assert.equal(pilot.release(1), false);
  assert.deepEqual(Object.keys(flight), Object.keys(newFlight()));
  Object.assign(flight, { x: 0, y: 0, vx: 0, vy: 0, range: .001, closing: .2 });
  pilot.cut();
  pilot.tick();
  assert.equal(flight.result, 'Misaligned port');
});

test('the recorder and capture check use attitude at the crossing inside a tick', () => {
  const flight = { ...newFlight(), x: 0, y: 0, range: .0002, closing: .2,
    gates: [{ range: .0001, x: 0, y: 0, radius: 1 }], gateIndex: 0 };
  const pilot = missionPilot(flight);
  const half = 8.3 * Math.PI / 360;
  pilot.restore({ ...pilot.record(), quaternion: [Math.sin(half), 0, 0, Math.cos(half)] });
  pilot.press(1, 'Space');
  let gateAngle;
  pilot.tick(STEP, () => { gateAngle = pilot.pose.angle; });
  const angleAt = seconds => 8.3 - .9 * seconds * 180 / Math.PI;
  assert.ok(Math.abs(gateAngle - angleAt(.0005)) < 1e-8);
  assert.ok(Math.abs(pilot.pose.angle - angleAt(.001)) < 1e-8);
  assert.equal(flight.result, 'Misaligned port');
});

test('a pilot launches, levels, crosses both gates and docks in a campaign with valid saves', () => {
  const flight = journeyFlight();
  const { pilot, hold, until } = controls(flight);
  pilot.press(1, 'Equal');
  until(() => flight.speed >= ROTATE);
  hold(1.1, 'KeyS');
  assert.equal(flight.stage, 'climb');
  until(() => flight.altitude >= ORBIT_ALTITUDE);
  assert.equal(flight.stage, 'insertion');
  hold(1.5, 'Space');
  assert.equal(flight.throttle, 1);
  until(() => flight.stage === 'orbit');
  assert.equal(pilot.throttle, 0);
  assert.equal(pilot.release(1), false);
  assert.equal(pilot.translate, false);
  assert.ok(validSnapshot(flight, journeyFlight(), CAPACITY));
  hold(0, 'KeyZ');
  hold(1, 'KeyD');
  hold(1, 'KeyR');
  hold(1, 'KeyB');
  hold(6, 'KeyW');
  hold(4.3);
  hold(5.8, 'KeyS');
  hold(1.2);
  assert.equal(flight.gateIndex, 2);
  assert.equal(flight.stage, 'service');
  assert.ok(validSnapshot(flight, journeyFlight(), CAPACITY));
  assert.equal(pilot.mode, null);
  assert.equal(pilot.translate, false);
  assert.equal(pilot.press(1, 'KeyE'), false);
});

test('lander and rescue approaches use the orbital stick and spend the correct reserves', () => {
  for (const start of [MARS_DOCK, EUROPA_DOCK, { stage: 'docking', goal: 'Rescued' }]) {
    const flight = { ...journeyFlight(), ...start, odyssey: !start.goal, gateIndex: 2, landerFuel: 100, oxygen: 80, fuel: 50 };
    const { hold, pilot } = controls(flight);
    hold(.5, 'KeyA');
    assert.ok(pilot.pose.angle > 0);
    assert.equal(flight.vx, 0);
    hold(.5, 'KeyR');
    assert.ok(flight.vx < 0 && flight.vy > 0);
    assert.ok(start.goal ? flight.fuel < 50 : flight.landerFuel < 100);
  }
});

test('undock, burn, bank, flare and brake on the return to Runway 36', () => {
  const flight = missionFlight(MISSIONS.find(m => m.id === 'return'));
  const { pilot, hold, until } = controls(flight);
  hold(0, 'KeyZ');
  hold(4.2, 'KeyS');
  assert.equal(flight.stage, 'burn');
  assert.equal(pilot.mode, null);
  for (let i = 0; i < 3 / STEP; i++) step(flight, { forward: 1 });
  step(flight);
  pilot.sync();
  assert.equal(pilot.mode, 'entry');
  for (const code of ['KeyR', 'KeyF', 'KeyZ', 'Equal']) assert.ok(!pilot.enabled(code));
  hold(.8);
  hold(8, 'KeyD');
  until(() => flight.stage === 'glide');
  pilot.press(1, 'KeyB');
  until(() => flight.speed <= 90);
  pilot.release(1);
  until(() => flight.altitude <= 12);
  hold(1, 'KeyS');
  until(() => flight.stage === 'rollout');
  hold(15, 'KeyB');
  assert.equal(flight.result, 'Landed');
});
