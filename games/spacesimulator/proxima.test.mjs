import test from 'node:test';
import assert from 'node:assert/strict';
import { completed } from './flight.mjs';
import { CAPACITY } from './odyssey-flight.mjs';
import { proximaJourney } from './proxima.mjs';
import { PROXIMA_LEGS, proximaLeg, proximaLabels } from './proxima-legs.mjs';
import { PROXIMA_TRANSFER_STAGES } from './proxima-transfer.mjs';
import { PROXIMA_SURFACE_STAGES, safeProximaSurface } from './proxima-surface.mjs';
import { proximaSurfaceInstruments } from './proxima-surface-guidance.mjs';
import { dock, fly, launch, promptedCommand } from './journey-controls.test-helper.mjs';
import { crossToProxima } from './proxima-transfer.test-helper.mjs';
import { analyseProxima, buildProxima, landProxima, surveyProxima } from './proxima-surface.test-helper.mjs';

const KEY = 'schu-space-simulator/proxima';
function memory(text) {
  const writes = [];
  const storage = () => ({
    getItem(key) { assert.equal(key, KEY); return text ?? null; },
    setItem(key, value) { assert.equal(key, KEY); writes.push(value); text = value; },
  });
  return { writes, load: () => proximaJourney(storage) };
}

// Reuse the actual snapshot strings from a continuous run for the restoration tests.
let crossing;
function visit() {
  if (crossing) return crossing;
  const { load, writes } = memory();
  const trip = load();
  const session = trip.start(), { flight: f, input } = session;
  const hold = fly(session);
  function check(stage) {
    assert.equal(f.result, null);
    assert.equal(f.stage, stage);
    assert.equal(trip.checkpoint.stage, stage);
    assert.equal(trip.status, 'active');
    assert.ok(trip.saved && !completed(f));
  }
  check('runway');
  launch(hold);
  check('orbit');
  dock(hold);
  check('service');
  assert.ok(!input.enabled('Space'));
  hold(4100, 'E');
  assert.equal(f.propellant, CAPACITY);
  hold(0, ' ');
  check('proximaDrive');
  crossToProxima(hold);
  check('proximaDescent');
  assert.ok(f.kit && f.patched && f.earthYears > f.shipYears && f.beta === 0);
  landProxima(hold);
  check('proximaRover');
  assert.ok(!f.kit);
  buildProxima(hold);
  check('proximaRover');
  assert.equal(trip.checkpoint.base, 5);
  assert.equal(proximaLeg(f.stage, f).index, PROXIMA_LEGS.length);
  surveyProxima(hold);
  check('proximaStrip');
  assert.equal(trip.checkpoint.samples, 3);
  assert.equal(trip.checkpoint.landings, 1);
  analyseProxima(hold);
  check('proximaRover');
  assert.equal(trip.checkpoint.reports, 1);
  assert.equal(trip.checkpoint.samples, 0);
  crossing = { session, writes, hold, trip, text: stage => writes.find(text => JSON.parse(text).flight.stage === stage) };
  return crossing;
}

test('Runway 36 to the first field report saves recoverable poses throughout the crossing', () => {
  const { writes } = visit();
  const stages = new Set(), builds = new Set(), samples = new Set();
  for (const text of writes) {
    const { flight } = JSON.parse(text);
    const trip = memory(text).load();
    assert.equal(trip.status, 'active', flight.stage);
    assert.ok(Object.isFrozen(trip.checkpoint));
    const { flight: f, input } = trip.resume();
    assert.deepEqual({ ...f, gates: undefined }, { ...flight, gates: undefined });
    assert.ok(!input.running && !input.retried);
    stages.add(f.stage);
    if (f.base !== undefined) {
      assert.ok(safeProximaSurface(f));
      builds.add(f.base);
      samples.add(f.samples);
    }
    const labels = proximaLabels(f);
    if (labels) for (const code of ['KeyW', 'KeyA', 'KeyS', 'KeyD', 'KeyQ', 'KeyE', 'Space']) {
      assert.equal(input.enabled(code), Object.hasOwn(labels, code) && !(f.stage === 'service' && code === 'Space'));
    }
  }
  assert.deepEqual([...stages], ['runway', 'orbit', 'service', ...PROXIMA_TRANSFER_STAGES, ...PROXIMA_SURFACE_STAGES]);
  assert.deepEqual([...builds], [0, 1, 2, 3, 4, 5]);
  assert.deepEqual([...samples], [0, 1, 3, 7]);
  assert.ok(writes.length < 35);
});

test('reload the first report and fly a second sortie using the live steering cues', () => {
  const trip = memory(visit().writes.at(-1)).load();
  const session = trip.resume(), { flight: f } = session, hold = fly(session);
  for (let i = 0; i < 1000 && !f.result && f.reports < 2; i++) {
    const { message } = proximaSurfaceInstruments(f);
    const [, action, key] = message.match(/(Tap|Hold|Turn) (Space|[ADWEQSR+])/) ?? [];
    hold(action === 'Tap' ? 0 : 250, promptedCommand(f, key));
  }
  assert.equal(f.result, null);
  assert.equal(trip.checkpoint.reports, 2, proximaSurfaceInstruments(f).message);
  assert.equal(trip.checkpoint.landings, 2);
  assert.equal(trip.status, 'active');
});

test('a press moves the shield once and untimed activations can share a frame', () => {
  const { flight: f, input } = memory(visit().text('proximaCruise')).load().resume();
  assert.ok(input.press('KeyA', 'KeyA', 0));
  assert.ok(!input.press('KeyA', 'KeyA', 100));
  input.advance(200);
  assert.equal(f.trimX, -1);
  assert.ok(input.press(null, 'KeyA', 200));
  assert.equal(f.trimX, -2);
  assert.ok(input.press(null, 'KeyD', 200) && input.press(null, 'KeyD', 200));
  assert.equal(f.trimX, 0);
});

test('a pointer scan during a climb saves once the aircraft levels out', () => {
  const { writes, load } = memory(visit().text('proximaFlight'));
  const trip = load(), { flight: f, input } = trip.resume();
  const pass = (1200 + f.y) / (3 * f.speed) * 1000;
  input.press('KeyW', 'KeyW', 0);
  input.release('KeyW', 0);
  for (let t = 200; t < pass - 400; t += 200) input.advance(t);
  input.press('KeyW', 'KeyW', pass - 400);
  input.advance(pass - 200);
  assert.ok(input.press(17, 'Space', pass));
  assert.ok(input.held('KeyW') && f.climb > 1 && f.samples === 1);
  assert.equal(writes.length, 0);
  input.release(17, pass);
  input.release('KeyW', pass);
  for (let t = 200; t <= 800; t += 200) input.advance(pass + t);
  assert.equal(writes.length, 1);
  assert.equal(load().checkpoint.samples, 1);
  input.pause(pass + 800, { saveSurvey: false });
  assert.equal(writes.length, 1);
});

test('failure, rewind and takeover during the automated brake preserve the official outpost', () => {
  const { session: { input, flight: f }, hold, trip, writes } = visit();
  const count = writes.length;
  hold(90000, 'D');
  assert.equal(f.result, 'Stellar flare');
  const review = input.review();
  const labels = review.chapters.map(c => c.label);
  for (const label of ['Propulsion', 'Dust shield', 'Coolant leak', 'Airlock', 'Dusk descent', 'Earth signal',
    'Airfield open', 'Survey flight 1', 'Ice fissure', 'Sun basin', 'Dusk spring', 'Field report 1']) {
    assert.ok(labels.includes(label), label);
  }
  let burn;
  for (let i = 0; i <= review.last; i++) {
    review.seek(i);
    if (review.frame.flight.stage === 'proximaBrake' && review.frame.flight.brakeRange) { burn = i; break; }
  }
  assert.ok(input.takeOver(burn) && input.waitingForRetry && input.enabled('Space'));
  hold(6100, ' ');
  assert.equal(f.stage, 'proximaDescent');
  landProxima(hold);
  buildProxima(hold);
  assert.equal(f.base, 5);
  input.pause(0);
  assert.equal(writes.length, count);
  assert.equal(trip.resume().flight.reports, 1);
});

test('stale tabs, obsolete controls and failed attempts cannot replace the checkpoint', () => {
  const { load, writes } = memory(visit().text('proximaDrive'));
  const old = load(), stale = old.resume(), trip = load();
  const abandoned = trip.resume(), session = trip.resume();
  fly(session)(2100, ' ');
  assert.equal(session.flight.result, 'Module collision');
  assert.ok(session.input.retry());
  crossToProxima(fly(session));
  assert.equal(writes.length, 0);
  crossToProxima(fly(trip.resume()));
  const count = writes.length;
  for (const other of [abandoned, stale]) crossToProxima(fly(other));
  assert.equal(writes.length, count);
  assert.equal(load().checkpoint.stage, 'proximaDescent');
  assert.ok(!old.saved);
});

test('invalid docking, transit, landing and fieldwork records cannot unlock progress', () => {
  const { text, writes } = visit();
  for (const [stage, changes] of [
    ['runway', { destination: 'titan' }], ['service', { x: 1 }], ['proximaDrive', { propellant: 1 }],
    ['proximaBeam', { kit: false }], ['proximaCruise', { beta: 1 }], ['proximaReturn', { patched: false }],
    ['proximaDescent', { altitude: 0 }], ['proximaRadio', { base: 5 }], ['proximaStrip', { surveyY: 0 }],
    ['proximaFlight', { altitude: 1 }], [null, { reports: 99 }], [null, { extra: true }], [null, { result: 'Landed' }],
  ]) {
    const data = JSON.parse(stage ? text(stage) : writes.at(-1));
    Object.assign(data.flight, changes);
    assert.ok(!completed(data.flight));
    assert.equal(memory(JSON.stringify(data)).load().status, 'new', stage);
  }
  assert.equal(memory('{"version":1,"status":"complete"}').load().status, 'new');
});
