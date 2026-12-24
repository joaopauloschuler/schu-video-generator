import assert from 'node:assert/strict';
import test from 'node:test';
import { LIMITS, newFlight, telemetry } from './flight.mjs';
import { guidance, reading } from './guidance.mjs';

function hint(changes, braking = false) {
  const flight = { ...newFlight(), ...changes };
  return guidance(flight, telemetry(flight), braking);
}

test('approaching an axis warns before its stopping point crosses center', () => {
  // At 1.5 m/s the craft needs 0.75 m to brake. The other axis is still off target.
  assert.match(hint({ x: -2, vx: 1.5 }), /^Move right/);
  assert.match(hint({ x: -1.2, vx: 1.5 }), /^Prepare to brake/);
  assert.match(hint({ x: -0.75, vx: 1.5 }), /^Brake now/);
  assert.match(hint({ y: 1.2, vy: -1.5 }), /^Prepare to brake/);
  assert.match(hint({ y: 0.7, vy: -1.5 }), /^Brake now/);
  assert.match(hint({ x: -0.7, vx: -1.5 }), /^Move right/);
});

test('diagonal braking cues depend on total drift, even when each component is below the limit', () => {
  const approach = { x: -0.04, y: -1.5, vx: 0.125, vy: 0.125 };
  assert.match(hint(approach), /^Prepare to brake/);
  assert.match(hint({ ...approach, x: -0.004 }), /^Brake now/);
  assert.match(hint({ ...approach, vy: 0 }), /^Move up/);
});

test('urgent axial braking, active brakes, and a stop on target take priority', () => {
  const approach = { x: -0.5, vx: 1.5 };
  assert.match(hint({ ...approach, range: 1, closing: 2 }, true), /^Brake now · Hold Space/);
  assert.match(hint(approach, true), /^Braking on all axes/);
  assert.match(hint({ ...approach, y: 0 }), /stop over the port/);
  assert.match(hint({}, true), /^Holding position/);
});

test('capture cues use the same inclusive limits as contact and check the coasting path', () => {
  const exact = { x: LIMITS.offset + Number.EPSILON, y: 0, closing: LIMITS.closing + Number.EPSILON };
  assert.match(hint(exact), /^Ready for capture/);
  assert.match(hint({ ...exact, x: 0, vx: LIMITS.drift + Number.EPSILON, range: 0.1 }), /^Ready for capture/);
  assert.match(hint({ ...exact, x: 0, vx: 0.1 }), /^Drifting off target/);
  assert.match(hint({ ...exact, closing: 0.501 }), /^Slow to/);
});

test('small violations stay visible on the HUD and in the debrief', () => {
  for (const limit of Object.values(LIMITS)) {
    const text = limit.toFixed(2);
    assert.deepEqual(reading(limit + Number.EPSILON, limit), { text, exceeded: false });
    assert.deepEqual(reading(limit + 0.001, limit), { text: '>' + text, exceeded: true });
    assert.deepEqual(reading(limit + 0.01, limit), { text: (limit + 0.01).toFixed(2), exceeded: true });
  }
});
