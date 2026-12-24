import assert from 'node:assert/strict';
import test from 'node:test';
import { STEP, newFlight } from './flight.mjs';
import { flightInput } from './input.mjs';

function near(value, expected) {
  assert.ok(Math.abs(value - expected) < 1e-10, `${value} differs from ${expected}`);
}

test('a 2 ms tap between frames adds exactly 0.004 m/s then coasts', () => {
  const flight = newFlight();
  const input = flightInput(flight);
  input.press('KeyE', 'KeyE', 100);
  input.release('KeyE', 102);
  near(flight.closing, 0.004);
  near(flight.range, 20 - 0.000004);
  near(flight.elapsed, 0.002);
  input.advance(109);
  near(flight.elapsed, 0.002);
  input.advance(112);
  near(flight.elapsed, 0.002 + STEP);
  near(flight.closing, 0.004);
});

test('each change applies the outstanding fraction under the previous controls', () => {
  const flight = newFlight();
  const input = flightInput(flight);
  input.press('KeyD', 'KeyD', 0);
  input.advance(12);
  near(flight.elapsed, STEP);
  input.press(1, 'KeyE', 14);
  input.press('Space', 'Space', 17);
  input.release('Space', 18);
  input.release(1, 19);
  near(flight.elapsed, 0.019);
  near(flight.closing, 0.006);
  near(flight.vx, 1.5 * 0.017);
});

test('releasing a pointer twice leaves the other holds intact', () => {
  const flight = newFlight();
  const input = flightInput(flight);
  input.press(1, 'KeyW', 1);
  input.press(2, 'KeyW', 2);
  input.press('KeyW', 'KeyW', 3);
  assert.equal(input.release(1, 4), true);
  assert.equal(input.release(1, 5), false);
  near(flight.elapsed, 0.003);
  input.release(2, 6);
  assert.ok(input.held('KeyW'));
  input.release('KeyW', 7);
  assert.ok(!input.held('KeyW'));
  near(flight.vy, 1.5 * 0.006);
});

test('untimed activation lasts one tick even if another key changes mid-pulse', () => {
  const flight = newFlight();
  const input = flightInput(flight);
  input.press(null, 'KeyE', 0);
  input.press('KeyD', 'KeyD', 2);
  input.release('KeyD', 20);
  near(flight.elapsed, 0.020);
  near(flight.closing, 2 * STEP);
  near(flight.vx, 1.5 * 0.018);
  assert.ok(!input.held('KeyE'));
});

test('pause finishes the last fraction, clears all inputs and excludes paused time', () => {
  const flight = newFlight();
  const input = flightInput(flight);
  input.press(1, 'KeyQ', 0);
  input.press(null, 'KeyA', 1);
  input.pause(3);
  assert.equal(input.running, false);
  input.advance(500);
  assert.ok(!input.held('KeyQ') && !input.held('KeyA'));
  assert.equal(input.press('KeyE', 'KeyE', 600), false);
  input.resume(1000);
  assert.equal(input.running, true);
  assert.equal(input.release(1, 1002), false);
  input.advance(1010);
  near(flight.elapsed, 0.003 + STEP);
  near(flight.closing, -0.006);
  near(flight.vx, -0.003);
});

test('contact in a partial interval ends the flight before the next press', () => {
  const flight = { ...newFlight(), x: 0, y: 0, range: 0.000004 };
  const input = flightInput(flight);
  input.press('KeyE', 'KeyE', 0);
  assert.equal(input.press(3, 'KeyQ', 4), false);
  assert.equal(flight.result, 'Docked');
  assert.ok(!input.held('KeyE') && !input.held('KeyQ'));
  near(flight.elapsed, 0.002);
  near(flight.closing, 0.004);
});
