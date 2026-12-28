import test, { before } from 'node:test';
import assert from 'node:assert/strict';
import { brakeForecast, brakeProjection, completed, step } from './flight.mjs';
import { debrief, rewindCue } from './guidance.mjs';
import { journeyFuel, odysseyDetail, odysseyInstruments, vialStatus } from './odyssey-guidance.mjs';
import { MISSIONS, pilotLog } from './missions.mjs';
import { odyssey } from './odyssey.mjs';
import { marsJourney } from './mars.mjs';
import { europaJourney } from './europa.mjs';
import { EUROPA_LEGS, europaLabels, europaLeg } from './europa-legs.mjs';
import { DAY, EUROPA_TRANSFER_CAPACITY, europaTransferMap } from './europa-transfer.mjs';
import { EUROPA_RCS } from './europa-ice.mjs';
import { subVialDelivered } from './europa-sub.mjs';
import { pilotEuropaSub } from './europa-sub.test-helper.mjs';
import { dock, dockLander, fly, launch, reentry, touchdown } from './journey-controls.test-helper.mjs';

const KEY = 'schu-space-simulator/europa';
const saves = new Map();
let attempt;

// Keep every automatic save from one uninterrupted flight for the recovery cases.
before(() => {
  const trip = europaJourney(() => ({
    getItem: () => null,
    setItem(key, text) {
      const data = JSON.parse(text);
      saves.set(data.flight?.stage ?? data.status, text);
    },
  }));
  attempt = { ...trip.start(), trip };
  const { flight, input } = attempt;
  const hold = fly(attempt);
  const tap = (key = ' ', count = 1) => {
    for (let i = 0; i < count; i++) hold(0, key);
  };
  function stage(name) {
    assert.equal(flight.result, null, name);
    assert.equal(flight.stage, name);
    assert.equal(trip.checkpoint.stage, name);
    assert.ok(trip.saved && !completed(flight));
    const labels = europaLabels(flight);
    for (const code of ['KeyW', 'KeyA', 'KeyS', 'KeyD', 'KeyQ', 'KeyE', 'Space']) {
      assert.ok(!input.held(code), code);
      if (labels) assert.equal(input.enabled(code), Object.hasOwn(labels, code) && !(name === 'service' && code === 'Space'));
    }
  }
  function pass(name, direction, count) {
    stage(name);
    tap(direction, count);
    tap();
  }
  function coast(name, ms) {
    stage(name);
    tap();
    assert.ok(flight.showTrajectory);
    tap('Q');
    tap('E');
    hold(ms);
    assert.ok(!flight.showTrajectory);
  }

  stage('runway');
  launch(hold);
  stage('orbit');
  dock(hold);
  stage('service');
  hold(4100, 'E');
  assert.equal(flight.propellant, EUROPA_TRANSFER_CAPACITY);
  assert.ok(flight.kit && !trip.checkpoint.kit);
  tap();
  pass('venusAim', 'A', 4);
  coast('venusFlyby', 6100);
  pass('earthAim', 'D', 3);
  coast('earthFlyby', 8100);
  coast('jupiterCruise', 12100);
  pass('ganymedeBrake', 'A', 4);
  stage('approachBelt');
  const hull = flight.condition;
  tap();
  coast('europaCoast', 9100);
  assert.equal(flight.condition, hull - 12);
  stage('europaCapture');
  tap();
  stage('europaDescent');
  const reserve = flight.propellant;
  hold(4000, 'D');
  hold(3000, 'W');
  hold(5500);
  hold(9000, 'E');
  stage('europaLanded');
  tap();
  stage('iceMelt');
  assert.ok(!flight.kit && flight.iceLanded);
  for (const [ms, key] of [[6000, 'D'], [6500, 'A'], [7000, 'D'], [7000, 'A']]) {
    hold(ms, key);
    hold(2000);
  }
  hold(4000, 'E');
  stage('subDive');
  pilotEuropaSub(hold);
  stage('iceWinch');
  assert.ok(subVialDelivered(flight) && !flight.vialRecovered);
  hold(35000, 'Q');
  stage('europaLift');
  assert.ok(flight.vialRecovered);
  hold(5000, 'E');
  tap();
  assert.equal(flight.stage, 'europaClimb');
  assert.equal(trip.checkpoint.stage, 'europaLift');
  assert.ok(!input.enabled('Space'));
  hold(12100);
  stage('europaOrbit');
  tap();
  stage('europaDock');
  const { landerFuel, condition } = flight;
  assert.ok(landerFuel >= EUROPA_RCS);
  dockLander(hold);
  stage('escapeBelt');
  assert.ok(flight.homebound && flight.landerFuel < landerFuel && flight.condition < condition);
  assert.equal(flight.propellant, reserve);
  tap();
  coast('escapeCoast', 9100);
  pass('ganymedeBoost', 'D', 4);
  coast('terraCoast', 12600);
  pass('terraAim', 'D', 4);
  stage('entry');
  assert.equal(flight.burn, flight.entryBurn);
  assert.ok(flight.missionTime > 2460 * DAY);
  reentry(hold);
  assert.equal(flight.stage, 'glide');
  touchdown(hold);
  assert.equal(flight.stage, 'rollout');
  assert.ok(flight.speed > 0 && !completed(flight));
  assert.equal(trip.checkpoint.stage, 'entry');
  hold(12000, ' ');
  assert.ok(completed(flight) && flight.vialRecovered && subVialDelivered(flight));
  assert.equal(flight.speed, 0);
  assert.equal(trip.status, 'complete');
  assert.equal(trip.resume(), null);
  assert.equal(pilotLog().record(MISSIONS[0], flight, false), null);
});

function reload(stage, changes = {}) {
  const data = JSON.parse(saves.get(stage));
  Object.assign(data.flight, changes);
  return europaJourney(() => ({ getItem: () => JSON.stringify(data) }));
}

test('one continuous Europa round trip saves exactly the fresh controllable handoffs', () => {
  const stages = EUROPA_LEGS.flatMap(([, names]) => Object.keys(names));
  const transient = ['climb', 'insertion', 'docking', 'europaClimb', 'glide', 'rollout'];
  assert.deepEqual([...saves.keys()], [...stages.filter(stage => !transient.includes(stage)), 'complete']);
  for (const [name, text] of saves) {
    const trip = europaJourney(() => ({ getItem: () => text }));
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

test('corrupt or unsafe launches, maneuvers, retrievals and runway entries cannot resume', () => {
  for (const [stage, changes] of [
    ['runway', { destination: 'mars' }], ['orbit', { propellant: 1 }], ['service', { kit: true }],
    ['venusAim', { venusPass: 0 }], ['earthFlyby', { warpIndex: -1 }], ['ganymedeBrake', { lockStarted: true }],
    ['approachBelt', { approachPath: 2 }], ['europaCoast', { condition: 10 }], ['europaCapture', { showTrajectory: true }],
    ['europaDescent', { descending: true }], ['europaLanded', { siteX: 9 }], ['iceMelt', { probeHeat: 0.1 }],
    ['subDive', { icePath: '' }], ['subArm', { subCharge: 2 }], ['subBack', { subSealed: false }],
    ['iceWinch', { subX: 1 }], ['iceWinch', { subPings: '' }], ['europaLift', { vialRecovered: false }],
    ['europaLift', { stage: 'europaClimb' }], ['europaOrbit', { landerFuel: 0 }], ['europaDock', { range: 1 }],
    ['escapeBelt', { homebound: false }], ['escapeCoast', { returnEpoch: 0 }], ['ganymedeBoost', { subDelivered: false }],
    ['terraCoast', { missionTime: 0 }], ['terraAim', { vx: 0.1 }], ['entry', { burn: 70 }],
    ['entry', { subSample: 0 }], ['entry', { iceDepth: 50 }], ['entry', { unexpected: true }],
  ]) assert.equal(reload(stage, changes).resume(), null, stage);
  for (const stage of ['venusAim', 'europaDescent', 'subDive', 'europaDock', 'escapeBelt', 'entry']) {
    const { propellant } = reload(stage).checkpoint;
    assert.equal(reload(stage, { propellant: propellant - 1 }).status, 'new', stage);
  }
  assert.equal(europaJourney(() => ({ getItem: () => '{' })).resume(), null);
});

test('a fast transfer rejects impossible hull damage that would leave no way home', () => {
  const fast = reload('venusAim');
  const hold = fly(fast.resume());
  for (const key of 'WAAAA ') hold(0, key);
  hold(6100);
  for (const key of 'DDD ') hold(0, key);
  hold(20100);
  for (const key of 'AAAA ') hold(0, key);
  assert.equal(fast.checkpoint.stage, 'approachBelt');
  const status = condition => europaJourney(() => ({ getItem: () => JSON.stringify({
    version: 1, status: 'active', flight: { ...fast.checkpoint, condition },
  }) })).status;
  assert.equal(status(1), 'new');
  assert.equal(status(93), 'active');
});

test('the orbiter approach uses lander fuel and keeps the initial approach after failure', () => {
  const trip = reload('europaDock');
  const { flight } = trip.resume();
  Object.assign(flight, { x: 0, y: 0, range: 0.01, closing: 0.4 });
  assert.equal(brakeForecast(flight).result, 'Docked');
  flight.landerFuel = 0.001;
  assert.equal(brakeForecast(flight).result, 'Propellant depleted');
  assert.equal(brakeProjection(flight), null);
  step(flight, { brake: true });
  assert.equal(flight.result, 'Propellant depleted');
  assert.equal(flight.propellant, trip.checkpoint.propellant);
  const failed = trip.resume();
  fly(failed)(6000, 'E');
  assert.equal(failed.flight.result, 'Missed port');
  assert.equal(trip.resume().flight.range, 20);
});

test('both physical delivery and recovery are required at a stopped rollout', () => {
  const trip = reload('entry');
  for (const changes of [{ subDelivered: false }, { subSealed: false }, { subX: 1 }, { vialRecovered: false }]) {
    const missing = trip.resume();
    Object.assign(missing.flight, { stage: 'rollout', speed: 0.01, distance: 20 }, changes);
    fly(missing)(20, ' ');
    assert.equal(missing.flight.result, 'Sample missing');
    assert.ok(!completed({ ...missing.flight, result: 'Landed' }));
    assert.equal(trip.checkpoint.stage, 'entry');
  }
  assert.ok(!completed({ ...attempt.flight, speed: 1 }));
  assert.ok(!completed({ ...attempt.flight, stage: 'glide' }));
});

test('independent slots, stale attempts and blocked storage preserve the most recent checkpoint', () => {
  const records = new Map();
  const storage = () => ({ getItem: key => records.get(key), setItem: (key, text) => records.set(key, text) });
  odyssey(storage).start();
  marsJourney(storage).start();
  records.set(KEY, saves.get('venusAim'));
  const trip = europaJourney(storage);
  const stale = trip.resume(), live = trip.resume();
  for (const { input } of [stale, live]) {
    assert.ok(input.press(1, 'KeyA', 0));
    input.advance(200);
    assert.ok(!input.press(1, 'KeyA', 200));
    for (let i = 0; i < 3; i++) input.press(null, 'KeyA', 200);
    input.press(null, 'Space', 200);
    assert.equal(europaJourney(storage).checkpoint.stage, input === live.input ? 'venusFlyby' : 'venusAim');
  }
  assert.equal(marsJourney(storage).checkpoint.stage, 'runway');
  assert.equal(odyssey(storage).checkpoint.stage, 'runway');
  const session = europaJourney(() => { throw Error('Storage disabled'); });
  launch(fly(session.start()));
  assert.ok(!session.saved && session.resume().flight.stage === 'orbit');
});

test('retrying a missed Ganymede pass cannot overwrite a real save', () => {
  const trip = reload('ganymedeBrake');
  const failed = trip.resume();
  const hold = fly(failed);
  hold(8100, 'A');
  assert.equal(failed.flight.result, 'Missed Ganymede');
  assert.ok(failed.input.retry());
  for (let i = 0; i < 3; i++) hold(0, 'A');
  hold(0, ' ');
  assert.equal(failed.flight.stage, 'approachBelt');
  assert.equal(trip.checkpoint.stage, 'ganymedeBrake');
});

test('a snapped winch keeps the sealed vial at the bottom of the saved bore', () => {
  const trip = reload('iceWinch');
  const failed = trip.resume();
  const hold = fly(failed);
  hold(25000, 'E');
  assert.equal(failed.flight.result, 'Cable snapped');
  assert.ok(failed.input.retry());
  hold(35000, 'Q');
  assert.equal(failed.flight.stage, 'europaLift');
  assert.ok(failed.flight.vialRecovered);
  const restored = trip.resume();
  assert.deepEqual(restored.flight, reload('iceWinch').checkpoint);
  fly(restored)(35000, 'Q');
  assert.equal(trip.checkpoint.stage, 'europaLift');
});

test('Europa chapters show the active fuel tank, cargo, pilot cues and help through landing', () => {
  const review = attempt.input.review();
  for (const { index, label } of review.chapters) {
    review.seek(index);
    const { flight } = review.frame;
    const { stage } = flight;
    const local = [4, 5, 6].includes(europaLeg(stage).index);
    assert.equal(journeyFuel(flight), Math.floor(local ? flight.landerFuel : flight.propellant) + ' m/s', label);
    const cue = odysseyInstruments(flight);
    const detail = odysseyDetail(flight);
    if (europaLabels(flight)) {
      assert.equal(cue.metrics.length, 4, label);
      assert.ok(cue.message && detail, label);
    } else assert.equal(cue, null, label);
    assert.doesNotMatch(JSON.stringify([cue, detail, vialStatus(flight)]), /Mars|seismic|rover|core|NaN|undefined/, label);
    if (stage === 'service') {
      assert.equal(cue.metrics[1][3], EUROPA_TRANSFER_CAPACITY + ' m/s');
      assert.match(cue.message, /cryobot/);
    }
    if (stage === 'europaDock') assert.match(detail, /orbiter/);
  }
  for (const [stage, cargo] of Object.entries({
    runway: 'No kit', venusAim: 'Kit aboard', iceMelt: 'Cryobot down', subDive: 'Sub deployed',
    subArm: 'Sampling', subBack: 'Vial sealed', iceWinch: 'Vial on cable', europaLift: 'Vial aboard', entry: 'Vial aboard',
  })) assert.equal(vialStatus(reload(stage).checkpoint), cargo, stage);
  assert.match(odysseyDetail(review.frame.flight), /sealed vial.*Europa/);
});

test('Space follows the chart and sonar targets even before the stage changes', () => {
  const review = attempt.input.review();
  const actions = new Set();
  for (let i = 0; i <= review.last; i++) {
    review.seek(i);
    const { flight } = review.frame;
    if (flight.stage === 'europaCoast') {
      const action = europaLabels(flight).Space;
      assert.equal(action, europaTransferMap(flight) ? 'Ship' : 'Map');
      actions.add(action);
    }
    if (['subDive', 'subArm', 'subBack'].includes(flight.stage)) actions.add(europaLabels(flight).Space);
  }
  assert.deepEqual([...actions], ['Map', 'Ship', 'Sonar', 'Arm', 'Sample', 'Dock']);
});

test('Europa debrief checks ice contact limits and explains local failures', () => {
  const impact = { ...reload('europaDescent').checkpoint, x: 7, y: 0, vx: 0, vy: 1, sink: 2, result: 'Hard ice landing' };
  const { caption, checks } = debrief(impact);
  assert.match(caption, /Europa ice/);
  assert.ok(checks.sink.exceeded && !checks.drift.exceeded && !checks.offset.exceeded);
  assert.match(odysseyDetail(impact), /1.8 m\/s/);
  for (const [stage, result, tip] of [
    ['ganymedeBrake', 'Missed Ganymede', /eight seconds/],
    ['iceMelt', 'Cryobot overheated', /cool/],
    ['subDive', 'Pressure hull crushed', /80 m/],
    ['iceWinch', 'Cable snapped', /tension/],
    ['europaDock', 'Propellant depleted', /lander/],
    ['entry', 'Sample missing', /vial/],
  ]) assert.match(odysseyDetail({ ...reload(stage).checkpoint, result }), tip, result);
});

test('recorder preserves each leg, permits guided climb practice and discards future fields on rewind', () => {
  const { flight, input, trip } = attempt;
  const review = input.review();
  const labels = review.chapters.map(item => item.label);
  for (const [, stages] of EUROPA_LEGS) {
    for (const name of Object.values(stages)) if (name !== 'Port 03') assert.ok(labels.includes(name), name);
  }
  assert.equal(labels.filter(label => label.startsWith('Gate ')).length, 2);
  assert.equal(review.duration, flight.elapsed);
  const chapter = stage => review.chapters.find(item => item.label === europaLeg(stage).name);
  review.seek(chapter('subArm').index);
  assert.ok(review.frame.flight.subMapped && !review.frame.flight.subSealed);
  assert.ok(input.takeOver(chapter('europaClimb').index));
  assert.ok(input.enabled('Space') && !input.enabled('KeyE'));
  assert.match(rewindCue(flight).message, /Space/);
  const hold = fly(attempt);
  hold(10, ' ');
  hold(12100);
  assert.equal(flight.stage, 'europaOrbit');
  hold(0, ' ');
  hold(6000, 'E');
  assert.equal(flight.result, 'Missed port');
  assert.ok(input.takeOver(chapter('iceMelt').index));
  assert.ok(!('subDelivered' in flight) && !('burn' in flight));
  assert.ok(input.retried && !trip.checkpoint && trip.status === 'complete');
});
