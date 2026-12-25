import test, { before } from 'node:test';
import assert from 'node:assert/strict';
import { brakeForecast, brakeProjection, completed, step } from './flight.mjs';
import { MISSIONS, pilotLog } from './missions.mjs';
import { odyssey } from './odyssey.mjs';
import { marsJourney } from './mars.mjs';
import { MARS_LEGS, marsLabels, marsLeg } from './mars-legs.mjs';
import { DAY, MARS_TRANSFER_CAPACITY } from './mars-transfer.mjs';
import { MARS_RCS } from './mars-flight.mjs';
import { sampleAboard } from './mars-drone.mjs';
import { debrief, rewindCue } from './guidance.mjs';
import { journeyFuel, odysseyDetail, odysseyInstruments, sampleStatus } from './odyssey-guidance.mjs';
import { fly, launch, dock, reentry, touchdown } from './journey-controls.test-helper.mjs';

function flyRoundTrip() {
  const saves = new Map();
  const trip = marsJourney(() => ({
    getItem: () => null,
    setItem(key, text) {
      const data = JSON.parse(text);
      saves.set(data.flight?.stage ?? data.status, text);
    },
  }));
  const attempt = trip.start();
  const { flight, input } = attempt;
  const hold = fly(attempt);
  const tap = (key = ' ', count = 1) => {
    for (let i = 0; i < count; i++) hold(0, key);
  };
  function stage(name) {
    assert.equal(flight.result, null);
    assert.equal(flight.stage, name);
    assert.equal(trip.checkpoint.stage, name);
    assert.ok(trip.saved && !completed(flight));
    assert.ok(!input.held('Space') && !input.held('KeyE'));
    const labels = marsLabels(flight);
    if (labels) {
      for (const code of ['KeyW', 'KeyA', 'KeyS', 'KeyD', 'KeyQ', 'KeyE', 'Space']) {
        assert.equal(input.enabled(code), Object.hasOwn(labels, code) && (name !== 'service' || code !== 'Space'));
      }
    }
  }

  function transfer(prefix) {
    stage(prefix + 'Node');
    tap('A', 4);
    tap();
    stage(prefix + 'Coast');
    tap();
    assert.ok(flight.showTrajectory);
    tap('Q');
    tap('E');
    hold(11500);
    stage(prefix + 'Trim');
    tap(prefix === 'home' ? 'D' : 'A', 4);
    tap();
    stage(prefix + 'Final');
    hold(11500);
    stage(prefix + 'Approach');
    tap();
  }

  stage('runway');
  launch(hold);
  stage('orbit');
  dock(hold);
  stage('service');
  hold(4200, 'E');
  assert.equal(flight.propellant, MARS_TRANSFER_CAPACITY);
  assert.ok(flight.kit);
  tap();
  transfer('mars');
  stage('marsEntry');
  const reserve = flight.propellant;
  hold(20000, 'A');
  tap();
  assert.equal(flight.stage, 'marsChute');
  assert.ok(!input.enabled('Space'));
  hold(16000);
  stage('marsDescent');
  hold(3000, 'W');
  hold(2000, 'A');
  hold(5200);
  hold(8000, 'E');
  stage('droneOut');
  assert.ok(!flight.kit && flight.marsLanded);
  hold(10000, 'W');
  hold(5600, 'D');
  hold(3500, ' ');
  stage('droneLand');
  tap();
  assert.ok(flight.droneLanding);
  hold(2200);
  stage('droneDrill');
  for (let i = 0; i < 6; i++) {
    hold(1000, ' ');
    hold(700);
  }
  stage('droneBack');
  assert.ok(flight.sampleSealed && !flight.sampleDelivered);
  hold(12000, 'S');
  hold(6100, 'A');
  hold(3000, ' ');
  stage('marsLift');
  assert.ok(sampleAboard(flight));
  hold(5000, 'E');
  tap();
  assert.equal(flight.stage, 'marsClimb');
  assert.ok(!input.enabled('Space'));
  hold(15100);
  stage('marsOrbit');
  tap();
  stage('marsDock');
  const { landerFuel, condition } = flight;
  assert.ok(landerFuel >= MARS_RCS);
  assert.equal(flight.range, 20);
  hold(1000, 'A');
  hold(1000, 'W');
  hold(1000, ' ');
  hold(2000, 'E');
  hold(3000);
  hold(1800, 'Q');
  hold(500);
  assert.equal(flight.propellant, reserve);
  assert.ok(flight.landerFuel < landerFuel && flight.condition < condition);
  transfer('home');
  stage('entry');
  assert.equal(flight.burn, flight.entryBurn);
  assert.ok(flight.missionTime > 500 * DAY);
  reentry(hold);
  assert.equal(flight.stage, 'glide');
  touchdown(hold);
  assert.equal(flight.stage, 'rollout');
  assert.ok(flight.speed > 0 && !completed(flight));
  assert.equal(trip.checkpoint.stage, 'entry');
  hold(12000, ' ');
  assert.ok(completed(flight) && sampleAboard(flight));
  assert.equal(flight.speed, 0);
  assert.equal(trip.status, 'complete');
  assert.equal(trip.resume(), null);
  assert.equal(pilotLog().record(MISSIONS[0], flight, false), null);
  return { ...attempt, trip, saves };
}

// Fly once. All failure and recovery cases read independent copies of these saves.
let attempt;
before(() => { attempt = flyRoundTrip(); });

function reload(stage, changes = {}) {
  const data = JSON.parse(attempt.saves.get(stage));
  Object.assign(data.flight, changes);
  return marsJourney(() => ({ getItem: () => JSON.stringify(data) }));
}

test('fly a continuous Mars sample return and reload every official handoff', () => {
  const { saves } = attempt;
  assert.equal(saves.size, 24);
  for (const [name, text] of saves) {
    const trip = marsJourney(() => ({ getItem: () => text }));
    if (name === 'complete') {
      assert.equal(trip.status, 'complete');
      continue;
    }
    const restored = trip.resume();
    assert.equal(restored?.flight.stage, name);
    assert.deepEqual(restored.flight, trip.checkpoint);
    assert.ok(!restored.input.running && Object.isFrozen(trip.checkpoint) && Object.isFrozen(trip.checkpoint.gates));
  }
});

test('Mars recorder chapters use the live instruments, help and active fuel tank', () => {
  const review = attempt.input.review();
  for (const { index, label } of review.chapters) {
    review.seek(index);
    const { flight } = review.frame;
    const { stage } = flight;
    const cue = odysseyInstruments(flight);
    const detail = odysseyDetail(flight);
    assert.doesNotMatch(JSON.stringify([cue, detail, sampleStatus(flight)]), /moon|seismic|rover|NaN|undefined/i, label);
    if (marsLabels(flight)) {
      assert.equal(cue.metrics.length, 4, label);
      assert.ok(cue.message && detail, label);
    } else assert.equal(cue, null, label);
    if (stage === 'service') assert.equal(cue.metrics[1][3], MARS_TRANSFER_CAPACITY + ' m/s');
    if (stage === 'marsDock') assert.match(detail, /orbiter/);
    if (stage === 'marsChute' || stage === 'marsClimb') assert.match(rewindCue(flight, cue).message, /Space/);
    const lander = [3, 4, 5].includes(marsLeg(stage).index);
    assert.equal(journeyFuel(flight), Math.floor(lander ? flight.landerFuel : flight.propellant) + ' m/s', label);
  }
  assert.equal(sampleStatus(reload('marsNode').checkpoint), 'Drone aboard');
  assert.equal(sampleStatus(reload('droneBack').checkpoint), 'Core sealed');
  assert.equal(sampleStatus(reload('entry').checkpoint), 'Core aboard');
  assert.match(odysseyDetail(review.frame.flight), /sealed 60 cm core/);
});

test('Mars debrief identifies the failing vehicle and uses local landing limits', () => {
  function detail(stage, result) {
    return odysseyDetail({ ...reload(stage).checkpoint, result });
  }
  assert.match(detail('marsEntry', 'Missed parachute'), /540 m\/s/);
  assert.match(detail('marsEntry', 'Mars shield lost'), /shield/);
  assert.match(detail('marsDock', 'Propellant depleted'), /lander/);
  assert.match(detail('entry', 'Sample missing'), /without the sealed core/);
  const landing = { ...reload('marsDescent').checkpoint, x: 7, y: 0, sink: 2.3 };
  const { caption, checks } = debrief(landing);
  assert.match(caption, /Mars lakebed/);
  assert.ok(checks.sink.exceeded && !checks.offset.exceeded);
  assert.equal(debrief(reload('marsDock').checkpoint).checks.closing.limit, '0.50');
});

test('one recorder follows the full trip and permits practice during both passive stages', () => {
  const { flight, input, trip } = attempt;
  const review = input.review();
  const labels = review.chapters.map(item => item.label);
  for (const [, stages] of MARS_LEGS) {
    for (const name of Object.values(stages)) if (name !== 'Port 03') assert.ok(labels.includes(name), name);
  }
  assert.equal(labels.filter(label => label.startsWith('Gate ')).length, 2);
  assert.equal(review.duration, flight.elapsed);
  const chapter = stage => review.chapters.find(item => item.label === marsLeg(stage).name);
  assert.ok(input.takeOver(chapter('marsClimb').index));
  assert.ok(input.enabled('Space') && !input.enabled('KeyE'));
  assert.ok(!('homeFuel' in flight));
  const hold = fly({ input });
  hold(10, ' ');
  hold(15100);
  assert.equal(flight.stage, 'marsOrbit');
  hold(0, ' ');
  hold(6000, 'E');
  assert.equal(flight.result, 'Missed port');
  assert.ok(input.takeOver(chapter('marsChute').index));
  assert.ok(!('sampleDelivered' in flight));
  assert.ok(input.enabled('Space') && !input.enabled('KeyA'));
  hold(10, ' ');
  hold(16000);
  assert.equal(flight.stage, 'marsDescent');
  assert.ok(input.retried && !trip.checkpoint && trip.status === 'complete');
});

test('unsafe reserves, invalid command states and corrupted samples cannot replace safe handoffs', () => {
  for (const [stage, changes] of [
    ['runway', { destination: 'moon' }], ['orbit', { propellant: 1 }], ['service', { kit: true }],
    ['marsNode', { windowOffset: 3 }], ['marsCoast', { warpIndex: -1 }], ['marsTrim', { trimStep: 1 }],
    ['marsFinal', { transferTime: 0 }], ['marsApproach', { burnIndex: 5 }],
    ['marsEntry', { entryStarted: true }], ['marsDescent', { descending: true }], ['marsDescent', { landerFuel: 0 }],
    ['droneOut', { droneX: 10 }], ['droneLand', { droneLanding: true }], ['droneDrill', { drillLocked: true }],
    ['droneBack', { sampleSealed: false }], ['marsLift', { sampleDelivered: false }],
    ['marsOrbit', { landerFuel: MARS_RCS }], ['marsDock', { landerFuel: MARS_RCS - 1 }],
    ['marsDock', { vx: 0.01 }], ['homeNode', { homeFuel: 0 }], ['homeCoast', { showTrajectory: true }],
    ['homeTrim', { missionTime: 0 }], ['homeFinal', { burnPilotTime: 1 }],
    ['homeApproach', { transferReserve: 1 }], ['entry', { coreDepth: 0 }], ['entry', { burn: 70 }],
  ]) assert.equal(reload(stage, changes).resume(), null, stage);
  for (const stage of ['marsCoast', 'marsTrim', 'marsApproach', 'droneOut', 'marsDock', 'homeFinal', 'entry']) {
    const { propellant } = reload(stage).checkpoint;
    assert.equal(reload(stage, { propellant: propellant + 1 }).status, 'new', stage);
  }
  assert.equal(marsJourney(() => ({ getItem: () => '{' })).resume(), null);
  const retry = reload('marsEntry');
  const failed = retry.resume();
  const hold = fly(failed);
  hold(100, 'A');
  hold(7000);
  assert.equal(failed.flight.result, 'Mars shield lost');
  assert.equal(retry.resume().flight.heat, 0);
  assert.ok(failed.input.retry());
  hold(20000, 'A');
  hold(0, ' ');
  hold(16000);
  assert.equal(failed.flight.stage, 'marsDescent');
  assert.equal(retry.checkpoint.stage, 'marsEntry');
});

test('orbital brake forecasts and failures draw only on the lander tank', () => {
  const trip = reload('marsDock');
  const { flight } = trip.resume();
  Object.assign(flight, { x: 0, y: 0, range: 0.01, closing: 0.4 });
  assert.equal(brakeForecast(flight).result, 'Docked');
  assert.equal(brakeProjection(flight).result, 'Docked');
  flight.landerFuel = 0.001;
  assert.equal(brakeForecast(flight).result, 'Propellant depleted');
  assert.equal(brakeProjection(flight), null);
  step(flight, { brake: true });
  assert.equal(flight.result, 'Propellant depleted');
  assert.equal(flight.landerFuel, 0);
  assert.equal(flight.propellant, trip.checkpoint.propellant);
  const failed = trip.resume();
  fly(failed)(6000, 'E');
  assert.equal(failed.flight.result, 'Missed port');
  assert.equal(trip.resume().flight.range, 20);
});

test('only a stopped landing with the sealed core retires the Earth checkpoint', () => {
  const trip = reload('entry');
  const missing = trip.resume();
  Object.assign(missing.flight, { stage: 'rollout', speed: 0.01, distance: 20, sampleDelivered: false });
  fly(missing)(20, ' ');
  assert.equal(missing.flight.result, 'Sample missing');
  assert.ok(!completed(missing.flight));
  assert.equal(trip.checkpoint.stage, 'entry');
  const landed = { ...missing.flight, result: 'Landed' };
  assert.ok(!completed(landed));
  assert.ok(!completed({ ...landed, sampleDelivered: true, speed: 1 }));
});

test('distinct journey slots, storage failure, stale attempts and same-time pointer taps', () => {
  const records = new Map();
  const storage = () => ({ getItem: key => records.get(key), setItem: (key, text) => records.set(key, text) });
  odyssey(storage).start();
  const mars = marsJourney(storage);
  const stale = mars.start();
  const active = mars.start();
  launch(fly(stale));
  assert.equal(mars.checkpoint.stage, 'runway');
  launch(fly(active));
  assert.equal(marsJourney(storage).checkpoint.stage, 'orbit');
  assert.equal(odyssey(storage).checkpoint.stage, 'runway');
  assert.ok(records.has('schu-space-simulator/mars') && records.has('schu-space-simulator/odyssey'));
  assert.equal(odyssey(() => ({ getItem: () => attempt.saves.get('orbit') })).resume(), null);
  const session = marsJourney(() => { throw Error('Storage disabled'); });
  const held = fly(session.start());
  launch(held);
  dock(held);
  assert.ok(!session.saved);
  const { flight, input } = session.resume();
  input.press(1, 'KeyE', 0);
  for (let now = 200; now <= 4000; now += 200) input.advance(now);
  input.press(2, 'Space', 4000);
  assert.equal(flight.stage, 'marsNode');
  assert.ok(!input.held('KeyE') && !input.held('Space'));
  assert.ok(!input.press(2, 'Space', 4000));
  input.press(3, 'KeyA', 4000);
  input.advance(4200);
  assert.equal(flight.windowOffset, 3);
  assert.ok(!input.press(3, 'KeyA', 4200));
  for (let i = 0; i < 3; i++) input.press(null, 'KeyA', 4200);
  input.press(null, 'Space', 4200);
  assert.equal(session.checkpoint.stage, 'marsCoast');
  assert.equal(session.resume().flight.transferTime, 0);
});
