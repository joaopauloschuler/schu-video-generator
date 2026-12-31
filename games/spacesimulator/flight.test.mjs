import assert from 'node:assert/strict';
import test from 'node:test';
import { LIMITS, STEP, activeGate, brakeForecast, brakeProjection, coastOffset, dockingResult, newFlight, step, stopPoint, telemetry } from './flight.mjs';

function fly(flight, seconds, controls) {
  for (let i = 0; i < Math.round(seconds / STEP); i++) step(flight, controls);
}

function near(value, expected, tolerance = 1e-8) {
  assert.ok(Math.abs(value - expected) < tolerance, `${value} differs from ${expected}`);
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

test('balanced thrust settles each axis without erasing slow coast or impact speeds', () => {
  const flight = newFlight();
  fly(flight, 3 * STEP, { right: 1, up: -1, forward: 1 });
  fly(flight, 3 * STEP, { right: -1, up: 1, forward: -1 });
  assert.deepEqual([flight.vx, flight.vy, flight.closing], [0, 0, 0]);

  const slow = { ...newFlight(), vx: 1e-12, vy: -1e-12, closing: 1e-12 };
  step(slow);
  assert.deepEqual([slow.vx, slow.vy, slow.closing], [1e-12, -1e-12, 1e-12]);
  const touch = { ...newFlight(), x: 0, y: 0, range: STEP / 4, closing: 0.5, vx: 0.75 * STEP + 1e-12 };
  step(touch, { right: -1 });
  assert.equal(touch.result, 'Docked');
  assert.ok(touch.vx > 0 && touch.vx < 2e-12);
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

test('braking stops short of the port when the predicted stop falls inside the tick', () => {
  const flight = { ...newFlight(), x: 0, y: 0, vx: 0.003, vy: -0.009, closing: 0.008, range: 0.000018 };
  const stop = stopPoint(flight);
  step(flight, { brake: true });
  assert.equal(flight.result, null);
  near(flight.x, stop.x);
  near(flight.y, stop.y);
  near(flight.range, 0.000002);
  near(flight.range, stop.range);
  assert.deepEqual([flight.vx, flight.vy, flight.closing], [0, 0, 0]);
});

test('contact during braking freezes each axis at the time of impact', () => {
  const flight = { ...newFlight(), x: 0, y: 0, vx: 0.003, vy: -0.009, closing: 0.008, range: 0.000015 };
  step(flight, { brake: true });
  assert.equal(flight.result, 'Docked');
  // The x axis stops at 2 ms. The y and closing axes are still slowing at 3 ms.
  near(flight.elapsed, 0.003);
  near(flight.x, 0.000003);
  near(flight.vx, 0);
  near(flight.y, -0.00002025);
  near(flight.vy, -0.0045);
  near(flight.closing, 0.002);
});

test('brake projection agrees with repeated steps at first contact', () => {
  for (const [changes, result] of [
    // A tangent after both lateral axes stop, then a crossing at all three limits.
    [{ range: 1, closing: 2, vx: 0.9, vy: -0.2 }, 'Docked'],
    [{ range: 0.1875, x: 0.265625, vx: 0.525 }, 'Docked'],
    // One axis stops before contact, or two small residual speeds combine.
    [{ range: 0.000015, closing: 0.008, vx: 0.003, vy: -0.009 }, 'Docked'],
    [{ range: 0.21, vx: 0.09, vy: -0.61 }, 'Excess drift'],
    [{ range: 0.21, vx: 0.56, vy: -0.56 }, 'Excess drift'],
    // Closing speed takes priority over drift, and offset takes priority over both.
    [{ range: 0.16, vx: 0.8 }, 'Hard contact'],
    [{ range: 0.16, x: 0.3, vx: 0.8 }, 'Missed port'],
  ]) {
    const start = Object.freeze({ ...newFlight(), x: 0, y: 0, closing: 1, elapsed: 12, ...changes });
    const prediction = brakeProjection(start);
    const actual = { ...start };
    fly(actual, 1, { brake: true });
    assert.equal(actual.result, result);
    assert.equal(prediction.result, actual.result);
    near(prediction.seconds, actual.elapsed - start.elapsed);
    for (const [name, value] of Object.entries(telemetry(actual))) near(prediction[name], value);
  }
});

test('brake projection rejects a transient practice exit before contact', () => {
  const start = Object.freeze({ ...newFlight(), x: 11, y: 10.1833, vx: 2, vy: -2.25, range: 4, closing: 4 });
  const stop = stopPoint(start);
  assert.ok(Math.hypot(stop.x, stop.y) < 15);
  assert.equal(brakeProjection(start), null);
  const forecast = brakeForecast(start);
  const actual = { ...start };
  fly(actual, 2, { brake: true });
  assert.equal(actual.result, 'Out of range');
  assert.equal(forecast.result, actual.result);
  near(forecast.seconds, actual.elapsed);
});

test('brake projection gives no contact when stopping short, holding or reversing', () => {
  for (const closing of [1, 0, -1]) {
    const flight = { ...newFlight(), range: 0.25 + 1e-9, closing };
    assert.equal(brakeProjection(flight), null);
    fly(flight, 1, { brake: true });
    assert.equal(flight.result, null);
    assert.equal(flight.closing, 0);
    assert.ok(flight.range > 0);
  }
});

for (const [range, closing] of [[0.25, 1], [1, 2], [49, 14], [56.25, 15]]) {
  test(`a stop exactly at the port from ${range} m registers a zero-speed touch`, () => {
    for (const controls of [{ brake: true }, { forward: -1 }]) {
      const flight = { ...newFlight(), x: 0, y: 0, range, closing };
      const stopTime = closing / 2;
      fly(flight, stopTime - STEP, controls);
      assert.equal(flight.result, null);
      const before = flight.elapsed;
      step(flight, controls);
      assert.equal(flight.result, 'Docked');
      assert.equal(flight.closing, 0);
      assert.equal(flight.range, 0);
      assert.ok(flight.elapsed <= before + STEP);
      near(flight.elapsed, stopTime);
    }
  });
}

test('a small real difference in stopping distance still separates misses from crossings', () => {
  const start = { ...newFlight(), x: 0, y: 0, closing: 1 };
  const gap = 1e-9;
  const short = { ...start, range: 0.25 + gap };
  fly(short, 0.5, { brake: true });
  assert.equal(short.result, null);
  assert.ok(short.range > 0);
  const crossing = { ...start, range: 0.25 - gap };
  fly(crossing, 0.5, { forward: -1 });
  assert.equal(crossing.result, 'Docked');
  near(crossing.closing, 2 * Math.sqrt(gap));
  near(crossing.elapsed, 0.5 - Math.sqrt(gap));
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

test('reverse thrust cannot undo a crossing or a touch earlier in the tick', () => {
  for (const [range, elapsed, closing] of [[0.000012, 0.002, 0.004], [0.000016, 0.004, 0]]) {
    const flight = { ...newFlight(), x: 0, y: 0, closing: 0.008, range };
    step(flight, { forward: -1, right: 1 });
    assert.equal(flight.result, 'Docked');
    assert.equal(flight.range, 0);
    near(flight.elapsed, elapsed);
    near(flight.closing, closing);
    near(flight.vx, 1.5 * elapsed);
  }
});

test('reverse thrust continues past zero speed when the craft turns short of the port', () => {
  const flight = { ...newFlight(), x: 0, y: 0, closing: 0.008, range: 0.000018 };
  step(flight, { forward: -1 });
  assert.equal(flight.result, null);
  near(flight.elapsed, STEP);
  near(flight.closing, 0.008 - 2 * STEP);
  near(flight.range, 0.000018 - 0.008 * STEP + STEP ** 2);
});

test('gate clearance ignores port checks and Shipyard preserves contact priority', () => {
  const gate = { radius: 2 };
  const fast = { offset: 2, closing: 2, drift: 1 };
  const away = { eva: true, misaligned: true };
  assert.equal(dockingResult(gate, fast, away), null);
  assert.equal(dockingResult(gate, { ...fast, offset: 2.1 }, away), 'Missed gate');
  assert.equal(dockingResult(null, fast, away), 'Missed port');
  assert.equal(dockingResult(null, { ...fast, offset: 0 }, away), 'Uncrewed contact');
  assert.equal(dockingResult(null, { ...fast, offset: 0 }, { misaligned: true }), 'Hard contact');
  assert.equal(dockingResult(null, LIMITS, { misaligned: true }), 'Misaligned port');
  assert.equal(dockingResult(null, LIMITS), 'Docked');
});

test('inclusive docking limits tolerate roundoff but reject real excess', () => {
  for (const [axis, limit, failure] of [
    ['x', LIMITS.offset, 'Missed port'],
    ['vx', LIMITS.drift, 'Excess drift'],
    ['closing', LIMITS.closing, 'Hard contact'],
  ]) {
    for (const [delta, result] of [[Number.EPSILON, 'Docked'], [1e-7, failure]]) {
      const flight = { ...newFlight(), x: 0, y: 0, range: 0.001, closing: 0.4, [axis]: limit + delta };
      step(flight);
      assert.equal(flight.result, result);
    }
  }
});

test('only an earlier practice exit preempts contact within a partial tick', () => {
  // Coast radially along a 3:4 diagonal, reaching the practice circle at 2 ms.
  const start = { ...newFlight(), x: 9 - 0.0012, y: 12 - 0.0016, vx: 0.6, vy: 0.8, closing: 1 };
  for (const range of [0.001, 0.002, 0.003]) {
    const flight = { ...start, range };
    step(flight, {}, 0.004);
    const time = Math.min(range, 0.002);
    assert.equal(flight.result, range > 0.002 ? 'Out of range' : 'Missed port');
    near(flight.elapsed, time);
    near(flight.range, range - time);
    near(flight.x, start.x + start.vx * time);
    near(flight.y, start.y + start.vy * time);
  }
});

test('thrust cannot undo an exit by returning inside the boundary within one tick', () => {
  // Each path is outside between 2 and 6 ms. The lateral path reaches the port at 7 ms.
  const lateral = { ...newFlight(), x: 15 - 0.000009, y: 0, vx: 0.006, range: 0.007, closing: 1 };
  step(lateral, { right: -1 });
  assert.equal(lateral.result, 'Out of range');
  // At a few mm/s, the inclusive boundary tolerance takes tens of nanoseconds to cross.
  near(lateral.elapsed, 0.002, 1e-7);
  near(lateral.vx, 0.003, 1e-7);
  near(lateral.range, 0.005, 1e-7);

  const reverse = { ...newFlight(), range: 60 - 0.000012, closing: -0.008 };
  step(reverse, { forward: 1 });
  assert.equal(reverse.result, 'Out of range');
  near(reverse.elapsed, 0.002, 1e-7);
  near(reverse.closing, -0.004, 1e-7);
});

test('a tangent at the practice boundary does not preempt later contact', () => {
  const flight = { ...newFlight(), x: 15 - 0.000012, y: 0, vx: 0.006, range: 0.007, closing: 1 };
  step(flight, { right: -1 });
  assert.equal(flight.result, 'Missed port');
  near(flight.elapsed, 0.007);
});

test('braking can hold both practice limits after the axes stop mid-tick', () => {
  const flight = { ...newFlight(), x: 15 - 0.000003, y: 0, vx: 0.003,
    range: 60 - 0.000009, closing: -0.006 };
  step(flight, { brake: true });
  assert.equal(flight.result, null);
  assert.equal(flight.elapsed, STEP);
  near(flight.x, 15);
  near(flight.range, 60);
  assert.equal(flight.vx, 0);
  assert.equal(flight.closing, 0);
});

test('departing the practice area ends the attempt, reset starts clean', () => {
  const edge = { ...newFlight(), x: 9, y: 12, range: 60 };
  step(edge);
  assert.equal(edge.result, null);
  for (const motion of [{ vx: 0.01 }, { closing: -0.01 }]) {
    const outside = { ...edge, ...motion };
    step(outside);
    assert.equal(outside.result, 'Out of range');
  }
  const flight = newFlight();
  fly(flight, 7, { forward: -1 });
  assert.equal(flight.result, 'Out of range');
  assert.equal(newFlight().result, null);
});

test('the exact inbound crossing decides a gate miss or pass before the tick ends', () => {
  const gate = { x: 1, y: -2, range: 8, radius: 1 };
  const start = { ...newFlight(), gates: [gate], gateIndex: 0,
    range: 8.000012, closing: 0.008, x: 1.998, y: -2, vx: 1 };
  // Reverse thrust crosses at 2 ms and comes back through the same plane at 6 ms.
  const pass = { ...start };
  step(pass, { forward: -1 });
  assert.equal(pass.gateIndex, 1);
  assert.equal(pass.result, null);
  assert.ok(pass.range > gate.range);
  near(pass.elapsed, STEP);
  near(pass.x, start.x + STEP);
  near(pass.closing, start.closing - 2 * STEP);
  step(pass, { forward: -1 });
  assert.equal(pass.gateIndex, 1);

  const miss = { ...start, x: start.x + 0.000001 };
  step(miss, { forward: -1 }, 0.003);
  assert.equal(miss.result, 'Missed gate');
  assert.equal(activeGate(miss), gate);
  near(miss.elapsed, 0.002);
  near(miss.range, gate.range);
  near(miss.x, 2.000001);
  near(miss.closing, 0.004);
});

test('an earlier practice exit takes priority over a missed gate', () => {
  const flight = { ...newFlight(), x: 14.999, y: 0, vx: 1, range: 9.004, closing: 1,
    gates: [{ x: 0, y: 0, range: 9, radius: 2 }], gateIndex: 0 };
  step(flight);
  assert.equal(flight.result, 'Out of range');
  near(flight.elapsed, 0.001);
  assert.equal(flight.gateIndex, 0);
});

test('braking can clear a gate, then miss a later one without touching the port', () => {
  const gates = [{ x: 0, y: 0, range: 4, radius: 2 }, { x: 2, y: 0, range: 2, radius: 1 }];
  const start = Object.freeze({ ...newFlight(), x: 0, y: 0, range: 5, closing: 4, gateIndex: 0, gates });
  const forecast = brakeForecast(start);
  assert.equal(forecast.result, 'Missed gate');
  assert.equal(forecast.gateIndex, 1);
  near(forecast.offset, 2);
  near(forecast.seconds, 1);
  assert.equal(brakeProjection(start), null);
  const actual = { ...start };
  fly(actual, 2, { brake: true });
  assert.equal(actual.result, forecast.result);
  near(actual.elapsed, forecast.seconds);
  assert.equal(start.gateIndex, 0);
});
