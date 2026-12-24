import assert from 'node:assert/strict';
import test from 'node:test';
import { newFlight, step } from './flight.mjs';
import { ORBIT_ALTITUDE, ORBIT_SPEED, departureCue } from './departure.mjs';
import { LANDING } from './return.mjs';
import { returnInstruments } from './return-guidance.mjs';
import { debrief } from './guidance.mjs';
import { flightInput } from './input.mjs';
import { MISSIONS, medal, missionFlight, nextMission, pilotLog } from './missions.mjs';

const [runway, home, kestrel, final, drift, rendezvous, halo, slalom] = MISSIONS;
const takeoff = [[4500, 'KeyE'], [1000, 'KeyW']];
const ascent = [...takeoff, [18500], [1500, 'Space'], [12500]];

// Exercise actual holds, releases and coasts. Advance in chunks within the frame cap.
function pilot(flight, commands) {
  const input = flightInput(flight);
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
    pilot(attempt, [[500, 'KeyE']]);
    assert.notDeepEqual(attempt, start);
    assert.deepEqual(missionFlight(mission), start);
    assert.equal(nextMission(mission), MISSIONS[index + 1]);
  });
});

test('rotation needs speed and pitch, and full power alone runs off the far end', () => {
  const flight = missionFlight(runway);
  pilot(flight, [[2000, 'KeyW', 'KeyE']]);
  assert.equal(flight.stage, 'runway');
  assert.equal(flight.pitch, 0);
  const input = pilot(flight, [[15000, 'KeyE']]);
  assert.equal(flight.result, 'Runway overrun');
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
  [runway, [...ascent, [1000, 'KeyD'], [1000, 'KeyW'], [1000, 'Space'],
    [6000, 'KeyE'], [4300], [5800, 'KeyQ'], [1200]]],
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
  for (let t = 100; t <= 4100; t += 250) input.advance(t);
  assert.equal(flight.stage, 'burn');
  assert.equal(input.held('KeyQ'), false);
  assert.match(returnInstruments(flight).message, /Hold E/);
  input.press('KeyE', 'KeyE', 4100);
  for (let t = 4350; t <= 7100; t += 250) input.advance(t);
  assert.match(returnInstruments(flight).message, /Release E/);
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

test('entry requires heat management, and final approach needs alignment, airbrake, flare and rollout', () => {
  for (const [commands, result] of [
    [[...deorbit, [9000]], 'Heat shield lost'],
    [[...entry, [25000]], 'Fast landing'],
    [[...entry, [3000, 'KeyA'], [18000, 'KeyQ']], 'Missed runway'],
    [[...approach, [15000]], 'Hard landing'],
    [[...touchdown, [30000]], 'Runway overrun'],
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
