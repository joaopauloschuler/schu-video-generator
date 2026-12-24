import assert from 'node:assert/strict';
import test from 'node:test';
import { newFlight } from './flight.mjs';
import { debrief } from './guidance.mjs';
import { flightInput } from './input.mjs';
import { MISSIONS, medal, missionFlight, nextMission, pilotLog } from './missions.mjs';

const [kestrel, final, drift, rendezvous, halo, slalom] = MISSIONS;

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

test('the original approach opens the campaign and each mission has a distinct replay', () => {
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

for (const [mission, commands] of [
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
