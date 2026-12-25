import test from 'node:test';
import assert from 'node:assert/strict';
import { brakeForecast, brakeProjection, completed, step, telemetry } from './flight.mjs';
import { flightCue } from './guidance.mjs';
import { MISSIONS, pilotLog } from './missions.mjs';
import { CAPACITY, LAUNCH_BUDGET, odyssey } from './odyssey.mjs';
import { MIN_LUNAR } from './odyssey-lunar.mjs';
import { transferPlan } from './odyssey-transfer.mjs';

function fly({ input }) {
  let now = 0;
  return (ms, keys = '') => {
    const commands = Array.from(keys, key => key === ' ' ? 'Space' : 'Key' + key);
    for (const code of commands) assert.ok(input.press(code, code, now), code);
    for (let left = ms; left > 0; left -= 200) {
      now += Math.min(left, 200);
      input.advance(now);
    }
    for (const code of commands) input.release(code, now);
  };
}

function launch(hold) {
  hold(4500, 'E');
  hold(1000, 'W');
  hold(18500);
  hold(1500, ' ');
  hold(12500);
}

function dock(hold) {
  hold(1000, 'D');
  hold(1000, 'W');
  hold(1000, ' ');
  hold(6000, 'E');
  hold(4300);
  hold(5800, 'Q');
  hold(1200);
}

test('one recorder follows takeoff, Kestrel, the survey and home to a full stop', () => {
  const saves = new Map();
  const trip = odyssey(() => ({
    getItem: () => null,
    setItem(key, text) {
      const data = JSON.parse(text);
      saves.set(data.flight?.stage ?? data.status, text);
    },
  }));
  const attempt = trip.start();
  const { flight, input } = attempt;
  const hold = fly(attempt);
  const tap = key => hold(0, key);
  function stage(name) {
    assert.equal(flight.result, null);
    assert.equal(flight.stage, name);
    assert.equal(trip.checkpoint.stage, name);
    assert.equal(trip.status, 'active');
    assert.ok(trip.saved && !completed(flight));
  }

  stage('runway');
  assert.equal(flight.propellant, LAUNCH_BUDGET);
  launch(hold);
  stage('orbit');
  assert.ok(flight.propellant < 2000 && flight.missionTime > 300);
  const orbitFuel = flight.propellant;
  dock(hold);
  stage('service');
  assert.equal(flight.gateIndex, 2);
  assert.ok(flight.condition < 100 && flight.propellant < orbitFuel);
  assert.ok(!input.enabled('Space') && !flight.kit);
  hold(4200, 'E');
  assert.equal(flight.propellant, CAPACITY);
  assert.ok(flight.kit && !trip.checkpoint.kit);
  tap(' ');
  stage('moonNode');
  assert.equal(flight.transferReserve, MIN_LUNAR);

  function transfer(coast, arrival) {
    tap('D');
    tap('D');
    const before = flight.propellant;
    const plan = transferPlan(flight);
    assert.ok(plan.ready);
    tap(' ');
    stage(coast);
    assert.ok(!flight.showTrajectory);
    hold(18000);
    stage(arrival);
    const time = flight.missionTime;
    tap(' ');
    assert.ok(Math.abs(flight.propellant - (before - plan.cost)) < 1e-8);
    assert.equal(flight.missionTime, time);
  }
  transfer('moonCoast', 'moonCapture');
  stage('moonSite');
  tap(' ');
  stage('lunar');
  hold(600, 'QW');
  hold(10900, 'Q');
  hold(1000, 'E ');
  hold(750);
  stage('moonLanded');
  tap(' ');
  stage('roverOut');
  hold(2000);
  hold(656, 'A');
  hold(8550, 'W');
  hold(2000, ' ');
  stage('roverBack');
  assert.ok(flight.stationInstalled && !flight.kit);
  hold(2361, 'A');
  hold(8150, 'W');
  hold(2000, ' ');
  stage('moonLift');
  hold(3600, 'E');
  tap(' ');
  hold(200);
  assert.equal(flight.stage, 'moonClimb');
  assert.ok(!input.enabled('Space'));
  hold(10200);
  stage('moonOrbit');
  tap(' ');
  stage('earthNode');
  transfer('earthCoast', 'earthApproach');
  stage('entry');
  assert.equal(flight.burn, flight.entryBurn);
  assert.ok(flight.missionTime > 550000 && flight.elapsed < 155);
  const entryTime = flight.missionTime;
  hold(800);
  hold(8000, 'D');
  hold(18000);
  assert.equal(flight.stage, 'glide');
  assert.ok(flight.missionTime > entryTime + 300);
  hold(14000, 'Q');
  hold(1400);
  hold(1000, 'W');
  hold(9000);
  assert.equal(flight.stage, 'rollout');
  assert.equal(trip.checkpoint.stage, 'entry');
  assert.ok(flight.speed > 0 && !completed(flight));
  hold(12000, ' ');
  assert.ok(completed(flight));
  assert.equal(flight.speed, 0);
  assert.equal(trip.status, 'complete');
  assert.equal(trip.resume(), null);
  assert.equal(pilotLog().record(MISSIONS[0], flight, false), null);

  const reload = name => odyssey(() => ({ getItem: () => saves.get(name) }));
  assert.equal(reload('complete').status, 'complete');
  assert.equal(saves.size, 18);
  for (const name of saves.keys()) {
    if (name === 'complete') continue;
    const restored = reload(name);
    assert.equal(restored.checkpoint?.stage, name);
    assert.ok(Object.isFrozen(restored.checkpoint) && Object.isFrozen(restored.checkpoint.gates));
    const retry = restored.resume();
    assert.deepEqual(retry.flight, restored.checkpoint);
    assert.ok(!retry.input.running);
  }
  for (const [name, field] of [['service', 'vx'], ['moonCoast', 'propellant'],
    ['moonCapture', 'missionTime'], ['moonSite', 'propellant'], ['roverBack', 'propellant'],
    ['earthCoast', 'elapsed'], ['entry', 'missionTime']]) {
    const data = JSON.parse(saves.get(name));
    data.flight[field] += 1;
    const corrupt = odyssey(() => ({ getItem: () => JSON.stringify(data) }));
    assert.equal(corrupt.resume(), null, name + ' ' + field);
  }
  const reentry = reload('entry');
  const failed = reentry.resume();
  fly(failed)(12000, ' ');
  assert.equal(failed.flight.result, 'Heat shield lost');
  assert.equal(reentry.resume().flight.heat, 0);
  assert.equal(reentry.checkpoint.stage, 'entry');

  const review = input.review();
  assert.ok(review.chapters.every(item => !item.label.includes('undefined')));
  assert.equal(review.chapters.filter(item => item.label.startsWith('Gate ')).length, 2);
  const service = review.chapters.find(item => item.label === 'Service');
  assert.ok(input.takeOver(service.index));
  assert.ok(input.retried && !('stationInstalled' in flight) && !('burn' in flight));
  assert.deepEqual(flight, reload('service').checkpoint);
  hold(4200, 'E');
  tap(' ');
  assert.equal(flight.stage, 'moonNode');
  assert.equal(trip.status, 'complete');
  assert.equal(trip.checkpoint, null);
});

test('same-time taps, held pointers and the ship/map toggle each issue one command', () => {
  const trip = odyssey(() => { throw Error('Storage disabled'); });
  const attempt = trip.start();
  const hold = fly(attempt);
  launch(hold);
  dock(hold);
  assert.equal(trip.saved, false);
  assert.equal(trip.resume().flight.stage, 'service');
  const { flight, input } = trip.resume();
  input.press(1, 'KeyE', 0);
  for (let now = 200; now <= 4000; now += 200) input.advance(now);
  input.press(2, 'Space', 4000);
  assert.ok(!input.held('KeyE') && !input.held('Space'));
  assert.ok(!input.press(2, 'Space', 4000));
  input.release(2, 4000);
  input.press(3, 'KeyD', 4000);
  input.advance(4200);
  assert.equal(flight.nodeStep, 18);
  input.release(3, 4200);
  input.press(null, 'KeyD', 4200);
  input.press(null, 'Space', 4200);
  assert.equal(flight.stage, 'moonCoast');
  input.press(3, 'Space', 4200);
  input.advance(4400);
  assert.ok(flight.showTrajectory);
  input.release(3, 4400);
  input.press(null, 'KeyQ', 4400);
  input.press(null, 'KeyQ', 4400);
  assert.equal(transferPlan(flight).warp, 1200);
  assert.equal(trip.checkpoint.transferTime, 0);
  assert.ok(!trip.checkpoint.showTrajectory);
});

test('unsafe stages, incomplete snapshots, bad versions and stale attempts cannot replace a save', () => {
  let data;
  const trip = odyssey(() => ({ getItem: () => null, setItem(key, text) { data = text; } }));
  const stale = trip.start();
  const official = trip.start();
  launch(fly(stale));
  assert.equal(trip.checkpoint.stage, 'runway');
  launch(fly(official));
  assert.equal(trip.checkpoint.stage, 'orbit');
  const restore = text => odyssey(() => ({ getItem: () => text }));
  assert.equal(restore('{').resume(), null);
  assert.equal(restore('{"version":2,"status":"complete"}').status, 'new');
  for (const patch of [{ stage: 'glide' }, { propellant: 1 }, { condition: 0 }, { missionTime: undefined },
    { result: 'Missed gate' }, { gateIndex: 1 }, { x: null }, { vx: 4 }, { extra: 'unexpected' }]) {
    const bad = JSON.parse(data);
    Object.assign(bad.flight, patch);
    assert.equal(restore(JSON.stringify(bad)).resume(), null);
  }
  const flight = official.flight;
  Object.assign(flight, { propellant: 0.001 });
  step(flight, { forward: 1 });
  assert.equal(flight.result, 'Propellant depleted');
  assert.equal(flight.propellant, 0);
  assert.equal(trip.resume().flight.stage, 'orbit');
  const approach = { ...trip.checkpoint, gateIndex: 2, x: 0, y: 0, range: 0.01, closing: 0.4 };
  assert.equal(brakeForecast(approach).result, 'Docked');
  assert.equal(flightCue(approach, telemetry(approach), true).warning, false);
  approach.propellant = 0.001;
  assert.equal(brakeForecast(approach).result, 'Propellant depleted');
  assert.equal(brakeProjection(approach), null);
  assert.equal(flightCue(approach, telemetry(approach), true).warning, true);
  step(approach, { brake: true });
  assert.equal(approach.result, 'Propellant depleted');
});
