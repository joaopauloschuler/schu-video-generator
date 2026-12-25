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
  assert.equal(input.retrySeconds(), 0);
  assert.equal(input.retry(), false);
  assert.equal(flight.result, 'Docked');
});

test('retry restores the flight three simulated seconds back and waits for new input', () => {
  const flight = { ...newFlight(), vx: 0.15, vy: -0.2 };
  const input = flightInput(flight);
  input.press(1, 'KeyQ', 0);
  for (let now = 200; now <= 2000; now += 200) input.advance(now);
  input.pause(2000);
  assert.equal(input.retry(), false);
  input.resume(12000);
  input.press('KeyQ', 'KeyQ', 12000);
  for (let now = 12200; now <= 16600; now += 200) input.advance(now);
  assert.equal(flight.result, 'Out of range');
  const elapsed = flight.elapsed - input.retrySeconds();
  assert.ok(Math.abs(input.retrySeconds() - 3) < 0.11);
  input.pause(16600);
  assert.ok(input.retry());
  near(flight.elapsed, elapsed);
  near(flight.range, 20 + elapsed ** 2);
  near(flight.closing, -2 * elapsed);
  near(flight.x, -3 + 0.15 * elapsed);
  near(flight.y, -1.5 - 0.2 * elapsed);
  assert.equal(flight.vx, 0.15);
  assert.equal(flight.vy, -0.2);
  assert.equal(flight.result, null);
  assert.equal(input.held('KeyQ'), false);
  assert.equal(input.release('KeyQ', 17000), false);
  input.pause(18000);
  input.resume(19000);
  assert.ok(input.waitingForRetry);
  assert.equal(input.running, false);
  assert.equal(input.advance(20000), false);
  near(flight.elapsed, elapsed);

  // Reverse the previous trajectory. A second retry must follow this new approach.
  input.press(1, 'KeyE', 21000);
  assert.equal(input.waitingForRetry, false);
  input.advance(21001);
  near(flight.elapsed, elapsed);
  for (let now = 21200; now <= 32000; now += 200) input.advance(now);
  assert.equal(flight.result, 'Missed port');
  const impact = flight.elapsed;
  assert.ok(input.retry());
  assert.ok(Math.abs(impact - flight.elapsed - 3) < 0.11);
  near(flight.closing, 2 * (flight.elapsed - 2 * elapsed));
  assert.ok(flight.closing > 0);
});

test('a short failed attempt rewinds to its start without reviving a pulse or pointer', () => {
  const start = { ...newFlight(), range: 0.000004 };
  const flight = { ...start };
  const input = flightInput(flight);
  for (const now of [0, 1000]) {
    input.press(null, 'KeyE', now);
    input.press(1, 'KeyD', now);
    input.pause(now + 4);
    assert.equal(flight.result, 'Missed port');
    near(input.retrySeconds(), 0.002);
    assert.ok(input.retry());
    assert.deepEqual(flight, start);
    assert.equal(input.held('KeyE') || input.held('KeyD'), false);
    assert.equal(input.release(1, now + 5), false);
    assert.equal(input.retry(), false);
  }
});

test('flight recorder captures taps and untimed activations between samples, then coasting', () => {
  for (const source of [null, 1]) {
    const flight = { ...newFlight(), x: 0, y: 0, range: 0.06, closing: 0.4 };
    const input = flightInput(flight);
    input.press(source, 'KeyE', 0);
    if (source !== null) input.release(source, 2);
    input.advance(200);
    const review = input.review();
    review.seek(1);
    near(review.frame.flight.elapsed, source === null ? STEP : 0.002);
    assert.deepEqual(review.frame.commands, ['KeyE']);
    review.seek(2);
    assert.ok(review.frame.flight.elapsed < 0.1);
    assert.deepEqual(review.frame.commands, []);
    near(review.frame.flight.closing, flight.closing);
  }
});

test('flight recorder preserves sub-tick contact but discards live controls on takeover', () => {
  const start = { ...newFlight(), x: 0, y: 0, range: 0.000004 };
  const flight = { ...start };
  const input = flightInput(flight);
  input.press(null, 'KeyE', 0);
  input.press(1, 'KeyD', 0);
  input.pause(4);
  const review = input.review();
  assert.equal(review.last, 1);
  near(review.duration, 0.002);
  review.seek(review.last);
  assert.equal(review.frame.flight.result, 'Docked');
  assert.deepEqual(review.frame.commands, ['KeyD', 'KeyE']);
  assert.equal(input.takeOver(review.index), false);
  assert.ok(input.takeOver(0));
  assert.equal(input.release(1, 200), false);
  assert.equal(input.held('KeyE') || input.held('KeyD'), false);
  assert.equal(input.advance(1000), false);
  assert.deepEqual(flight, start);
});
