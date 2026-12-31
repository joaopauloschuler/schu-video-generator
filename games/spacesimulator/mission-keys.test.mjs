import assert from 'node:assert/strict';
import test from 'node:test';
import { missionCode, missionCommand, missionKey } from './mission-keys.mjs';
import { flightInput } from './input.mjs';
import { newFlight } from './flight.mjs';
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
  assert.ok(!input.pressKey('KeyE', 'KeyE', 0));
  assert.ok(!input.running);
  let now = 0;
  function hold(ms, key, source = key) {
    if (key) assert.ok(input.pressKey(source, key, now), key);
    const end = now + ms;
    while (now < end) input.advance(now = Math.min(end, now + 200));
    if (key) input.release(source, now);
  }
  hold(4500, 'NumpadAdd');
  assert.ok(flight.speed >= 80);
  hold(1000, 'KeyS', 17);
  assert.equal(flight.stage, 'climb');
  assert.ok(Math.abs(flight.pitch - 30) < 0.01);
  hold(18500);
  hold(1500, 'Space');
  hold(12500, 'Equal');
  assert.equal(flight.stage, 'orbit');
  assert.equal(flight.closing, 0);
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
  assert.ok(flight.throttle > .09);
  input.pressKey(null, 'KeyX', 100);
  input.advance(200);
  assert.equal(flight.throttle, 0);
  assert.ok(!input.held('KeyE'));
  input.pressKey(1, 'Equal', 200);
  input.release(1, 300);
  input.pressKey(2, 'NumpadSubtract', 300);
  input.release(2, 350);
  assert.ok(Math.abs(flight.throttle - .05) < .001);
});

test('docking retains logical recording codes and shows the corresponding physical keys', () => {
  const f = { ...newFlight(), x: 0, y: 0, range: 0.000004 };
  const input = flightInput(f);
  assert.ok(!input.pressKey(null, 'Space', 0));
  input.pressKey(null, 'KeyW', 0);
  input.pressKey(5, 'KeyF', 0);
  input.advance(10);
  assert.equal(f.result, 'Docked');
  const review = input.review();
  review.seek(review.last);
  assert.deepEqual(review.frame.commands, ['KeyS', 'KeyE']);
  assert.deepEqual(review.frame.commands.map(c => missionKey(review.frame.commandStage, c)), ['F', 'W']);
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
