import assert from 'node:assert/strict';
import test from 'node:test';
import { LIMITS, STEP, coastOffset, newFlight, step, stopPoint, telemetry } from './flight.mjs';

function fly(flight, seconds, controls) {
  for (let i = 0; i < Math.round(seconds / STEP); i++) step(flight, controls);
}

function near(value, expected) {
  assert.ok(Math.abs(value - expected) < 1e-8, `${value} differs from ${expected}`);
}

test('coasting preserves velocity until opposite thrust cancels it', () => {
  const flight = newFlight();
  fly(flight, 1, { forward: 1 });
  fly(flight, 3);
  near(flight.range, 13);
  near(flight.closing, 2);
  fly(flight, 1, { forward: -1 });
  near(flight.closing, 0);
  near(flight.range, 12);
});

test('drift below the limit can still carry the craft past the port', () => {
  const flight = { ...newFlight(), x: 0, y: 0, range: 20, vx: 0.1, closing: 0.4 };
  assert.ok(telemetry(flight).drift < LIMITS.drift);
  near(coastOffset(flight), 5);
  assert.ok(coastOffset(flight) > LIMITS.offset);
  assert.ok(coastOffset({ ...flight, range: 1 }) <= LIMITS.offset);
  near(coastOffset({ ...flight, y: -0.2, vx: 0, vy: 0.004 }), 0);
});

test('braking stops each axis independently without reversing it', () => {
  const flight = newFlight();
  fly(flight, 1, { right: 1, up: -1, forward: -1 });
  const stop = stopPoint(flight);
  fly(flight, 2, { brake: true });
  near(flight.range, stop.range);
  near(flight.x, stop.x);
  near(flight.y, stop.y);
  near(telemetry(flight).drift, 0);
  near(flight.closing, 0);
});

test('the starting position can be docked using only pilot commands', () => {
  const flight = newFlight();
  fly(flight, 1, { right: 1 });
  fly(flight, 1, { up: 1 });
  fly(flight, 1, { brake: true });
  fly(flight, 2, { forward: 1 });
  fly(flight, 2.9);
  fly(flight, 1.8, { forward: -1 });
  fly(flight, 2);
  assert.equal(flight.result, 'Docked');
  near(flight.closing, 0.4);
  near(flight.range, 0);
});

test('first contact uses speed and radial errors at the crossing', () => {
  const start = { ...newFlight(), x: 0, y: 0, closing: LIMITS.closing, range: STEP / 4 };
  for (const [overrides, result] of [
    [{ x: LIMITS.offset, vy: 0 }, 'Docked'],
    [{ x: 0.3, y: 0.3 }, 'Missed port'],
    [{ vx: 0.12, vy: 0.12 }, 'Excess drift'],
    [{ closing: 0.51 }, 'Hard contact'],
  ]) {
    const flight = { ...start, ...overrides };
    step(flight);
    assert.equal(flight.result, result);
    near(flight.elapsed, start.range / flight.closing);
    const atContact = { ...flight };
    step(flight, { forward: -1 });
    assert.deepEqual(flight, atContact);
  }
});

test('an accelerating approach uses the exact speed at contact', () => {
  const flight = { ...newFlight(), x: 0, y: 0, range: 0.001, closing: 0.49 };
  step(flight, { forward: 1 });
  assert.equal(flight.result, 'Docked');
  near(flight.closing, Math.sqrt(0.49 ** 2 + 0.004));
});

test('departing the practice area ends the attempt, reset starts clean', () => {
  const flight = newFlight();
  fly(flight, 7, { forward: -1 });
  assert.equal(flight.result, 'Out of range');
  assert.equal(newFlight().result, null);
});
