import assert from 'node:assert/strict';
import test from 'node:test';
import { missionCode, missionCommand } from './mission-keys.mjs';
import { flightInput } from './input.mjs';
import { newFlight } from './flight.mjs';
import { returnFlight } from './return.mjs';
import { departure, departureCue } from './departure.mjs';
import { odyssey } from './odyssey.mjs';
import { titanExploration } from './titan.mjs';
import { pilotControls } from './yard-controls.mjs';
import { starter } from './yard-blueprint.mjs';
import { startExpedition } from './yard-expedition.mjs';
import { expeditionCommands, expeditionPanel } from './yard-expedition-guidance.mjs';

test('the same keyboard and touch sequence launches, levels and docks in a campaign', () => {
  const { flight, input } = odyssey().start();
  assert.match(departureCue(flight).message, /Hold \+.*80 m\/s.*hold S/);
  assert.ok(!input.pressKey('KeyP', 'KeyP', 0));
  assert.ok(!input.running);
  let now = 0;
  function hold(ms, key, source = key) {
    if (key) assert.ok(input.pressKey(source, key, now), key);
    const end = now + ms;
    while (now < end) input.advance(now = Math.min(end, now + 200));
    if (key) input.release(source, now);
  }
  hold(5200, 'NumpadAdd');
  assert.ok(flight.speed >= 80);
  hold(1100, 'KeyS', 17);
  assert.equal(flight.stage, 'climb');
  assert.ok(Math.abs(flight.pitch - 30) < 1.5);
  while (flight.stage === 'climb' && now < 40000) hold(100);
  assert.equal(flight.stage, 'insertion');
  hold(1500, 'Space');
  while (flight.stage === 'insertion' && now < 60000) hold(100);
  assert.equal(flight.stage, 'orbit');
  assert.equal(flight.closing, 0);
  hold(0, 'KeyZ');
  hold(1000, 'KeyD');
  hold(1000, 'KeyR', 1);
  hold(1000, 'KeyB');
  hold(6000, 'KeyW');
  hold(4300);
  hold(5800, 'KeyS');
  hold(1200);
  assert.equal(flight.stage, 'service');
  hold(4000, 'KeyE');
  hold(0, 'Space');
  assert.equal(flight.stage, 'moonNode');
});

test('cutoff cancels both throttle sources and requires a fresh increase', () => {
  const flight = { ...newFlight(), ...departure() };
  const input = flightInput(flight);
  input.pressKey('NumpadAdd', 'NumpadAdd', 0);
  input.pressKey(1, 'Equal', 10);
  input.release(1, 50);
  input.advance(100);
  assert.ok(Math.abs(flight.throttle - .025) < 1e-9);
  input.pressKey(null, 'KeyX', 100);
  input.advance(200);
  assert.equal(flight.throttle, 0);
  assert.ok(!input.pilot.active('Equal'));
  input.pressKey(1, 'Equal', 200);
  input.release(1, 300);
  input.pressKey(2, 'NumpadSubtract', 300);
  input.release(2, 350);
  assert.ok(Math.abs(flight.throttle - .0125) < .001);
});

test('docking records physical controls, including the last sub-tick before contact', () => {
  const f = { ...newFlight(), x: 0, y: 0, range: 0.000004 };
  const input = flightInput(f);
  assert.ok(input.pressKey(null, 'KeyZ', 0));
  input.pressKey(null, 'KeyW', 0);
  input.pressKey(5, 'KeyF', 0);
  input.advance(10);
  assert.equal(f.result, 'Docked');
  const review = input.review();
  review.seek(review.last);
  assert.equal(review.frame.physical, true);
  assert.deepEqual(review.frame.commands, ['KeyW', 'KeyF']);
  assert.ok(review.frame.pilot.translate);
  assert.ok(f.vy < 0);
});

test('Titan board and Shipyard pilots both push W to descend and pull S to climb', () => {
  const { flight, input } = titanExploration().start();
  input.pressKey('KeyW', 'KeyW', 0);
  input.release('KeyW', 200);
  assert.ok(flight.climb < 0);
  const run = startExpedition(starter('explorer'), 'titan');
  const commands = expeditionCommands(run);
  const pilot = pilotControls(run.flight, sample => run.step(sample), commands);
  assert.match(expeditionPanel(run.flight).message, /W down/);
  pilot.advance(0);
  pilot.press(1, 'KeyW');
  pilot.advance(100);
  pilot.release(1);
  assert.ok(run.flight.climb < 0);
  pilot.press('KeyS', 'KeyS');
  pilot.advance(200);
  pilot.advance(300);
  assert.ok(run.flight.climb > 0);
  assert.ok(commands.enabled('Equal') && !commands.enabled('KeyE'));
});

test('special actions stay distinct from vertical thrust, braking and pitch', () => {
  for (const [stage, key, command] of [
    ['glide', 'KeyB', 'KeyQ'], ['glide', 'Space', 'Space'], ['rollout', 'KeyB', 'Space'],
    ['marsDescent', 'KeyR', 'KeyE'], ['europaDescent', 'KeyB', 'Space'], ['europaLanded', 'Space', 'Space'],
    ['subDive', 'KeyF', 'KeyQ'], ['subArm', 'KeyR', 'KeyE'], ['titanDive', 'Space', 'Space'],
    ['proximaDrive', 'KeyR', 'KeyW'], ['proximaDrive', 'Space', 'Space'], ['proximaStrip', 'Equal', 'KeyW'],
    ['proximaFlight', 'KeyS', 'KeyW'], ['roverOut', 'KeyW', 'KeyW'], ['storm', 'KeyW', 'KeyS'],
  ]) {
    assert.equal(missionCommand(stage, key), command, stage);
    assert.equal(missionCode(stage, command), key, stage);
  }
});

test('physical holds clear on Translate and pause, while power and settings survive pause', () => {
  const flight = newFlight();
  const input = flightInput(flight);
  input.pressKey('KeyE', 'KeyE', 0);
  input.release('KeyE', 200);
  const { pilot } = input;
  assert.ok(pilot.pose.yaw > 0);
  assert.equal(flight.closing, 0);
  input.pressKey(1, 'KeyS', 200);
  input.pressKey('KeyZ', 'KeyZ', 200);
  assert.equal(input.release(1, 200), false);
  input.toggleAssist(200);
  input.setThrottle(.6, 200);
  input.pressKey('KeyQ', 'KeyQ', 200);
  input.pause(300);
  assert.equal(input.pressKey(3, 'KeyB', 350), false);
  input.setThrottle(.3, 350);
  input.toggleAssist(350);
  assert.deepEqual(pilot.commands(), []);
  assert.equal(pilot.throttle, .6);
  assert.ok(pilot.translate && !pilot.assist);
  input.resume(1500);
  assert.equal(input.release('KeyQ', 1500), false);
  input.pressKey(3, 'KeyB', 1500);
  input.advance(1700);
  assert.equal(pilot.throttle, 0);
  assert.equal(flight.closing, 0);
});

test('takeover restores the recorded pilot, including rotation rates but no held commands', () => {
  const flight = { ...newFlight(), x: 0, y: 0, closing: .2, range: .21 };
  const input = flightInput(flight);
  input.toggleAssist(0);
  input.pressKey('KeyQ', 'KeyQ', 0);
  input.advance(200);
  input.pressKey(null, 'KeyZ', 400);
  input.setThrottle(.1, 400);
  const settings = input.pilot.pose;
  input.pressKey(null, 'KeyX', 400);
  input.release('KeyQ', 400);
  for (let now = 600; now <= 1200; now += 200) input.advance(now);
  assert.equal(flight.result, 'Misaligned port');
  const review = input.review();
  const actions = [];
  let atThrottle;
  for (let i = 0; i <= review.last; ++i) {
    review.seek(i);
    const { commands, pilot, action } = review.frame;
    if (action || commands.includes('KeyX') || commands.includes('KeyZ')) actions.push(action ?? commands.at(-1));
    if (action === 'Throttle') atThrottle = i;
    if (i === review.last) assert.deepEqual(pilot, input.pilot.pose);
  }
  assert.deepEqual(actions, ['Assist', 'KeyZ', 'Throttle', 'KeyX']);
  assert.ok(input.takeOver(atThrottle));
  assert.deepEqual(input.pilot.pose, settings);
  assert.deepEqual(input.pilot.commands(), []);
  assert.equal(input.running, false);
  assert.ok(input.pressKey(null, 'Space', 2000));
  input.advance(2100);
  assert.ok(input.pilot.pose.angle < settings.angle);
});

test('undocking releases the stick before the timed burn and entry rejects powered controls', () => {
  const flight = { ...newFlight(), ...returnFlight(), range: 15.99, closing: -.2 };
  const input = flightInput(flight);
  input.pressKey('KeyE', 'KeyE', 0);
  input.advance(100);
  assert.equal(flight.stage, 'burn');
  assert.equal(input.release('KeyE', 100), false);
  assert.equal(flight.burn, 0);
  assert.ok(input.pressKey(1, 'NumpadAdd', 100));
  for (let now = 200; now <= 3100; now += 100) input.advance(now);
  input.release(1, 3100);
  input.advance(3200);
  assert.equal(flight.stage, 'entry');
  assert.ok(Math.abs(flight.burn - 90) < .01);
  for (const code of ['Equal', 'Minus', 'KeyX', 'KeyZ', 'KeyR', 'KeyF']) {
    assert.equal(input.pressKey(code, code, 3200), false);
  }
  input.setThrottle(.9, 3200);
  assert.equal(input.pilot.throttle, 0);
  assert.ok(input.pressKey(1, 'KeyB', 3200));
  input.advance(3300);
  assert.ok(flight.airbrake);
});

test('a physical pilot taking over a scripted liftoff keeps current pitch and throttle', () => {
  const flight = { ...newFlight(), ...departure(), speed: 90, throttle: 1 };
  const input = flightInput(flight);
  input.press('KeyW', 'KeyW', 0);
  input.advance(250);
  assert.equal(flight.stage, 'climb');
  assert.ok(Math.abs(input.pilot.pose.pitch - flight.pitch) < 1e-8);
  assert.ok(input.pressKey(2, 'KeyQ', 250));
  assert.equal(input.release('KeyW', 250), false);
  assert.equal(input.pilot.throttle, 1);
});
