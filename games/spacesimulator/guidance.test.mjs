import assert from 'node:assert/strict';
import test from 'node:test';
import { LIMITS, STEP, newFlight, step, telemetry } from './flight.mjs';
import { debrief, flightCue, guidance, pilotCue, reading } from './guidance.mjs';
import { MISSIONS, missionFlight } from './missions.mjs';
import { returnInstruments, returnResults } from './return-guidance.mjs';

function cue(changes, braking = false) {
  const flight = { ...newFlight(), ...changes };
  return flightCue(flight, telemetry(flight), braking);
}

function hint(changes, braking = false) {
  return cue(changes, braking).message;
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
  assert.match(hint({ ...approach, range: 1, closing: 2 }), /^Brake now · Hold B/);
  assert.deepEqual(cue({ ...approach, range: 1.1, closing: 2 }, true), { message: 'Braking on all axes' });
  assert.match(hint(approach, true), /^Braking on all axes/);
  assert.match(hint({ ...approach, y: 0 }), /stop over the port/);
  assert.match(hint({}, true), /^Holding position/);
});

test('held brakes replace the axial warning with a countdown to a safe touch', () => {
  const flight = { ...newFlight(), x: 0, y: 0, range: 1, closing: 2 };
  const safe = { message: 'Braking · Docking predicted', warning: false };
  assert.deepEqual(cue(flight, true), { ...safe, contactTime: 'ETA 1.0 s' });
  for (let i = 0; i < 0.5 / STEP; i++) step(flight, { brake: true });
  assert.deepEqual(cue(flight, true), { ...safe, contactTime: 'ETA 0.5 s' });
  assert.match(hint(flight), /^Brake now · Hold B/);
  for (let i = 0; i < 0.5 / STEP; i++) step(flight, { brake: true });
  assert.equal(flight.result, 'Docked');
  assert.deepEqual(cue(flight, true), { message: '' });
});

test('held brakes highlight each predicted contact failure and show its ETA', () => {
  const approach = { x: 0, y: 0, range: 0.16, closing: 1, vx: 0.8 };
  for (const [changes, result, contactTime] of [
    [{ x: 0.3 }, 'Missed port', 'ETA 0.2 s'],
    [{}, 'Hard contact', 'ETA 0.2 s'],
    [{ range: 0.21 }, 'Excess drift', 'ETA 0.3 s'],
  ]) {
    assert.deepEqual(cue({ ...approach, ...changes }, true), {
      message: `Braking · ${result} predicted`, warning: true, contactTime,
    });
  }
});

test('held brakes show contact only if the practice boundary does not end the flight first', () => {
  const edge = { ...newFlight(), x: 14.99, y: 0, vx: 1, closing: 1 };
  for (const [range, result, eta] of [
    [0.16, 'Out of range', 'Exit <0.1 s'],
    // Both events fall within the second tick. Their order depends on the range.
    [0.012, 'Out of range', 'Exit <0.1 s'],
    [0.009, 'Missed port', 'ETA <0.1 s'],
  ]) {
    const flight = { ...edge, range };
    assert.equal(cue(flight, true).contactTime, eta);
    step(flight, { brake: true });
    step(flight, { brake: true });
    assert.equal(flight.result, result);
    if (result === 'Out of range') {
      assert.ok(flight.range > 0);
      assert.deepEqual(debrief(flight).checks.offset, { text: '>15.00', limit: '15.00', exceeded: true });
    }
  }
});

test('held brakes count down a practice exit even when reversing or drifting sideways', () => {
  const flight = { ...newFlight(), range: 59.25, closing: -2 };
  const warning = { message: 'Braking · Leaving practice area', warning: true };
  assert.deepEqual(cue(flight, true), { ...warning, contactTime: 'Exit 0.5 s' });
  for (let i = 0; i < 0.3 / STEP; i++) step(flight, { brake: true });
  assert.deepEqual(cue(flight, true), { ...warning, contactTime: 'Exit 0.2 s' });
  const tangent = { x: 14.999, y: 0, vx: 0, vy: 1 };
  assert.match(hint(tangent), /^Brake now.*practice area/);
  assert.deepEqual(cue(tangent, true), { ...warning, contactTime: 'Exit 0.2 s' });
});

test('capture cues use the same inclusive limits as contact and check the coasting path', () => {
  const exact = { x: LIMITS.offset + Number.EPSILON, y: 0, closing: LIMITS.closing + Number.EPSILON };
  assert.match(hint(exact), /^Ready for capture/);
  assert.match(hint({ ...exact, x: 0, vx: LIMITS.drift + Number.EPSILON, range: 0.1 }), /^Ready for capture/);
  assert.match(hint({ ...exact, x: 0, vx: 0.1 }), /^Drifting off target/);
  assert.match(hint({ ...exact, closing: 0.501 }), /^Slow to/);
});

test('equal forward and reverse pulses clear the capture cue and ETA', () => {
  const flight = { ...newFlight(), x: 0, y: 0 };
  for (const forward of [1, 1, 1, -1, -1, -1]) step(flight, { forward });
  assert.match(hint(flight), /^Aligned/);
  assert.equal(cue(flight).contactTime, undefined);
});

test('slow diagonal drift warns at half a second and counts down outside the live message', () => {
  const flight = { ...newFlight(), x: -0.18, y: 0.24, vx: -0.06, vy: 0.08 };
  const warning = { message: 'Brake now · Losing alignment', warning: true };
  assert.deepEqual(cue(flight), { ...warning, contactTime: 'Exit 0.5 s' });
  for (let i = 0; i < 0.1 / STEP; i++) step(flight);
  assert.deepEqual(cue(flight), { ...warning, contactTime: 'Exit 0.4 s' });
  for (let i = 0; i < 0.3 / STEP; i++) step(flight);
  assert.deepEqual(cue(flight), { ...warning, contactTime: 'Exit 0.1 s' });
  for (let i = 0; i < 0.1 / STEP; i++) step(flight);
  assert.deepEqual(cue(flight), { ...warning, contactTime: 'Exit <0.1 s' });
  step(flight);
  assert.deepEqual(cue(flight), { message: 'Move down to center the diamond' });
});

test('outward drift calls for braking before approach, turns urgent and clears after braking', () => {
  const flight = { ...newFlight(), x: 0.25, y: 0, vx: 0.125 };
  const advice = { message: 'Brake to cancel drift before approach', contactTime: 'Exit 0.8 s' };
  assert.deepEqual(cue(flight), advice);
  assert.deepEqual(cue({ ...flight, closing: -0.2 }), advice);
  for (let i = 0; i < 0.3 / STEP; i++) step(flight);
  assert.deepEqual(cue(flight), { message: 'Brake now · Losing alignment', warning: true, contactTime: 'Exit 0.5 s' });
  assert.deepEqual(cue(flight, true), { message: 'Braking on all axes' });
  for (let i = 0; i < 0.1 / STEP; i++) step(flight, { brake: true });
  assert.deepEqual(cue(flight), { message: 'Aligned · Use short forward pulses to approach' });
});

test('early drift advice requires an exit within three seconds and before a speed-limit approach', () => {
  const flight = { x: 0.05, y: 0, vx: 0.1 };
  const aligned = { message: 'Aligned · Use short forward pulses to approach' };
  assert.equal(cue(flight).contactTime, 'Exit 3.0 s');
  assert.deepEqual(cue({ ...flight, x: 0.0499 }), aligned);
  assert.deepEqual(cue({ ...flight, range: 1.5 }), aligned);
  assert.equal(cue({ ...flight, range: 1.501 }).contactTime, 'Exit 3.0 s');
  assert.deepEqual(cue({ x: 0.2999, y: 0, vx: 0.1 }), {
    message: 'Brake to cancel drift before approach', contactTime: 'Exit 0.5 s',
  });
});

test('closing misses count down nearby exits while capture and higher priority cues take precedence', () => {
  const flight = { x: 0.25, y: 0, vx: 0.125, closing: 0.25 };
  const message = 'Drifting off target · Brake to cancel drift';
  assert.deepEqual(cue({ ...flight, range: 0.3 }), { message, contactTime: 'Exit 0.8 s' });
  assert.deepEqual(cue({ ...flight, vx: 0.025 }), { message });
  assert.equal(cue({ ...flight, range: 0.2 }).contactTime, 'ETA 0.8 s');
  assert.deepEqual(cue(flight, true), { message: 'Braking on all axes' });
  assert.deepEqual(cue({ ...flight, range: 60, closing: -1 }), { message: 'Brake now · Stay in the practice area', warning: true });
});

test('tangential drift can leave alignment while reversing, but stationary and inward motion stay aligned', () => {
  const tangent = { x: Math.sqrt(LIMITS.offset ** 2 - 0.04 ** 2), y: 0, vy: -0.1, closing: -0.2 };
  assert.equal(cue(tangent).contactTime, 'Exit 0.4 s');
  for (const changes of [
    { x: LIMITS.offset, y: 0 },
    { x: LIMITS.offset, y: 0, vx: -LIMITS.drift },
  ]) {
    assert.deepEqual(cue(changes), { message: 'Aligned · Use short forward pulses to approach' });
  }
});

test('an imminent alignment exit yields to safe capture, braking and higher priority warnings', () => {
  const flight = { x: 0.32, y: 0, vx: LIMITS.drift, closing: 0.5 };
  assert.equal(cue(flight).contactTime, 'Exit 0.2 s');
  assert.equal(cue({ ...flight, range: 0.1 }).contactTime, 'ETA 0.2 s');
  assert.deepEqual(cue(flight, true), { message: 'Braking on all axes' });
  assert.deepEqual(cue({ ...flight, result: 'Docked' }), { message: '' });
  assert.deepEqual(cue({ ...flight, range: 0.15 }), { message: 'Brake now · On course to miss the port', warning: true });
  assert.deepEqual(cue({ ...flight, range: 60, closing: -1 }), { message: 'Brake now · Stay in the practice area', warning: true });
});

test('a safe coast from off center counts down to docking at the inclusive limits', () => {
  const flight = { ...newFlight(), x: -0.65, y: 0, vx: LIMITS.drift, range: 1, closing: LIMITS.closing };
  const message = guidance(flight, telemetry(flight), false);
  assert.match(message, /^Ready for capture/);
  assert.equal(cue(flight).contactTime, 'ETA 2.0 s');
  for (let i = 0; i < 1 / STEP; i++) step(flight);
  assert.deepEqual(cue(flight), { message, contactTime: 'ETA 1.0 s' });
  for (let i = 0; i <= 1 / STEP; i++) step(flight);
  assert.equal(flight.result, 'Docked');
  assert.equal(cue(flight).contactTime, undefined);
});

test('a projected miss within half a second calls for braking before steering', () => {
  const approach = { x: -2, y: 0, range: 0.2, closing: 0.5 };
  assert.match(hint(approach), /^Brake now/);
  assert.equal(cue(approach).warning, true);
  assert.match(hint(approach, true), /^Braking on all axes/);
  assert.match(hint({ ...approach, range: 0.25 }), /^Brake now/);
  assert.match(hint({ ...approach, closing: 0.1 }), /^Move right/);
  assert.match(hint({ ...approach, x: -0.4, vx: 0.15 }), /^Ready for capture/);
});

test('imminent on-target contact warns about total drift after higher priority cues', () => {
  const approach = { x: -0.37, y: 0, vx: 0.12, vy: 0.12, range: 0.25, closing: 0.5 };
  assert.match(hint(approach), /^Brake now.*drift/i);
  assert.equal(cue(approach).warning, true);
  assert.match(hint({ ...approach, range: 0.251 }), /^Move right/);
  assert.match(hint({ ...approach, vy: 0.09 }), /^Ready for capture/);
  assert.match(hint({ ...approach, x: -0.5 }), /miss the port/);
  assert.match(hint(approach, true), /^Braking on all axes/);
  assert.match(hint({ ...approach, closing: 1 }), /^Brake now · Hold B/);
});

test('practice warnings check the full stop after half a second of outward coasting', () => {
  // At 1.5 m/s, half a second of coasting and a full stop each take 0.75 m.
  const edge = { x: -13.5, y: 0, vx: -1.5, range: 58, closing: -2 };
  assert.match(hint(edge), /^Move right/);
  for (const outward of [
    { x: -13.51 },
    { range: 58.01 },
    { x: 8.7, y: 11.6, vx: 0.6, vy: 0.8 },
    { x: 14.95, vx: 0.1 },
  ]) {
    const flight = { ...edge, ...outward };
    assert.match(hint(flight), /^Brake now.*practice area/);
    assert.equal(cue(flight).warning, true);
    assert.match(hint(flight, true), /^Braking on all axes/);
  }
  assert.match(hint({ ...edge, x: -14.99, range: 59.99, vx: 1.5, closing: 2 }), /^Move right/);
  assert.match(hint({ ...edge, x: -14.99, range: 0.25, closing: 0.5 }), /miss the port/);
});

test('the contact estimate clears when coasting is unsafe or braking prevents contact', () => {
  const approach = { x: 0, y: 0, range: 0.01, closing: 0.5 };
  assert.equal(cue(approach).contactTime, 'ETA <0.1 s');
  assert.equal(cue(approach, true).contactTime, 'ETA <0.1 s');
  assert.equal(cue({ ...approach, range: 0.1 }, true).contactTime, undefined);
  for (const change of [{ x: 0.351 }, { vx: 0.151 }, { closing: 0.501 }, { closing: 0 }, { closing: -0.1 }]) {
    assert.equal(cue({ ...approach, ...change }).contactTime, undefined);
  }
});

test('small violations stay visible on the HUD and in the debrief', () => {
  for (const limit of Object.values(LIMITS)) {
    const text = limit.toFixed(2);
    assert.deepEqual(reading(limit + Number.EPSILON, limit), { text, exceeded: false });
    assert.deepEqual(reading(limit + 0.001, limit), { text: '>' + text, exceeded: true });
    assert.deepEqual(reading(limit + 0.01, limit), { text: (limit + 0.01).toFixed(2), exceeded: true });
  }
});

test('practice exits show only offset and range, including simultaneous tiny breaches', () => {
  for (const [x, y, range, offsetText, rangeText] of [
    [0, 0, 60.001, '0.00', '>60.00'],
    [9, 12.5, 60, '15.40', '60.00'],
    [15.001, 0, 60.002, '>15.00', '>60.00'],
  ]) {
    const flight = { ...newFlight(), x, y, range };
    step(flight);
    assert.equal(flight.result, 'Out of range');
    const { caption, checks } = debrief(flight);
    assert.match(caption, /Practice limits/);
    assert.deepEqual(checks, {
      offset: { text: offsetText, limit: '15.00', exceeded: x !== 0 },
      range: { text: rangeText, limit: '60.00', exceeded: range > 60 },
    });
  }
});

test('contact still checks offset, drift and closing speed against docking limits', () => {
  const flight = { ...newFlight(), range: 0, x: 0.35, y: 0, vx: 0.151, closing: 0.501 };
  step(flight);
  assert.equal(flight.result, 'Hard contact');
  assert.deepEqual(debrief(flight).checks, {
    offset: { text: '0.35', limit: '0.35', exceeded: false },
    drift: { text: '>0.15', limit: '0.15', exceeded: true },
    closing: { text: '>0.50', limit: '0.50', exceeded: true },
  });
});

test('gate guidance uses the active radius and restores docking advice after clearance', () => {
  const gates = [{ x: 1.5, y: 0, range: 8, radius: 1 }];
  const flight = { ...newFlight(), x: 0, y: 0, gates, gateIndex: 0, range: 9 };
  assert.match(hint(flight), /^Move right/);
  assert.match(hint({ ...flight, x: 0.5 }), /Pulse forward through the gate/);
  const inbound = { ...flight, x: 0.5, closing: 1 };
  assert.deepEqual(cue(inbound), { message: 'On course · Coast through the gate', contactTime: 'ETA 1.0 s' });
  assert.match(hint({ ...flight, gateIndex: 1, closing: 0.5 }), /^Ready for capture/);
});

test('slalom warns before coasting through a gate too fast to reach the next one', () => {
  const slalom = missionFlight(MISSIONS.find(mission => mission.id === 'slalom'));
  const approach = { ...slalom, range: 38, x: -3, y: 1.5, closing: 8 };
  assert.deepEqual(cue(approach), {
    message: 'Brake now · Too fast for gate 2', warning: true, contactTime: 'ETA 1.0 s',
  });
  // At 6.5 m/s the pilot can stretch the crossing to 2.5 seconds by reversing.
  assert.match(hint({ ...approach, closing: 6.5 }), /Coast through/);
  assert.match(hint({ ...approach, x: -5, y: 2.5, vx: 2, vy: -1 }), /Coast through/);
  assert.match(hint({ ...approach, gateIndex: 1, range: 28, x: 1.5, y: -1.5 }), /Too fast for gate 3/);
  assert.match(hint({ ...approach, closing: 12 }), /Too fast for final approach/);
  assert.match(hint({ ...approach, y: 4 }), /On course to miss gate/);
});

test('gate guidance checks both axes at the same time throughout the crossing window', () => {
  // Both axes drift at 4 m/s from the first gate. The second can be reached
  // near 1.1 s, but neither the earliest nor the latest crossing lines up.
  function approach(x, y, radius = 0.1) {
    return { x: -4, y: -4, vx: 4, vy: 4, range: 24, closing: 4, gateIndex: 0,
      gates: [{ x: 0, y: 0, range: 20, radius: 1 }, { x, y, range: 16, radius }] };
  }
  assert.match(hint(approach(4.4, 4.4)), /Coast through/);
  assert.match(hint(approach(3, 6)), /Too fast for gate 2/);
  assert.match(hint(approach(2, 2)), /Too fast for gate 2/);
  // Near 1 s the closest corner sweeps past the rim, missing by 4 mm.
  assert.match(hint(approach(2.335, 5.164, 1)), /Too fast for gate 2/);
  assert.match(hint(approach(2.34, 5.164, 1)), /Coast through/);
});

test('gate guidance allows a tangent pass, a stop short and a clear last gate', () => {
  // Full reverse touches the plane at 2 s. Each lateral axis can move 3 m,
  // leaving the nearest point exactly one radius (0.6, 0.8) from center.
  const first = { x: 0, y: 0, range: 20, radius: 1 };
  const second = { x: 3.6, y: 3.8, range: 16, radius: 1 };
  const approach = { x: 0, y: 0, range: 24, closing: 4, gateIndex: 0, gates: [first, second] };
  assert.match(hint(approach), /Coast through/);
  const wide = { ...approach, gates: [first, { ...second, x: 3.601 }] };
  assert.match(hint(wide), /Too fast for gate 2/);
  assert.match(hint({ ...wide, closing: 3.999 }), /Coast through/);
  assert.match(hint({ ...wide, gateIndex: 1, x: 3.601, y: 3.8 }), /Coast through/);
});

test('clearing a gate under braking does not hide an unsafe impact beyond it', () => {
  const approach = { x: 0, y: 0, range: 9, gateIndex: 0,
    gates: [{ x: 0, y: 0, range: 8, radius: 1 }] };
  // Braking from 6 m/s takes exactly 9 m. A faster pass still clears the gate.
  assert.deepEqual(cue({ ...approach, closing: 6 }, true), {
    message: 'Braking · On course through the gate',
  });
  assert.deepEqual(cue({ ...approach, closing: 6.1 }, true), {
    message: 'Braking · Unsafe approach beyond gates', warning: true,
  });
});

test('a predicted gate miss warns the pilot and checks only the aperture in the debrief', () => {
  const flight = { ...newFlight(), x: 0, y: 0, range: 8.16, closing: 1, gateIndex: 0,
    gates: [{ x: 1.001, y: 0, range: 8, radius: 1 }] };
  assert.match(hint(flight), /^Brake now.*gate/);
  assert.deepEqual(cue(flight, true), {
    message: 'Braking · Will miss gate 1', warning: true, contactTime: 'ETA 0.2 s',
  });
  for (let i = 0; i < 30; i++) step(flight, { brake: true });
  assert.equal(flight.result, 'Missed gate');
  const { caption, checks } = debrief(flight);
  assert.match(caption, /Gate 1\/1/);
  assert.deepEqual(checks, { offset: { text: '>1.00', limit: '1.00', exceeded: true } });
});

test('approach cues teach Translate, warn about port attitude and preserve braking warnings', () => {
  const flight = newFlight();
  const cue = { message: 'Move right to center the diamond' };
  const pose = { angle: 0, translate: false };
  assert.match(pilotCue(flight, pose, cue).message, /Z for Translate/);
  pose.translate = true;
  pose.angle = 8;
  assert.equal(pilotCue(flight, pose, cue), cue);
  pose.angle += .001;
  const align = pilotCue(flight, pose, { message: 'Ready for capture' });
  assert.ok(align.warning);
  assert.match(align.message, /Space.*8°/);
  const urgent = { message: 'Brake now', warning: true };
  assert.equal(pilotCue(flight, pose, urgent), urgent);
  flight.result = 'Misaligned port';
  assert.ok(debrief(flight, pose).checks.angle.exceeded);
});

test('undocking calls for cutoff, alignment and braking before telling the pilot to reverse', () => {
  const flight = missionFlight(MISSIONS.find(m => m.id === 'return'));
  const pose = { translate: true, throttle: 1, angle: 0 };
  const message = () => pilotCue(flight, pose, returnInstruments(flight)).message;
  assert.match(message(), /Cut throttle.*X/);
  pose.throttle = 0;
  assert.match(message(), /Hold S/);
  pose.angle = 90;
  assert.match(message(), /Align.*Space/);
  Object.assign(flight, { x: 13, vx: 2 });
  assert.match(message(), /Brake now/);
  assert.match(returnResults['Out of range'], /B.*drift/);
});
