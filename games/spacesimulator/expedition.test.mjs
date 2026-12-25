import assert from 'node:assert/strict';
import test from 'node:test';
import { expedition } from './expedition.mjs';

const key = 'schu-space-simulator/expedition';
function checkpoint() {
  let data;
  return () => ({
    getItem: name => name === key ? data : null,
    setItem(name, json) {
      if (name === key) data = json;
    },
  });
}

function clear(attempt, medal = 'Silver') {
  attempt.finish({ result: 'Docked' }, false, { medal });
}

function fail(attempt) {
  attempt.finish({ result: 'Missed gate' }, false, null);
}

test('every expedition fork locks at launch, restores and leads back to Runway 36', () => {
  for (const second of ['rescue', 'lunar']) {
    for (const third of ['jupiter', 'saturn']) {
      for (const fourth of ['signal', 'mountain']) {
        const storage = checkpoint();
        let trip = expedition(storage);
        clear(trip.start());
        for (const id of [second, third, fourth, 'return']) {
          assert.equal(trip.run.chosen, null);
          trip = expedition(storage);
          assert.equal(trip.launch('slalom'), null);
          trip.launch(id);
          trip = expedition(storage);
          assert.equal(trip.run.chosen, id);
          if (id === second) assert.equal(trip.launch(id === 'rescue' ? 'lunar' : 'rescue'), null);
          clear(trip.launch(id));
          if (id === second) trip.skipHalo();
        }
        assert.equal(trip.run.status, 'complete');
        assert.equal(trip.run.spares, 2);
        assert.equal(trip.launch('return'), null);
        assert.equal(trip.run.log[2].result, 'Skipped');
        assert.deepEqual(trip.run.log.map(entry => entry.id), ['runway', second, 'halo', third, fourth, 'return']);
        assert.deepEqual(expedition(storage).run, trip.run);
      }
    }
  }
});

test('a Halo failure is free, a medal adds one spare and neither can be replayed', () => {
  for (const success of [false, true]) {
    const storage = checkpoint();
    const trip = expedition(storage);
    clear(trip.start());
    clear(trip.launch('rescue'));
    const halo = trip.launch('halo');
    trip.skipHalo();
    assert.equal(trip.run.chosen, 'halo');
    if (success) clear(halo, 'Bronze');
    else fail(halo);
    clear(halo);
    trip.skipHalo();
    assert.equal(trip.run.log.at(-1).result, success ? 'Bronze' : 'Failed');
    assert.equal(trip.run.spares, success ? 3 : 2);
    assert.equal(trip.launch('halo'), null);
    assert.deepEqual(expedition(storage).run, trip.run);
    assert.ok(trip.launch('saturn'));
  }
});

test('only fresh official failures cost spares and the next failure at zero ends the run', () => {
  const storage = checkpoint();
  let trip = expedition(storage);
  const old = trip.start();
  const current = trip.launch('runway');
  fail(old);
  current.finish({ result: null }, false, null);
  current.finish({ result: 'Docked' }, true, { medal: 'Gold' });
  current.finish({ result: 'Missed port' }, true, null);
  assert.equal(trip.run.log.length, 0);
  clear(current);
  for (const left of [1, 0]) {
    const attempt = trip.launch('lunar');
    fail(attempt);
    fail(attempt);
    clear(attempt);
    trip = expedition(storage);
    assert.equal(trip.run.spares, left);
    assert.equal(trip.run.status, 'active');
    assert.equal(trip.launch('rescue'), null);
  }
  fail(trip.launch('lunar'));
  assert.equal(trip.run.status, 'lost');
  assert.equal(trip.run.spares, 0);
  assert.equal(trip.launch('lunar'), null);
  assert.deepEqual(expedition(storage).run, trip.run);
  trip.start();
  assert.equal(trip.run.spares, 2);
  assert.equal(trip.run.log.length, 0);
});

test('checkpoint validation rejects corrupt, out-of-order and inconsistent routes', () => {
  const runway = { id: 'runway', result: 'Gold' };
  const failed = { id: 'runway', result: 'Failed' };
  const save = (log, chosen = null) => JSON.stringify({ version: 1, log, chosen });
  for (const value of [
    '{', 'null', '{"version":2,"chosen":"runway","log":[]}', '{}',
    save([]), save([null]), save([runway], 'return'), save([runway, runway]),
    save([{ ...runway, result: 'Skipped' }]), save([{ ...runway, result: 'Platinum' }]),
    save([failed]), save([failed, failed, failed, runway]), save([runway], ['rescue']),
  ]) {
    const trip = expedition(() => ({ getItem: () => value }));
    assert.equal(trip.run, null, value);
  }
});

test('blocked storage and write failures preserve the current route in memory', () => {
  function blocked() { throw new Error('Storage disabled'); }
  for (const storage of [blocked, () => ({ getItem: () => null, setItem: blocked })]) {
    const trip = expedition(storage);
    clear(trip.start());
    fail(trip.launch('rescue'));
    assert.equal(trip.saved, false);
    assert.equal(trip.run.spares, 1);
    assert.equal(trip.run.chosen, 'rescue');
  }
});
