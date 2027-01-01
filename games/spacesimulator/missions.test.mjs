import { APPROACH, BONUS, encounter, flyby, mountainScore } from './mountain.mjs';
import { mountainInstruments, mountainReport } from './mountain-guidance.mjs';
import { signalInstruments } from './signal-guidance.mjs';
import { APERTURE, DEPARTURE, LINK_DIVE, MAX_DIVE, dilation, images, offset, reserve, returnCost, signalScore } from './signal.mjs';
import assert from 'node:assert/strict';
import test from 'node:test';
import { brakeProjection, completed, newFlight, step, telemetry } from './flight.mjs';
import { ORBIT_ALTITUDE, ORBIT_SPEED, RUNWAY, departureCue } from './departure.mjs';
import { LANDING } from './return.mjs';
import { FUEL, GRAVITY, PAD, cargoScore, lunarProjection, terrainHeight } from './lunar.mjs';
import { lunarInstruments, lunarReport } from './lunar-guidance.mjs';
import { returnInstruments } from './return-guidance.mjs';
import { HIGH, onMap, orbitState } from './rescue.mjs';
import { rescueInstruments } from './rescue-guidance.mjs';
import { DEADLINE, HOOK_WIDTH, currents } from './storm.mjs';
import { stormInstruments } from './storm-guidance.mjs';
import { debrief, flightCue, rewindCue } from './guidance.mjs';
import { flightInput } from './input.mjs';
import { flightRecorder } from './recorder.mjs';
import { MISSIONS, medal, missionFlight, nextMission, pilotLog } from './missions.mjs';
import { expedition } from './expedition.mjs';

const [runway, home, rescue, moon, jupiter, saturn, lastSignal, mountain, kestrel, final, drift, rendezvous, halo, slalom] = MISSIONS;
const takeoff = [[4500, 'KeyE'], [1000, 'KeyW']];
const longApproach = [[1000, 'KeyD'], [1000, 'KeyW'], [1000, 'Space'],
  [6000, 'KeyE'], [4300], [5800, 'KeyQ'], [1200]];
const ascent = [...takeoff, [18500], [1500, 'Space'], [12500]];

// Exercise actual holds, releases and coasts. Advance in chunks within the frame cap.
function pilot(flight, commands, input = flightInput(flight)) {
  let now = 0;
  for (const [milliseconds, ...keys] of commands) {
    for (const key of keys) input.press(key, key, now);
    const end = now + milliseconds;
    while (now < end) {
      now = Math.min(end, now + 250);
      input.advance(now);
    }
    for (const key of keys) input.release(key, now);
  }
  return input;
}

test('the featured departure and direct missions each start a fresh replay', () => {
  assert.deepEqual(missionFlight(kestrel), newFlight());
  assert.equal(new Set(MISSIONS.map(m => m.id)).size, MISSIONS.length);
  MISSIONS.forEach((mission, index) => {
    const start = missionFlight(mission);
    const attempt = missionFlight(mission);
    pilot(attempt, [[500, mission === lastSignal || mission === mountain ? 'KeyW' : 'KeyE']]);
    assert.notDeepEqual(attempt, start);
    assert.deepEqual(missionFlight(mission), start);
    assert.equal(nextMission(mission), MISSIONS[index + 1]);
  });
});

test('disabled controls cannot start a flight by pointer, keyboard or assistive click', () => {
  for (const [mission, code] of [[jupiter, 'Space'], [lastSignal, 'KeyE'], [rescue, 'KeyW'], [home, 'KeyD']]) {
    const flight = missionFlight(mission);
    const input = flightInput(flight);
    for (const source of [1, code, null]) assert.equal(input.press(source, code, 0), false);
    assert.equal(input.held(code), false);
    assert.equal(input.running, false);
    assert.equal(input.advance(100), false);
    assert.deepEqual(flight, missionFlight(mission));
  }
});

test('rotation needs speed and pitch, and full power alone runs off the far end', () => {
  const flight = missionFlight(runway);
  pilot(flight, [[2000, 'KeyW', 'KeyE']]);
  assert.equal(flight.stage, 'runway');
  assert.equal(flight.pitch, 0);
  pilot(flight, [[15000, 'KeyE']]);
  assert.ok(flight.distance > 2000 && flight.distance < RUNWAY);
  const late = { ...flight };
  pilot(late, [[500, 'KeyW']]);
  assert.equal(late.stage, 'climb');
  const input = pilot(flight, [[15000, 'KeyE']]);
  assert.equal(flight.result, 'Runway overrun');
  assert.ok(flight.distance >= RUNWAY && flight.distance < RUNWAY + 5);
  assert.ok(input.retry());
  assert.equal(flight.stage, 'runway');
  assert.equal(flight.result, null);
  assert.equal(flight.throttle, 1);
  assert.ok(flight.distance > 0);
  assert.match(departureCue(flight).message, /Rotate/);
  const fresh = missionFlight(runway);
  assert.equal(fresh.speed, 0);
  assert.equal(fresh.distance, 0);
  assert.equal(fresh.throttle, 0);
  pilot(fresh, [[5500, 'KeyE', 'KeyA']]);
  assert.equal(fresh.result, 'Left runway');
});

test('the climb requires leveling for insertion, with no transfer of held power to the thrusters', () => {
  const flight = missionFlight(runway);
  pilot(flight, [...takeoff, [18500]]);
  assert.equal(flight.stage, 'insertion');
  assert.ok(flight.altitude >= ORBIT_ALTITUDE);
  assert.ok(flight.speed < ORBIT_SPEED);
  assert.match(departureCue(flight).message, /Level \(Space\)/);
  const high = { ...flight };
  pilot(high, [[12000, 'KeyE']]);
  assert.equal(high.result, 'Overshot orbit');
  const input = pilot(flight, [[1500, 'Space'], [14500, 'KeyE']]);
  assert.equal(flight.stage, 'orbit');
  assert.ok(flight.speed >= ORBIT_SPEED);
  assert.equal(input.held('KeyE'), false);
  assert.equal(flight.closing, 0);
  assert.equal(flight.range, 124);
  assert.ok(flight.elapsed > flight.orbitTime);
  assert.equal(flight.gates, halo.gates);
  flight.range = 180;
  flight.closing = -0.5;
  step(flight);
  assert.equal(flight.result, 'Out of range');
  assert.equal(debrief(flight).checks.range.limit, '180.00');
});

test('loss of lift or a dive can end the climb and rewind restores the departure', () => {
  const flight = missionFlight(runway);
  const input = pilot(flight, [...takeoff, [2200, 'KeyS'], [5000]]);
  assert.equal(flight.result, 'Ground impact');
  assert.ok(input.retry());
  assert.equal(flight.stage, 'climb');
  assert.ok(flight.altitude > 0);
  assert.ok(flight.pitch > 0);
});

for (const [mission, commands] of [
  [runway, [...ascent, ...longApproach]],
  [kestrel, [[1000, 'KeyD'], [1000, 'KeyW'], [1000, 'Space'], [2000, 'KeyE'],
    [2900], [1800, 'KeyQ'], [1200]]],
  [final, [[1000, 'KeyE'], [800, 'KeyQ'], [1400]]],
  [drift, [[1000, 'Space'], [1000, 'KeyD'], [1000, 'Space'], [1000, 'KeyE'],
    [2000], [800, 'KeyQ'], [200]]],
  [rendezvous, [[2000, 'KeyA', 'KeyW'], [2000, 'KeyD', 'KeyS'], [3800, 'KeyQ'], [2700]]],
  [halo, [[2000, 'KeyE'], [3900], [1800, 'KeyQ'], [1200]]],
  [slalom, [
    [1000, 'KeyA', 'KeyW'], [1000, 'KeyS'], [1000, 'KeyD'], [1000],
    [1000, 'KeyD', 'KeyS'], [1000], [1000, 'KeyW'], [1000, 'KeyA'],
    [1000, 'KeyA', 'KeyW'], [1000], [1000, 'KeyD', 'KeyS'], [1000],
    [1000, 'KeyD', 'KeyS'], [1000, 'KeyA', 'KeyW'], [1250], [1050, 'KeyQ'], [900],
  ]],
]) {
  test(`${mission.name} can earn gold with flight controls alone`, () => {
    const flight = missionFlight(mission);
    pilot(flight, commands);
    assert.equal(flight.result, 'Docked');
    if (mission.gates) assert.equal(flight.gateIndex, mission.gates.length);
    assert.equal(medal(mission, flight.elapsed), 'Gold');
  });
}

const intercept = first => [[16000, first], [12000, 'KeyE'], [2500, 'Space']];

test('rescue chart predicts both coasts and the closing velocity at the interception point', () => {
  const flight = missionFlight(nextMission(home));
  const start = orbitState(flight);
  assert.equal(start.distance, HIGH * 2);
  assert.ok(onMap(flight));
  pilot(flight, [[16000, 'KeyQ']]);
  const lower = orbitState(flight);
  assert.equal(flight.stage, 'phase');
  assert.match(rescueInstruments(flight, lower).message, /Press E/);
  assert.ok(Math.abs(Math.hypot(lower.ship.x, lower.ship.y) - lower.plan.low) < 1e-8);
  assert.deepEqual(lower.ship, start.path(lower.time));
  pilot(flight, [[12000, 'KeyE']]);
  assert.match(rescueInstruments(flight, orbitState(flight)).message, /Press Space/);
  pilot(flight, [[2500, 'Space']]);
  const arrival = orbitState(flight);
  assert.ok(Math.abs(arrival.distance * 1000 - flight.range) < 1e-5);
  assert.ok(Math.abs(arrival.relative * 1000 - start.plan.outer) < 1e-5);
  assert.deepEqual(arrival.ship, start.intercept);
  assert.equal(onMap(flight), false);
});

test('both rescue burns trade fuel against oxygen and require a manual final approach', () => {
  const attempts = ['KeyQ', 'KeyE'].map(first => {
    const flight = missionFlight(rescue);
    const input = pilot(flight, intercept(first));
    assert.equal(flight.stage, 'docking');
    assert.equal(flight.range, 124);
    assert.equal(flight.closing, 0);
    assert.equal(flight.result, null);
    assert.equal(input.held('Space'), false);
    const budget = { fuel: flight.fuel, oxygen: flight.oxygen };
    pilot(flight, longApproach);
    assert.equal(flight.result, 'Rescued');
    assert.ok(completed(flight));
    assert.ok(flight.fuel > 0 && flight.fuel < budget.fuel);
    assert.ok(flight.oxygen > 0 && flight.oxygen < budget.oxygen);
    assert.equal(pilotLog(() => fakeStorage()).record(rescue, flight, false).medal, 'Gold');
    return budget;
  });
  assert.ok(attempts[0].fuel < attempts[1].fuel);
  assert.ok(attempts[0].oxygen > attempts[1].oxygen);
});

test('rescue cannot coast through a missed transfer, velocity match, resource limit or hard impact', () => {
  for (const [commands, result] of [
    [[[10000, 'KeyQ'], [500, 'KeyE']], 'Early transfer'],
    [[[21000, 'KeyQ']], 'Missed transfer'],
    [[[16000, 'KeyQ'], [15000, 'KeyE']], 'Flyby'],
    [[...intercept('KeyQ'), [7000, 'KeyE'], [14000, 'KeyQ']], 'Fuel depleted'],
    [[...intercept('KeyE'), [56000]], 'Oxygen depleted'],
    [[...intercept('KeyQ'), ...longApproach.slice(0, 3), [12000, 'KeyE']], 'Hard contact'],
  ]) {
    const flight = missionFlight(rescue);
    const input = pilot(flight, commands);
    assert.equal(flight.result, result);
    assert.ok(!completed(flight));
    assert.ok(input.retry());
    assert.equal(flight.result, null);
    assert.ok(flight.oxygen > 0 && flight.fuel > 0);
    assert.equal(flight.armed, false);
  }
});

test('rescue accepts short control taps, pauses and can rewind into a missed match window', () => {
  const flight = missionFlight(rescue);
  const input = pilot(flight, [[50, 'KeyQ'], [15950], [50, 'KeyE'], [15000]]);
  assert.equal(flight.result, 'Flyby');
  assert.ok(input.retry());
  assert.equal(flight.stage, 'match');
  input.press(null, 'Space', 32000);
  input.pause(32100);
  assert.ok(flight.armed);
  const paused = { ...flight };
  input.advance(42000);
  assert.deepEqual(flight, paused);
  input.resume(42000);
  for (let t = 42250; t <= 45500; t += 250) input.advance(t);
  assert.equal(flight.stage, 'docking');
  assert.equal(flight.result, null);
  assert.ok(input.retried);
});

test('rescue accepts a transfer tap while holding coast after a rewind', () => {
  const flight = missionFlight(rescue);
  const input = pilot(flight, [[20000, 'KeyQ']]);
  assert.equal(flight.result, 'Missed transfer');
  assert.ok(input.retry());
  input.press('KeyQ', 'KeyQ', 21000);
  input.press('KeyE', 'KeyE', 21050);
  input.release('KeyE', 21100);
  assert.ok(flight.armed);
});

test('rescue rewinds keep the route choice, window actions and armed countdowns', () => {
  const flight = missionFlight(rescue);
  const { phase, window, raise, match } = orbitState(flight).times;
  for (const [stage, elapsed, armed, action, warning] of [
    ['drop', 0, false, /Q for more oxygen or E to save fuel/, false],
    ['drop', 1, false, /Q to resume.*Lower orbit in/, false],
    ['phase', phase, false, /Q to resume.*window opens in/, false],
    ['phase', window, false, /Press E.*Window closes in/, true],
    ['phase', window, true, /Q to resume.*Climb armed/, false],
    ['raise', raise, false, /Q to resume.*Match window in/, false],
    ['match', match, false, /Press Space to match/, true],
    ['match', match, true, /Space to resume.*Match armed/, false],
  ]) {
    Object.assign(flight, { stage, elapsed, armed });
    const orbit = orbitState(flight);
    const live = rescueInstruments(flight, orbit);
    const frozen = rewindCue(flight, live, orbit);
    assert.match(frozen.message, action);
    assert.ok(frozen.message.endsWith(live.message));
    assert.equal(frozen.warning, warning);
    if (elapsed) assert.match(frozen.message, /\d+\.\d s/);
    if (warning || !elapsed) assert.equal(frozen.message, 'Rewound · ' + live.message);
  }
});

test('rescue stops at fuel exhaustion even as individual axes finish braking', () => {
  const flight = { ...missionFlight(rescue), stage: 'docking', vx: 0.003, closing: 1, fuel: 0.015 };
  const oxygen = flight.oxygen;
  step(flight, { brake: true });
  assert.equal(flight.result, 'Fuel depleted');
  assert.equal(flight.fuel, 0);
  assert.equal(flight.vx, 0);
  assert.ok(Math.abs(flight.closing - 0.988) < 1e-9);
  assert.ok(Math.abs(flight.elapsed - 0.006) < 1e-9);
  assert.ok(Math.abs(flight.oxygen - (oxygen - 0.006)) < 1e-9);
});

test('rescue guidance warns when a slow coast or braking would outlast the remaining resources', () => {
  const flight = { ...missionFlight(rescue), stage: 'docking', x: 0, y: 0, range: 1, closing: 0.1, oxygen: 5 };
  assert.match(flightCue(flight, telemetry(flight), false).message, /Oxygen/);
  Object.assign(flight, { range: 0.002, fuel: 0.001 });
  assert.equal(brakeProjection(flight), null);
  assert.match(flightCue(flight, telemetry(flight), true).message, /Fuel depleted/);
});

const deorbit = [[4200, 'KeyQ'], [3000, 'KeyE'], [800]];
const entry = [...deorbit, [8000, 'KeyD'], [18000]];
const approach = [...entry, [14000, 'KeyQ'], [1400]];
const touchdown = [...approach, [1000, 'KeyW'], [9000]];

test('a pilot can return from Kestrel, land, brake and record gold without a rewind', () => {
  const flight = missionFlight(nextMission(runway));
  assert.equal(flight.stage, 'undock');
  const input = pilot(flight, [...touchdown, [12000, 'Space']]);
  assert.equal(flight.result, 'Landed');
  assert.equal(flight.speed, 0);
  assert.equal(input.retrySeconds(), 0);
  const { checks } = debrief(flight);
  assert.equal(checks.speed.text, flight.touchdownSpeed.toFixed(2));
  assert.ok(flight.touchdownSpeed > 0);
  assert.ok(Object.values(checks).every(check => !check.exceeded));
  const log = pilotLog(() => fakeStorage());
  assert.equal(log.record(home, flight, input.retried).medal, 'Gold');
  assert.ok(log.best(home) > 0);
  assert.equal(log.best(runway), null);
  assert.equal(log.record(home, flight, true), null);
});

test('undocking releases reverse thrust and the burn requires a timely cutoff', () => {
  const flight = missionFlight(home);
  const input = flightInput(flight);
  input.press(1, 'KeyQ', 0);
  for (let t = 100; t < 4100; t += 250) input.advance(t);
  assert.equal(flight.stage, 'undock');
  assert.equal(input.press(null, 'Space', 4100), false);
  assert.equal(flight.stage, 'burn');
  assert.equal(input.held('KeyQ'), false);
  assert.match(returnInstruments(flight).message, /Hold \+/);
  input.press('KeyE', 'KeyE', 4100);
  for (let t = 4350; t <= 7100; t += 250) input.advance(t);
  assert.match(returnInstruments(flight).message, /Release \+/);
  for (let t = 7350; t <= 7850; t += 250) input.advance(t);
  assert.equal(flight.result, 'Burn too long');
  assert.ok(input.retry());
  assert.equal(flight.stage, 'burn');
  assert.ok(flight.burn < 30);
  assert.equal(input.held('KeyE'), false);
  const short = missionFlight(home);
  pilot(short, [[4200, 'KeyQ'], [2000, 'KeyE'], [8000]]);
  assert.equal(short.result, 'Missed burn');
});

test('rewound burns allow Space to coast only within the inclusive entry corridor', () => {
  for (const [burn, source] of [
    [74.999], [75 - 1e-9, null], [75, 'Space'], [90, 1], [105, null], [105 + 1e-9, 1], [105.001],
  ]) {
    const flight = { ...missionFlight(home), stage: 'burn', burn, window: 0.1 };
    const input = flightInput(flight);
    assert.equal(input.press('Space', 'Space', 0), false);
    pilot(flight, [[200, 'KeyE']], input);
    assert.ok(input.retry());
    assert.ok(input.enabled('KeyE'));
    assert.equal(input.press(2, 'KeyQ', 300), false);
    assert.equal(input.advance(1000), false);
    assert.equal(flight.burn, burn);
    const cue = rewindCue(flight, returnInstruments(flight));
    if (source === undefined) {
      assert.equal(input.press(null, 'Space', 1000), false);
      assert.ok(input.waitingForRetry);
      assert.doesNotMatch(cue.message, /Space/);
      continue;
    }
    assert.match(cue.message, /Space to coast/);
    assert.ok(input.press(source, 'Space', 1000));
    assert.equal(input.enabled('Space'), false);
    input.advance(1010);
    assert.equal(flight.stage, 'entry');
    assert.equal(flight.result, null);
    assert.equal(flight.burn, burn);
    assert.equal(flight.throttle, 0);
    assert.equal(input.held('Space'), false);
  }
});

test('entry requires heat management, and final approach needs alignment, airbrake, flare and rollout', () => {
  for (const [commands, result] of [
    [[...deorbit, [9000]], 'Heat shield lost'],
    [[...entry, [25000]], 'Fast landing'],
    [[...entry, [3000, 'KeyA'], [18000, 'KeyQ']], 'Missed runway'],
    [[...approach, [15000]], 'Hard landing'],
  ]) {
    const flight = missionFlight(home);
    const input = pilot(flight, commands);
    assert.equal(flight.result, result);
    assert.ok(input.retry());
    assert.equal(flight.result, null);
    if (result === 'Hard landing') {
      assert.equal(flight.touchdownSpeed, 0);
      assert.ok(flight.altitude > 0);
    }
  }
});

test('a late touchdown can brake in the last 500 m or overrun the far end', () => {
  const flight = { ...missionFlight(home), stage: 'glide', speed: 80, trim: 5.5, altitude: .001, distance: 5500 };
  step(flight);
  assert.equal(flight.stage, 'rollout');
  assert.deepEqual(returnInstruments(flight).metrics.at(-1), ['Runway', 500, 'm', 'Remaining']);
  const braking = { ...flight };
  pilot(braking, [[11000, 'Space']]);
  assert.equal(braking.result, 'Landed');
  assert.ok(braking.distance > 5899 && braking.distance < 5901);
  const input = pilot(flight, [[100, 'Space'], [7500]]);
  assert.equal(flight.result, 'Runway overrun');
  assert.ok(flight.distance > RUNWAY && flight.distance < RUNWAY + 1);
  assert.ok(input.retry());
  assert.equal(flight.result, null);
});

test('even a low sink rate cannot save a landing with a wing down or short of the threshold', () => {
  for (const [distance, bank, result] of [[-5, 0, 'Short of runway'], [10, LANDING.bank + 1, 'Hard landing']]) {
    const flight = { ...missionFlight(home), stage: 'glide', speed: 80, trim: 5.5, bank, altitude: 0.001, distance };
    step(flight);
    assert.ok(flight.sink < LANDING.sink);
    assert.equal(flight.result, result);
    assert.equal(debrief(flight).checks.bank.exceeded, bank > LANDING.bank);
  }
});

test('rewinding across gates restores the route and lets the pilot miss a previously cleared gate', () => {
  const flight = missionFlight(halo);
  const input = pilot(flight, [[5000, 'KeyE']]);
  assert.equal(flight.result, 'Hard contact');
  assert.equal(flight.gateIndex, 2);
  assert.ok(input.retry());
  assert.equal(flight.gateIndex, 0);
  assert.equal(flight.gates, halo.gates);
  assert.ok(Object.isFrozen(flight.gates) && flight.gates.every(Object.isFrozen));
  input.press('KeyD', 'KeyD', 5000);
  input.press('KeyQ', 'KeyQ', 5000);
  for (let now = 5250; now <= 9000; now += 250) {
    input.advance(now);
    if (now === 6000) input.release('KeyQ', now);
  }
  assert.equal(flight.result, 'Missed gate');
  assert.equal(flight.gateIndex, 0);
});

test('the slalom requires lateral steering even if the pilot coasts at a safe speed', () => {
  const flight = missionFlight(slalom);
  pilot(flight, [[1000, 'KeyQ'], [20000]]);
  assert.equal(flight.result, 'Missed gate');
  assert.equal(flight.gateIndex, 0);
});

function fakeStorage() {
  const values = new Map();
  return { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value) };
}

test('the visible hundredth determines medals, and only faster times replace a record', () => {
  const storage = fakeStorage();
  const log = pilotLog(() => storage);
  const dock = elapsed => log.record(final, { result: 'Docked', elapsed }, false);
  assert.equal(log.best(final), null);
  assert.equal(dock(final.silver + 0.01).medal, 'Bronze');
  assert.equal(dock(final.silver).medal, 'Silver');
  assert.equal(dock(final.gold + 0.01).medal, 'Silver');
  assert.equal(dock(final.gold + Number.EPSILON * 10).medal, 'Gold');
  for (const time of [final.gold, final.silver]) {
    const result = dock(time);
    assert.equal(result.improved, false);
    assert.equal(result.best, final.gold);
  }
  const reloaded = pilotLog(() => storage);
  assert.equal(reloaded.best(final), final.gold);
  assert.equal(reloaded.best(kestrel), null);
});

test('the debrief and award show the same hundredth, including at the rounding boundary', () => {
  const log = pilotLog(() => fakeStorage());
  for (const elapsed of [3.15, 3.145, 6.001]) {
    const flight = { ...newFlight(), result: 'Docked', range: 0, elapsed };
    const score = log.record(final, flight, false);
    assert.ok(debrief(flight).caption.startsWith(`Flight time ${score.time.toFixed(2)} s`));
  }
});

test('a loaded best survives loss of storage during a flight', () => {
  let storage = fakeStorage();
  const dock = elapsed => ({ result: 'Docked', elapsed });
  pilotLog(() => storage).record(final, dock(4), false);
  const log = pilotLog(() => storage);
  assert.equal(log.best(final), 4);
  storage = null;
  assert.equal(log.record(final, dock(5), false).improved, false);
  assert.equal(log.best(final), 4);
});

test('retry restores the chosen mission and stays in practice until a fresh start', () => {
  const log = pilotLog(() => fakeStorage());
  const flight = missionFlight(final);
  const input = pilot(flight, [[2000, 'KeyE']]);
  assert.equal(flight.result, 'Hard contact');
  assert.equal(log.record(final, flight, input.retried), null);
  assert.ok(input.retry());
  assert.deepEqual(flight, missionFlight(final));
  assert.ok(input.press('KeyE', 'KeyE', 3000));
  assert.equal(input.waitingForRetry, false);
  assert.ok(input.retried);
  assert.equal(log.record(final, { result: 'Docked', elapsed: 3 }, input.retried), null);
  assert.equal(log.best(final), null);
  assert.equal(flightInput(missionFlight(final)).retried, false);
});

test('blocked, malformed or read-only storage does not prevent session records', () => {
  function blocked() { throw new Error('Storage disabled'); }
  for (const storage of [blocked, ...['{', '"5"', '-3', 'null', '0'].map(value =>
    () => ({ getItem: () => value, setItem: blocked }))]) {
    const log = pilotLog(storage);
    assert.equal(log.best(drift), null);
    log.record(drift, { result: 'Docked', elapsed: 10.321 }, false);
    assert.equal(log.best(drift), 10.32);
  }
});

const descent = [[600, 'KeyW', 'KeyQ'], [10900, 'KeyQ'], [1000, 'Space', 'KeyE'], [750]];

test('lunar cargo can earn gold with control inputs and a reserve of fuel', () => {
  const flight = missionFlight(moon);
  const input = pilot(flight, descent);
  assert.equal(flight.result, 'Cargo delivered');
  assert.ok(completed(flight));
  assert.equal(input.retrySeconds(), 0);
  assert.ok(flight.fuel > 8 && flight.fuel < 9);
  assert.ok(flight.sink > 0.6 && flight.sink < 0.7);
  assert.ok(Math.hypot(flight.x, flight.y) < 0.001);
  assert.equal(debrief(flight).checks.sink.exceeded, false);
  assert.match(lunarReport(flight), /Payload secured/);
  assert.equal(medal(moon, cargoScore(flight)), 'Gold');
});

test('lunar rate hold can be overridden with lift and the HUD warns before touchdown', () => {
  const flight = missionFlight(moon);
  pilot(flight, descent.slice(0, 2));
  const hud = lunarInstruments(flight, lunarProjection(flight));
  assert.equal(hud.warning, true);
  assert.match(hud.message, /Lift with R/);
  assert.match(hud.message, /Hold B/);
  pilot(flight, [[1000, 'KeyQ', 'KeyE', 'Space'], [750]]);
  assert.equal(flight.result, 'Cargo delivered');
});

test('lunar guidance checks arrival time and shows the same fuel reserve after landing', () => {
  const flight = { ...missionFlight(moon), x: -10, y: 0, vx: 0.1, altitude: 2, sink: 1, elapsed: 5 };
  assert.match(lunarInstruments(flight, lunarProjection(flight)).message, /Tap D/);
  for (const [fuel, percent] of [[8.5, 25], [0.01, 1], [0, 0]]) {
    const landed = { ...flight, altitude: 0, fuel, result: 'Off pad' };
    const hud = lunarInstruments(landed, lunarProjection(landed));
    assert.equal(hud.metrics.find(([name]) => name === 'Fuel')[1], percent);
    assert.ok(lunarReport(landed).includes('Fuel left ' + percent + '%'));
  }
});

test('lunar contact catches a flare within a tick and accepts the exact sink limit', () => {
  const start = { ...missionFlight(moon), x: 0, y: 0, vx: 0 };
  const flare = { ...start, altitude: 0.00001, sink: 0.01 };
  step(flare, { forward: 1 });
  assert.equal(flare.result, 'Cargo delivered');
  assert.ok(flare.sink > 0);
  const sink = PAD.sink - GRAVITY * 0.004;
  const limit = { ...start, altitude: (sink + PAD.sink) * 0.004 / 2, sink };
  step(limit);
  assert.equal(limit.result, 'Cargo delivered');
  assert.equal(debrief(limit).checks.sink.exceeded, false);
});

test('lunar projection matches ballistic contact on rough terrain and rewind restores descent', () => {
  const flight = missionFlight(moon);
  const point = lunarProjection(flight);
  const input = pilot(flight, [[100, 'KeyQ'], [10000]]);
  assert.equal(flight.result, 'Off pad');
  assert.equal(debrief(flight).checks.offset.exceeded, true);
  assert.ok(input.retry());
  assert.equal(flight.result, null);
  assert.ok(input.retried && flight.altitude > terrainHeight(flight.x, flight.y));
  const coast = missionFlight(moon);
  while (!coast.result && coast.elapsed < 10) step(coast);
  assert.equal(coast.result, 'Off pad');
  assert.ok(Math.abs(coast.elapsed - point.seconds) < 1e-6);
  assert.ok(Math.abs(coast.x - point.x) < 1e-6);
  assert.ok(Math.abs(coast.altitude - terrainHeight(point.x, point.y)) < 1e-6);
});

test('lunar thrusters cut off mid-tick and impact requires safe sink and drift', () => {
  const flight = { ...missionFlight(moon), fuel: 0.01 };
  step(flight, { forward: 1, right: 1 });
  assert.equal(flight.fuel, 0);
  assert.equal(flight.throttle, 0);
  const coast = { ...flight };
  step(flight, { forward: 1, brake: true });
  step(coast);
  assert.deepEqual(flight, coast);
  for (const [sink, vx, expected] of [[3, 0, 'Hard landing'], [1, 2, 'Cargo toppled'],
    [1, PAD.drift, 'Cargo delivered']]) {
    const low = { ...flight, x: 0, y: 0, altitude: 0.001, vx, sink };
    step(low);
    assert.equal(low.result, expected);
  }
});

test('lunar medals and saved records prefer higher scores for precision, speed and fuel', () => {
  const storage = fakeStorage();
  const log = pilotLog(() => storage);
  const perfect = { ...missionFlight(moon), result: 'Cargo delivered', elapsed: 15,
    x: 0, y: 0, vx: 0, vy: 0, sink: 0, fuel: FUEL / 4 };
  const top = cargoScore(perfect);
  assert.equal(medal(moon, moon.gold), 'Gold');
  assert.equal(medal(moon, moon.silver), 'Silver');
  assert.equal(medal(moon, moon.silver - 1), 'Bronze');
  assert.equal(log.record(moon, perfect, true), null);
  assert.equal(log.best(moon), null);
  assert.ok(log.record(moon, { ...perfect, x: 4 }, false).improved);
  assert.ok(log.record(moon, perfect, false).improved);
  for (const changed of [{ x: 1 }, { fuel: 1 }, { sink: 1 }, { vy: 0.5 }]) {
    const score = log.record(moon, { ...perfect, ...changed }, false);
    assert.ok(score.value < top && !score.improved);
  }
  assert.equal(pilotLog(() => storage).best(moon), top);
  assert.equal(log.best(home), null);
});

const sampleStorm = [[6900, 'KeyS'], [2300, 'KeyE']];
const redSpot = [[2600, 'KeyD', 'KeyW'], [6000, 'KeyW', 'KeyQ'], [4500, 'KeyA', 'KeyQ']];
const ringFlight = [[3600, 'KeyA', 'KeyW', 'KeyQ'], [3600, 'KeyW', 'KeyQ'],
  [3800, 'KeyD', 'KeyW', 'KeyQ'], [4100, 'KeyW', 'KeyQ'], [2900, 'KeyD', 'KeyQ']];
const hook = [4000, 'KeyQ', 'Space'];

for (const [mission, climb] of [[jupiter, redSpot], [saturn, ringFlight]]) {
  test(mission.name + ' can sample, surf every jet and recover for gold', () => {
    const flight = missionFlight(mission);
    const input = pilot(flight, [...sampleStorm, ...climb, hook]);
    assert.ok(completed(flight));
    assert.equal(flight.sample, 1);
    assert.equal(flight.hook, 1);
    assert.equal(flight.secondJet, flight.saturn);
    assert.equal(input.retrySeconds(), 0);
    const log = pilotLog(() => fakeStorage());
    assert.equal(log.record(mission, flight, false).medal, 'Gold');
    assert.equal(log.best(mission === jupiter ? saturn : jupiter), null);
  });
}

test('stormrider rewards deeper samples and enforces the pressure limit on the way down', () => {
  const shallow = missionFlight(jupiter), deep = missionFlight(jupiter);
  pilot(shallow, [[4300, 'KeyS'], [2300, 'KeyE']]);
  pilot(deep, sampleStorm);
  assert.equal(shallow.sample, 1);
  assert.ok(jupiter.points(deep) > jupiter.points(shallow));
  const dive = missionFlight(saturn);
  const input = pilot(dive, [[11000, 'KeyS']]);
  assert.equal(dive.result, 'Pressure failure');
  assert.ok(input.retry());
  assert.equal(dive.result, null);
  assert.ok(dive.depth < 1 && dive.sample === 0);
  assert.equal(input.held('KeyS'), false);
  assert.equal(input.press(1, 'Space', 12000), false);
  assert.equal(input.press(null, 'Space', 12000), false);
  assert.ok(input.waitingForRetry);
  assert.equal(input.advance(12100), false);
});

test('breakout releases pitch, preserves trim and banking, and requires a fresh hook press', () => {
  const flight = { ...missionFlight(jupiter), sample: 1, x: 145, depth: 0.0001, sink: -0.13 };
  const input = flightInput(flight);
  assert.equal(input.press(1, 'Space', 0), false);
  input.press(2, 'KeyW', 0);
  input.press(3, 'KeyA', 0);
  input.press('KeyQ', 'KeyQ', 0);
  input.advance(10);
  assert.ok(flight.breakout && flight.trimming);
  assert.ok(input.held('KeyQ') && input.held('KeyA'));
  assert.ok(!input.held('KeyW') && !input.held('Space'));
  assert.ok(input.press(1, 'Space', 10));
});

test('stormrider requires the scoop, the lift column and an aligned catch', () => {
  const above = missionFlight(jupiter);
  pilot(above, [[3500, 'KeyE']]);
  assert.equal(above.sample, 0);
  const outside = missionFlight(jupiter);
  pilot(outside, [...sampleStorm, [46000, 'KeyW', 'KeyQ']]);
  assert.equal(outside.result, 'Carrier departed');
  assert.equal(outside.breakout, false);
  const early = missionFlight(jupiter);
  pilot(early, [...sampleStorm, ...redSpot.slice(0, 2), hook]);
  assert.equal(early.breakout, true);
  assert.equal(early.hook, 0);
  assert.equal(early.result, null);
});

test('stormrider on Saturn has a second jet across the wind shear', () => {
  const flight = missionFlight(saturn);
  pilot(flight, [...sampleStorm, ...ringFlight.slice(0, 2), [6000, 'KeyW', 'KeyQ']]);
  assert.equal(flight.secondJet, true);
  assert.equal(flight.breakout, false);
  assert.ok(flight.depth > 0);
});

test('stormrider requires alignment through the final instant of the tow and respects departure', () => {
  const approach = { ...missionFlight(jupiter), breakout: true, elapsed: DEADLINE - 0.004, hook: 0.998 };
  approach.x = currents(approach).carrier;
  const late = { ...approach, hook: 0.997 };
  step(late, { brake: true });
  assert.equal(late.result, 'Carrier departed');
  assert.equal(late.elapsed, DEADLINE);
  const wide = { ...approach, x: approach.x + HOOK_WIDTH - 0.01, bank: 54 };
  step(wide, { brake: true, right: 1 });
  assert.equal(wide.result, 'Carrier departed');
  step(approach, { brake: true });
  assert.ok(completed(approach));
  assert.equal(approach.elapsed, DEADLINE);
});

test('stormrider lets the pilot trim and scoop in either order and release either control', () => {
  for (const [first, second, source = second] of [
    ['KeyQ', 'KeyE'], ['KeyE', 'KeyQ'], ['KeyQ', 'KeyE', 1], ['KeyE', 'KeyQ', 1],
  ]) {
    const flight = { ...missionFlight(jupiter), depth: 0.6 };
    const input = flightInput(flight);
    input.press(first, first, 0);
    input.press(source, second, 100);
    const before = flight.sample;
    input.advance(200);
    assert.ok(flight.trimming && flight.scooping);
    assert.ok(flight.sample > before && flight.bank < 0);

    input.release(first, 200);
    const atRelease = flight.sample;
    input.advance(300);
    assert.equal(flight.trimming, second === 'KeyQ');
    assert.equal(flight.scooping, second === 'KeyE');
    assert.equal(flight.sample > atRelease, second === 'KeyE');
  }
});

test('stormrider accepts the forward axis for callers without separate trim and scoop inputs', () => {
  const flight = { ...missionFlight(jupiter), depth: 0.6 };
  step(flight, { forward: -1 });
  assert.ok(flight.trimming && !flight.scooping);
  step(flight, { forward: 1 });
  assert.ok(!flight.trimming && flight.scooping);
});

test('stormrider warns before pressure failure and keeps trim active when the scoop seals', () => {
  const flight = missionFlight(saturn);
  pilot(flight, [[7500, 'KeyS']]);
  assert.match(stormInstruments(flight).message, /Release W/);
  pilot(flight, [[2000, 'KeyQ']]);
  assert.match(stormInstruments(flight).message, /Stay level/);
  pilot(flight, [[1998, 'KeyE']]);
  const input = flightInput(flight);
  input.press(1, 'KeyE', 0);
  input.press(null, 'KeyE', 0);
  input.press('KeyQ', 'KeyQ', 0);
  input.advance(10);
  assert.equal(flight.sample, 1);
  assert.ok(!flight.scooping && flight.trimming);
  assert.ok(input.held('KeyQ'));
  assert.equal(input.held('KeyE'), false);
  assert.equal(input.press(2, 'KeyE', 10), false);
  input.advance(20);
  assert.ok(flight.trimming);
});

const pair = [[700, 'KeyW', 'KeyA'], [780, 'KeyA'], [100, 'Space'],
  [1400, 'KeyD', 'KeyS'], [1560, 'KeyD'], [100, 'Space']];
const trace = [...pair, [1400, 'KeyW'], [1000, 'Space']];
const dive = [...trace, [7500, 'KeyE'], [5500, 'Space'], [8000, 'KeyQ']];

test('last signal completes a full relay, trace, dive and escape using pilot controls', () => {
  const flight = missionFlight(nextMission(saturn));
  pilot(flight, dive);
  assert.equal(flight.result, 'Signal saved');
  assert.equal(flight.data, 1);
  assert.ok(flight.fleet > flight.elapsed && flight.fleet < DEPARTURE);
  assert.equal(medal(lastSignal, signalScore(flight)), 'Gold');
  assert.equal(pilotLog(() => fakeStorage()).record(lastSignal, flight, false).medal, 'Gold');
});

test('last signal requires two separated drops and the earlier image, which can change sides', () => {
  const empty = missionFlight(lastSignal);
  pilot(empty, [[1500, 'Space']]);
  assert.equal(empty.first, null);
  const placed = missionFlight(lastSignal);
  pilot(placed, pair);
  assert.equal(placed.stage, 'trace');
  const [left, right] = images(placed);
  assert.ok(left.delay > right.delay);
  const cue = signalInstruments(placed);
  assert.deepEqual(cue.metrics.slice(2).map(([label, value]) => [label, value]),
    [['Left', left.delay], ['Right', right.delay]]);
  assert.ok(offset(placed, right) > APERTURE);
  const reverse = missionFlight(lastSignal);
  pilot(reverse, pair.map(([t, ...keys]) => [t, ...keys.map(k =>
    ({ KeyW: 'KeyS', KeyS: 'KeyW', KeyA: 'KeyD', KeyD: 'KeyA' })[k] ?? k)]));
  const [west, east] = images(reverse);
  assert.ok(west.delay < east.delay);
  const wrong = missionFlight(lastSignal);
  const input = pilot(wrong, [...pair, [2900, 'KeyA'], [1000, 'Space']]);
  assert.equal(wrong.result, 'Delayed echo');
  assert.ok(input.retry());
  assert.equal(wrong.stage, 'trace');
  assert.equal(wrong.lock, 0);
});

test('last signal trades data quality for time, and forecasts the return burn', () => {
  const shallow = missionFlight(lastSignal);
  const close = missionFlight(lastSignal);
  pilot(shallow, [...trace, [4500, 'KeyE'], [4000, 'Space']]);
  pilot(close, [...trace, [7500, 'KeyE'], [4000, 'Space']]);
  assert.ok(close.data > shallow.data && close.detail > shallow.detail);
  assert.ok(dilation(close.dive) > dilation(shallow.dive));
  assert.ok(reserve(close) < reserve(shallow));
  const budget = reserve(close);
  pilot(close, [[8000, 'KeyQ']]);
  assert.equal(close.result, 'Signal saved');
  assert.ok(Math.abs(close.fleet - (DEPARTURE - budget)) < 1e-8);
  assert.ok(returnCost(7.5) > 7.5);
});

test('last signal loses the orbit at the plunge limit or misses the departing ship', () => {
  const lost = missionFlight(lastSignal);
  pilot(lost, [...trace, [10000, 'KeyE']]);
  assert.equal(lost.result, 'Orbit lost');
  assert.equal(lost.dive, MAX_DIVE);
  const late = missionFlight(lastSignal);
  const input = pilot(late, [...trace, [8500, 'KeyE'], [20000, 'Space']]);
  assert.equal(late.result, 'Missed escape');
  assert.ok(Math.abs(reserve(late)) < 1e-8);
  assert.ok(input.retry());
  assert.ok(reserve(late) > 0);
  pilot(late, [[9000, 'KeyQ']]);
  assert.equal(late.result, 'Signal saved');
  const idle = missionFlight(lastSignal);
  pilot(idle, [[55000, 'KeyW']]);
  assert.equal(idle.result, 'Ship departed');
  assert.equal(idle.fleet, DEPARTURE);
});

test('last signal only downloads in range and can escape with partial data', () => {
  const edge = missionFlight(lastSignal);
  pilot(edge, [...trace, [3000, 'KeyE'], [2000, 'Space']]);
  assert.equal(edge.data, 0);
  assert.match(signalInstruments(edge).message, /dive/);
  const partial = missionFlight(lastSignal);
  pilot(partial, [...trace, [6500, 'KeyE'], [3300, 'Space'], [7000, 'KeyQ']]);
  assert.equal(partial.result, 'Signal saved');
  assert.ok(partial.data > 0.5 && partial.data < 1);
  assert.equal(medal(lastSignal, signalScore(partial)), 'Bronze');
});

test('last signal credits only the in-range portion of a scan in either direction', () => {
  const flight = missionFlight(lastSignal);
  pilot(flight, trace);
  const burn = { forward: 1, brake: true };
  flight.dive = LINK_DIVE - 0.004;
  step(flight, burn, 0.004);
  assert.equal(flight.data, 0);
  const inbound = { ...flight, dive: LINK_DIVE - 0.004 };
  const outbound = { ...flight, dive: LINK_DIVE + 0.004 };
  step(inbound, burn, 0.008);
  step(outbound, { forward: -1, brake: true }, 0.008);
  assert.ok(inbound.data > 0 && inbound.receiving);
  assert.ok(Math.abs(inbound.data - outbound.data) < 1e-12);
  assert.ok(!outbound.receiving);
  inbound.data = 0.99999;
  step(inbound, { brake: true });
  assert.equal(inbound.data, 1);
  assert.ok(!inbound.receiving);
});

const adjacent = [[100, 'Space'], [100, 'Space']];
const opposite = [[100, 'Space'], [100, 'KeyD'], [100, 'KeyD'], [100, 'KeyD'], [100, 'Space']];
const flyPast = [[100, 'Space'], [9000]];

test('mountain burns both engines together and flies the forecast through the gold ring', () => {
  const flight = missionFlight(mountain);
  const input = pilot(flight, [...adjacent, [3500, 'KeyQ', 'KeyE']]);
  assert.ok(flight.firingQ && flight.firingE);
  assert.ok(Math.abs(flight.fuelQ - 0.3) < 1e-10);
  assert.equal(flight.fuelQ, flight.fuelE);
  const forecast = encounter(flight);
  assert.ok(!forecast.hit && forecast.error < BONUS.radius);
  assert.match(mountainInstruments(flight).message, /gold ring/);
  const committed = { ...flight };
  pilot(flight, flyPast, input);
  assert.ok(completed(flight));
  assert.equal(flight.clearance, forecast.miss);
  assert.equal(medal(mountain, mountainScore(flight)), 'Gold');
  assert.match(mountainReport(flight), /1763 km/);
  const review = input.review();
  review.seek(review.chapters.find(chapter => chapter.label === 'Encounter').index);
  const closest = review.frame.flight;
  assert.equal(closest.coast, APPROACH);
  assert.equal(flyby(closest).time, forecast.time);
  assert.equal(flyby(closest).altitude, flight.clearance);
  assert.ok(flyby(flight).altitude > flight.clearance);
  assert.ok(mountainScore({ ...flight, fuelQ: 0 }) < mountainScore(flight));
  assert.ok(input.takeOver(review.index));
  assert.equal(input.press('KeyQ', 'KeyQ', 0), false);
  pilot(flight, [[100, 'Space'], [3000]], input);
  assert.equal(flight.clearance, encounter(committed).miss);
});

test('mountain opposite engines cancel simultaneous burns but win half a turn apart', () => {
  const crash = missionFlight(mountain);
  const input = pilot(crash, [...opposite, [4000, 'KeyQ', 'KeyE'], ...flyPast]);
  assert.equal(crash.result, 'Earth impact');
  assert.equal(crash.clearance, 0);
  assert.equal(crash.fuelQ + crash.fuelE, 0);
  assert.ok(Math.abs(crash.x - mountain.start.x) < 1e-8);
  assert.ok(Math.abs(crash.y - mountain.start.y) < 1e-8);
  assert.ok(input.retry());
  assert.equal(crash.stage, 'deflect');
  assert.ok(crash.fuelQ > 2.5);
  const flight = missionFlight(mountain);
  pilot(flight, [...opposite, [3200, 'KeyQ'], [5800], [3200, 'KeyE'], ...flyPast]);
  assert.ok(completed(flight));
  assert.ok(flight.clearance > 1500);
});

test('mountain retry skips the time spent waiting for automatic commit with empty tanks', () => {
  const flight = missionFlight(mountain);
  const input = pilot(flight, [...opposite, [4000, 'KeyQ', 'KeyE'], [30000]]);
  assert.equal(flight.result, 'Earth impact');
  assert.ok(input.retry());
  assert.equal(flight.stage, 'deflect');
  assert.ok(flight.fuelQ > 2.5 && flight.fuelE > 2.5);
  assert.ok(input.enabled('KeyQ') && input.enabled('KeyE'));
});

test('mountain placement and commit count taps shorter than the clock resolution', () => {
  const flight = missionFlight(mountain);
  const input = flightInput(flight);
  for (const [i, key] of ['KeyW', 'KeyD', 'Space', 'Space', 'Space'].entries()) {
    const now = i * 20;
    assert.ok(input.press(key, key, now));
    assert.ok(input.release(key, now));
    input.advance(now + 20);
  }
  assert.equal(flight.spin, 1);
  assert.equal(flight.q, 1);
  assert.equal(flight.e, 2);
  assert.equal(flight.stage, 'coast');
});

test('mountain blocks occupied sockets and lets a pilot rewind an impact to change the burns', () => {
  const flight = missionFlight(mountain);
  const input = pilot(flight, [[100, 'Space'], [100, 'KeyA'], [100, 'Space']]);
  assert.equal(flight.e, null);
  assert.match(mountainInstruments(flight).message, /free socket/);
  pilot(flight, [[100, 'KeyD'], [100, 'Space'], ...flyPast], input);
  assert.equal(flight.result, 'Earth impact');
  const review = input.review();
  review.seek(review.chapters.find(chapter => chapter.label === 'Deflect').index);
  assert.ok(input.takeOver(review.index));
  assert.equal(flight.clearance, null);
  assert.equal(flight.coast, 0);
  pilot(flight, [[3200, 'KeyQ', 'KeyE'], ...flyPast], input);
  assert.ok(input.retried && completed(flight));
  assert.equal(pilotLog().record(mountain, flight, input.retried), null);
});

test('mountain handles direct, grazing and near-grazing contact inside a partial tick', () => {
  for (const x of [0, 6375 - 1e-7, 6375, 6375 + 1e-7]) {
    const flight = { ...missionFlight(mountain), stage: 'coast', coast: APPROACH - 0.002, x, y: 0 };
    const forecast = encounter(flight);
    assert.ok(flyby(flight).altitude > 0);
    step(flight);
    assert.equal(flight.stage, 'encounter');
    assert.equal(flight.coast, APPROACH);
    assert.equal(forecast.hit, x <= 6375);
    assert.equal(flight.clearance, Math.max(0, x - 6375));
    assert.ok(Math.abs(flyby(flight).altitude - flight.clearance) < 1e-9);
  }
});

test('mountain reverse and rapid spin reward different socket and burn schedules', () => {
  for (const [spin, keys] of [
    [1, [[100, 'KeyW'], [100, 'KeyD'], [100, 'KeyD'], ...adjacent, [3350, 'KeyQ', 'KeyE']]],
    [2, [[100, 'KeyS'], [100, 'KeyA'], ...adjacent, [1800, 'KeyQ', 'KeyE'], [4650], [1700, 'KeyQ', 'KeyE']]],
  ]) {
    const flight = missionFlight(mountain);
    pilot(flight, [...keys, ...flyPast]);
    assert.equal(flight.spin, spin);
    assert.ok(completed(flight));
    assert.equal(missionFlight(mountain).spin, 0);
  }
});

test('flight recorder scrubs from docking back through both gates and the launch', () => {
  const flight = missionFlight(runway);
  const input = pilot(flight, [...ascent, ...longApproach]);
  const result = { ...flight };
  const review = input.review();
  assert.deepEqual(review.frame.flight, missionFlight(runway));
  assert.deepEqual(review.chapters.map(event => event.label),
    ['Runway', 'Climb', 'Insertion', 'Orbit', 'Gate 1 clear', 'Gate 2 · Dock', 'Docked']);
  review.seek(review.last);
  assert.deepEqual(review.frame.flight, result);
  assert.equal(input.takeOver(review.index), false);
  for (const gate of [2, 1]) {
    const { index } = review.chapters[3 + gate];
    review.seek(index);
    assert.equal(review.frame.flight.gateIndex, gate);
    assert.equal(review.frame.flight.range, runway.gates[gate - 1].range);
    review.seek(index - 1);
    assert.equal(review.frame.flight.gateIndex, gate - 1);
  }
  review.seek(review.chapters[3].index);
  assert.equal(review.frame.flight.orbitTime, review.frame.flight.elapsed);
  review.seek(review.chapters[1].index);
  assert.equal(review.frame.flight.stage, 'climb');
  assert.deepEqual(flight, result);
  assert.equal(input.retried, false);
  assert.ok(input.takeOver(review.index));
  assert.equal(flight.gates, runway.gates);
  assert.equal(flight.gateIndex, 0);
  assert.equal(flight.orbitTime, 0);
});

test('flight recorder pauses, seeks and replays a failure without disturbing the debrief', () => {
  const flight = missionFlight(home);
  const input = pilot(flight, [[4200, 'KeyQ'], [4000, 'KeyE']]);
  const original = { ...flight };
  input.pause(8200);
  const review = input.review();
  assert.equal(review.playing, false);
  review.toggle(100);
  assert.ok(review.advance(1100, 0.5));
  assert.ok(Math.abs(review.frame.flight.elapsed - 0.5) < 0.11);
  assert.deepEqual(review.frame.commands, ['KeyQ']);
  review.toggle(1100);
  assert.equal(review.advance(2000), false);
  review.toggle(3000);
  review.seek(review.chapters[1].index);
  assert.equal(review.playing, false);
  assert.equal(review.frame.flight.stage, 'burn');
  assert.equal(review.frame.flight.burn, 0);
  review.toggle(4000);
  review.advance(5300, 4);
  assert.equal(review.index, review.last);
  assert.equal(review.playing, false);
  assert.deepEqual(review.frame.flight, original);
  assert.equal(original.result, 'Burn too long');
  review.toggle(5400);
  assert.equal(review.index, 0);
  assert.equal(input.review().index, 0);
  assert.deepEqual(flight, original);
  assert.equal(input.running, false);
  assert.ok(input.retry());
  assert.equal(flight.stage, 'burn');
});

test('flight recorder replaces the abandoned future and bounds Retry at the takeover', () => {
  const flight = missionFlight(home);
  const input = pilot(flight, [[4200, 'KeyQ'], [4000, 'KeyE']]);
  const review = input.review();
  review.seek(review.last - 3);
  assert.ok(input.takeOver(review.index));
  assert.equal(input.review(), null);
  assert.ok(input.waitingForRetry && input.retried);
  assert.equal(input.held('KeyE'), false);
  assert.ok(input.enabled('Space'));
  assert.equal(input.press(null, 'KeyQ', 8000), false);
  assert.equal(input.advance(10000), false);
  assert.deepEqual(flight, review.frame.flight);
  pilot(flight, [[5000, 'KeyE']], input);
  assert.ok(input.retrySeconds() < 0.5);
  assert.ok(input.retry());
  assert.deepEqual(flight, review.frame.flight);
  pilot(flight, [[1000, 'KeyE']], input);
  assert.ok(input.takeOver(0));
  assert.deepEqual(flight, missionFlight(home));
  pilot(flight, [...deorbit, [9000]], input);
  const second = input.review();
  assert.deepEqual(second.chapters.map(event => event.label), ['Undock', 'Burn', 'Entry', 'Heat shield lost']);
  assert.ok(input.retried);
});

test('flight recorder practice cannot replace a record even with a faster successful flight', () => {
  const log = pilotLog(() => fakeStorage());
  const flight = missionFlight(final);
  const finish = [[1000, 'KeyE'], [800, 'KeyQ'], [1400]];
  const input = pilot(flight, [[1000, 'Space'], ...finish]);
  const score = log.record(final, flight, input.retried);
  assert.ok(score.improved);
  assert.ok(input.takeOver(0));
  pilot(flight, finish, input);
  assert.ok(completed(flight) && flight.elapsed < score.time);
  assert.equal(log.record(final, flight, input.retried), null);
  assert.equal(log.best(final), score.time);
  assert.equal(input.retry(), false);
  assert.equal(input.review().chapters.at(-1).label, 'Docked');
});

test('flight recorder captures route changes even within a single control stage', () => {
  for (const [mission, commands] of [[saturn, [...sampleStorm, ...ringFlight, hook]], [lastSignal, dive]]) {
    const flight = missionFlight(mission);
    const review = pilot(flight, commands).review();
    assert.deepEqual(review.chapters.slice(0, -1).map(event => event.label.toLowerCase()), mission.route);
    review.seek(review.chapters.at(-2).index);
    assert.equal(review.frame.flight.result, null);
    if (mission === saturn) assert.ok(review.frame.flight.breakout);
    else assert.ok(review.frame.flight.data >= 0.5);
  }
});

test('flight recorder bounds long holds while preserving landmarks and recent full detail', () => {
  const flight = missionFlight(home);
  const recorder = flightRecorder(flight, () => []);
  for (let tick = 1; tick <= 18000; tick++) {
    flight.elapsed = tick / 10;
    if (tick === 17950) flight.stage = 'burn';
    recorder.record();
  }
  flight.elapsed += 0.002;
  flight.result = 'Burn too long';
  recorder.record();
  const review = recorder.review();
  assert.ok(review.last < 4096);
  assert.equal(review.frame.flight.elapsed, 0);
  assert.deepEqual(review.chapters.map(event => event.elapsed), [0, 1795, flight.elapsed]);
  review.seek(review.last);
  assert.deepEqual(review.frame.flight, flight);
  assert.ok(Math.abs(recorder.retryPoint().seconds - 3) < 0.11);
});

test('expedition medals follow real flights and remain separate from personal bests and practice', () => {
  const storage = fakeStorage();
  const journey = expedition(() => storage);
  const log = pilotLog(() => storage);
  const attempt = journey.start();
  const departure = missionFlight(runway);
  const input = pilot(departure, [[5500, 'KeyE', 'KeyA']]);
  const settle = () => attempt.finish(departure, input.retried, log.record(runway, departure, input.retried));
  settle();
  input.review().seek(0);
  settle();
  assert.ok(input.retry());
  pilot(departure, [[5500, 'KeyE', 'KeyA']], input);
  assert.ok(departure.result);
  settle();
  assert.ok(input.takeOver(0));
  pilot(departure, [...ascent, ...longApproach], input);
  assert.ok(completed(departure));
  settle();
  assert.equal(log.best(runway), null);
  assert.deepEqual(journey.run.log, [{ id: 'runway', result: 'Failed' }]);

  log.record(runway, { result: 'Docked', elapsed: 57 }, false);
  assert.deepEqual(expedition(() => storage).run, journey.run);
  for (const [mission, commands] of [
    [runway, [...ascent, ...longApproach]], [moon, descent], [saturn, [...sampleStorm, ...ringFlight, hook]],
    [lastSignal, dive], [home, [...touchdown, [12000, 'Space']]],
  ]) {
    const leg = journey.launch(mission.id);
    const flight = missionFlight(mission);
    const controls = pilot(flight, commands);
    const award = log.record(mission, flight, controls.retried);
    leg.finish(flight, controls.retried, award);
    assert.equal(journey.run.log.at(-1).result, award.medal);
    if (mission === moon) journey.skipHalo();
  }
  assert.equal(journey.run.status, 'complete');
  assert.equal(journey.run.spares, 1);
  journey.start();
  assert.equal(pilotLog(() => storage).best(runway), 57);
});
