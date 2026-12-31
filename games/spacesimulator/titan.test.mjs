import test from 'node:test';
import assert from 'node:assert/strict';
import { completed } from './flight.mjs';
import { debrief } from './guidance.mjs';
import { journeyFuel, odysseyDetail, odysseyInstruments, profileStatus } from './odyssey-guidance.mjs';
import { dock, fly, launch, reentry, touchdown } from './journey-controls.test-helper.mjs';
import { titanAtlas, titanExploration, titanJourney } from './titan.mjs';
import { TITAN_LEGS, titanLabels, titanLeg } from './titan-legs.mjs';
import { titanCatalogued, titanDiscovered, titanMapped } from './titan-survey.mjs';
import { titanCanRecover } from './titan-flight.mjs';
import { recoverTitan, sailToRings, splashTitan } from './titan-flight.test-helper.mjs';
import { dockTitanSub, pilotTitanSub, soundTitan } from './titan-sub.test-helper.mjs';

const KEY = 'schu-space-simulator/titan';
const FREE = KEY + '-free';
function memory() {
  const values = new Map(), writes = [];
  const storage = () => ({
    getItem: key => values.get(key) ?? null,
    setItem(key, text) {
      writes.push({ key, text });
      values.set(key, text);
    },
  });
  return { storage, values, writes };
}

function pilot(trip, session = trip.start()) {
  const { flight: f, input } = session;
  const hold = fly(session);
  function stage(name) {
    assert.equal(f.result, null);
    assert.equal(f.stage, name);
    assert.equal(trip.checkpoint?.stage, name, 'checkpoint for ' + name);
    const labels = titanLabels(f);
    for (const code of ['KeyW', 'KeyA', 'KeyS', 'KeyD', 'KeyQ', 'KeyE', 'Space']) {
      assert.ok(!input.held(code));
      if (labels) assert.equal(input.enabled(code), Object.hasOwn(labels, code) && !(name === 'service' && code === 'Space'));
    }
  }
  return { f, input, hold, stage, tap(keys = ' ') { for (const key of keys) hold(0, key); } };
}

function outbound(p) {
  const { f, hold, stage, tap } = p;
  stage('runway');
  launch(hold);
  stage('orbit');
  dock(hold);
  stage('service');
  hold(4100, 'E');
  assert.equal(f.propellant, 16200);
  tap();
  stage('saturnBurn');
  tap();
  stage('saturnCoast');
  tap(' Q');
  assert.ok(f.showTrajectory && f.warpIndex === 2);
  tap('E');
  hold(11100);
  stage('cassiniPass');
  tap('AAAAAAWWW');
  hold(10100);
  stage('titanCoast');
  hold(8100);
  stage('titanShield');
  hold(17000, 'D');
  tap();
  stage('titanCanopy');
  hold(2500, 'A');
  hold(4600);
  stage('titanFlight');
  assert.ok(Math.abs(f.titanOffset) < 10 && !f.kit);
}

function homebound({ f, input, hold, stage, tap }) {
  recoverTitan(f, hold);
  stage('titanLaunch');
  assert.ok(f.titanRecovered && f.homebound);
  tap();
  stage('titanClimb');
  hold(8100);
  stage('titanBoost');
  tap('DDDD ');
  stage('titanHome');
  hold(11100);
  stage('titanEarth');
  tap('AAA ');
  stage('entry');
  reentry(hold);
  touchdown(hold);
  assert.equal(f.stage, 'rollout');
  assert.ok(f.speed > 0 && !completed(f));
  hold(12000, ' ');
  assert.ok(completed(f));
  assert.equal(f.speed, 0);
  const review = input.review();
  const labels = review.chapters.map(item => item.label);
  for (const [, stages] of TITAN_LEGS) for (const name of Object.values(stages)) {
    if (name !== 'Port 03') assert.ok(labels.includes(name), name);
  }
  assert.ok(labels.includes('Sub dive 2') && labels.includes('Carrier rendezvous'));
  return review;
}

function checkFlightDeck(review) {
  for (const { index, label } of review.chapters) {
    review.seek(index);
    const { flight } = review.frame;
    const cue = odysseyInstruments(flight);
    const help = odysseyDetail(flight);
    const cargo = profileStatus(flight);
    if (titanLabels(flight)) {
      assert.equal(cue.metrics.length, 4, label);
      assert.ok(cue.message && help, label);
    } else assert.equal(cue, null, label);
    assert.equal(journeyFuel(flight), Math.floor(flight.propellant) + ' m/s');
    assert.doesNotMatch(JSON.stringify([cue, help, cargo]), /Moon|Europa|Mars|seismic|rover|NaN|undefined/, label);
    if (flight.stage === 'service') {
      assert.equal(cue.metrics[1][3], '16200 m/s');
      assert.match(help, /floatplane/);
    }
    if (flight.homebound) assert.match(cargo, /Profile aboard/);
  }
  assert.match(odysseyDetail(review.frame.flight), /sonar profile.*Kraken Mare/);
  const actions = new Set();
  for (let i = 0; i <= review.last; i++) {
    review.seek(i);
    const { flight } = review.frame;
    if (flight.stage === 'cassiniPass' && flight.ringAngle === 24) {
      assert.equal(odysseyInstruments(flight).metrics[2][3], 'No damage');
    }
    if (flight.titanRadar && !flight.homebound) actions.add(titanLabels(flight).Space);
  }
  assert.deepEqual([...actions], ['Scan', 'Dive', 'Sonar', 'Record', 'Dock', 'Recover']);
}

test('Runway 36 to Kraken Mare and back with a returned sonar profile and independent free flight', () => {
  const { storage, values, writes } = memory();
  const free = titanExploration(storage);
  const { f: sky, hold: climb } = pilot(free);
  assert.ok(free.target('sky') && !free.target('carrier'));
  climb(5800, 'W');
  climb(0, ' ');
  assert.ok(titanDiscovered(sky, 'sky'));
  assert.equal(sky.titanTarget, '');
  assert.equal(free.checkpoint.titanTime, sky.titanTime);
  assert.ok(titanMapped(titanAtlas(storage).survey, sky.x, sky.y));
  const savedFree = values.get(FREE);

  const trip = titanJourney(storage);
  const p = pilot(trip);
  const { f, input, hold, stage, tap } = p;
  outbound(p);
  assert.ok(titanCatalogued(f, 'sky') && !titanDiscovered(f, 'sky') && !f.titanEvidence);
  assert.ok(trip.target('rings'));
  splashTitan(hold);
  stage('titanSail');
  sailToRings(hold);
  stage('titanDive');
  soundTitan(f, hold);
  assert.ok(trip.checkpoint.subFirst);
  dockTitanSub(f, hold);
  stage('titanSail');
  assert.ok(!f.titanEvidence && !f.subSecond);
  tap();
  stage('titanDive');
  pilotTitanSub(f, hold);
  stage('titanSail');
  assert.equal(f.titanDives, 2);
  assert.ok(f.titanEvidence && f.subDocked && f.subRings === 2);
  assert.equal(f.titanTarget, '');
  const review = homebound(p);
  checkFlightDeck(review);
  assert.equal(trip.status, 'complete');
  assert.equal(trip.resume(), null);
  assert.equal(titanJourney(storage).status, 'complete');
  assert.equal(values.get(FREE), savedFree);
  assert.ok(writes.length < 65, 'bounded checkpoint and atlas writes');
  for (const changes of [{ titanEvidence: false }, { subRings: 0 }, { titanRecovered: false }, { speed: 5 },
    { subDocked: false }, { titanFree: true }, { stage: 'glide' }]) assert.ok(!completed({ ...f, ...changes }));

  const checkpoints = new Map();
  for (const { key, text } of writes) {
    if (key !== KEY) continue;
    const { flight } = JSON.parse(text);
    if (!flight) continue;
    values.set(KEY, text);
    const restored = titanJourney(storage);
    assert.equal(restored.checkpoint?.stage, flight.stage);
    assert.ok(Object.isFrozen(restored.checkpoint));
    if (flight.stage === 'titanFlight' && !flight.titanDives) {
      const earlier = restored.resume().flight;
      assert.ok(titanCatalogued(earlier, 'rings') && !titanDiscovered(earlier, 'rings') && !earlier.titanEvidence);
    }
    assert.deepEqual({ ...restored.checkpoint, gates: undefined }, { ...flight, gates: undefined });
    checkpoints.set(flight.stage, text);
  }
  for (const [stage, changes] of [
    ['runway', { destination: 'europa' }], ['service', { kit: true }], ['cassiniPass', { ringOffset: 0 }],
    ['titanCanopy', { shieldSpeed: 0 }], ['titanDive', { subDepth: 999 }], ['titanDive', { titanEvidence: true }],
    ['titanSail', { titanTarget: 'missing' }], ['titanFlight', { titanEpoch: 0 }], ['titanLaunch', { titanRecovered: false }],
    ['titanHome', { subRings: 0 }], ['entry', { burn: 0 }], ['entry', { subDocked: false }], ['entry', { extra: 1 }],
  ]) {
    const data = JSON.parse(checkpoints.get(stage));
    Object.assign(data.flight, changes);
    values.set(KEY, JSON.stringify(data));
    assert.equal(titanJourney(storage).status, 'new', stage);
  }
  const done = writes.filter(w => w.key === KEY).at(-1).text;
  values.set(KEY, JSON.stringify({ ...JSON.parse(checkpoints.get('runway')), status: 'complete' }));
  assert.equal(titanJourney(storage).status, 'new');
  values.set(KEY, done);
  const before = writes.length;
  assert.ok(input.takeOver(review.chapters.find(c => c.label === 'Floatplane').index));
  hold(5800, 'W');
  tap();
  assert.ok(titanDiscovered(f, 'sky') && input.retried);
  assert.equal(writes.length, before);

  const reloaded = titanExploration(storage);
  const { flight: live } = reloaded.resume();
  assert.ok(titanDiscovered(live, 'sky') && !titanDiscovered(live, 'rings') && !live.titanEvidence);
  assert.ok(titanMapped(live, 0, 0) && titanCatalogued(live, 'rings'));
  assert.ok(titanDiscovered(reloaded.atlas.survey, 'rings'));
  assert.equal(values.get(KEY), done);
});

test('free exploration resumes a dive, delivers, dives again and flies to a second landing', () => {
  const { storage, values } = memory();
  let trip = titanExploration(storage);
  const first = pilot(trip);
  assert.match(titanLeg(first.f.stage, first.f).title, /Explore/);
  splashTitan(first.hold);
  sailToRings(first.hold);
  first.stage('titanDive');
  soundTitan(first.f, first.hold);
  soundTitan(first.f, first.hold);
  assert.ok(trip.checkpoint.subSecond && !trip.checkpoint.titanEvidence);
  assert.ok(titanDiscovered(titanAtlas(storage).survey, 'rings'));
  trip = titanExploration(storage);
  const { f, input, hold, tap, stage } = pilot(trip, trip.resume());
  dockTitanSub(f, hold);
  stage('titanSail');
  assert.ok(f.titanEvidence);
  tap();
  stage('titanDive');
  dockTitanSub(f, hold);
  stage('titanSail');
  assert.ok(trip.target('caldera'));
  tap('E');
  stage('titanFlight');
  hold(3000, 'W');
  assert.ok(!titanCanRecover(f));
  hold(10500, 'Q');
  stage('titanSail');
  assert.equal(f.titanLandings, 2);
  assert.ok(f.titanEvidence && !f.titanRecovered && !values.has(KEY));
  hold(2000, 'D');
  input.pause(0);
  assert.deepEqual(titanExploration(storage).resume().flight, f);
  assert.ok(trip.target('') && !trip.checkpoint.titanTarget);
  const saved = JSON.parse(values.get(FREE));
  for (const changes of [{ titanFree: false }, { subRings: 0 }, { titanSeed: 0 }, { elapsed: 0 }, { titanRadar: 'x' }]) {
    values.set(FREE, JSON.stringify({ ...saved, flight: { ...saved.flight, ...changes } }));
    assert.equal(titanExploration(storage).resume(), null);
  }
  values.set(FREE, JSON.stringify({ version: 1, status: 'complete' }));
  assert.equal(titanExploration(storage).status, 'new');
});

test('stale sessions and practice after a hard splashdown leave both saves untouched', () => {
  const { storage, writes, values } = memory();
  const trip = titanExploration(storage);
  const stale = pilot(trip);
  const live = pilot(trip, trip.resume());
  const before = writes.length;
  stale.hold(5800, 'W');
  stale.tap();
  assert.equal(writes.length, before);
  live.hold(25000, 'S');
  assert.equal(live.f.result, 'Hard splashdown');
  const { caption, checks } = debrief(live.f);
  assert.match(caption, /Kraken Mare/);
  assert.ok(checks.speed.exceeded && checks.sink.exceeded && !checks.bank.exceeded);
  assert.match(odysseyDetail(live.f), /hold −/);
  const count = writes.length;
  assert.ok(live.input.retry());
  live.hold(14000, 'W');
  live.input.pause(0);
  assert.equal(writes.length, count);
  assert.ok(!trip.checkpoint.result && trip.checkpoint.altitude > 150);
  const atlas = KEY + '-atlas';
  const survey = JSON.parse(values.get(atlas));
  for (const bad of ['{', JSON.stringify({ ...survey, version: 2 }), JSON.stringify({ ...survey, titanFinds: -1 })]) {
    values.set(atlas, bad);
    assert.ok(!titanMapped(titanAtlas(storage).survey, 0, -8550));
  }
  const blocked = () => { throw Error('Storage disabled'); };
  const shared = titanAtlas(blocked);
  const session = titanExploration(blocked, shared);
  const p = pilot(session);
  p.hold(5800, 'W');
  p.tap();
  assert.ok(!session.saved && !shared.saved && titanDiscovered(session.resume().flight, 'sky'));
  assert.ok(titanDiscovered(titanJourney(blocked, shared).atlas.survey, 'sky'));
});

test('a later session can survey without an older tab replacing its progress', () => {
  const { storage, writes } = memory();
  const older = pilot(titanExploration(storage));
  const trip = titanExploration(storage);
  const current = pilot(trip, trip.resume());
  current.hold(5800, 'W');
  current.tap();
  const count = writes.length;
  older.hold(10000, 'S');
  older.input.pause(10000);
  assert.equal(writes.length, count);
  assert.deepEqual(titanExploration(storage).checkpoint, trip.checkpoint);
});

test('restoring in mid-flight does not replace the survey checkpoint with a pause save', () => {
  const { storage } = memory();
  const trip = titanExploration(storage);
  const flight = pilot(trip);
  flight.hold(2000, 'W');
  flight.input.pause(2000, { saveSurvey: false });
  assert.ok(flight.f.altitude > 4000);
  assert.equal(trip.resume().flight.altitude, 4000);
  assert.equal(titanExploration(storage).checkpoint.titanTime, 0);
});

test('a session that started offline cannot overwrite another tab when storage returns', () => {
  const { storage, writes } = memory();
  let online = false;
  const older = pilot(titanExploration(() => online ? storage() : null));
  const trip = titanExploration(storage);
  const current = pilot(trip);
  current.hold(5800, 'W');
  current.tap();
  online = true;
  const count = writes.length;
  older.hold(10000, 'S');
  assert.equal(writes.length, count);
  assert.deepEqual(titanExploration(storage).checkpoint, trip.checkpoint);
});
