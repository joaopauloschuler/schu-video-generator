import { promptedCommand } from './journey-controls.test-helper.mjs';
import assert from 'node:assert/strict';
import test from 'node:test';
import { EUROPA_RCS, europaDescentFields, europaIceTap, europaOnIce, europaWinchFields,
  flyEuropaIce, iceDescentFuel, iceHeight, iceLanding, safeEuropaIce } from './europa-ice.mjs';
import { ICE_REACH, SHELL_DEPTH, tunnelX, validIcePath } from './europa-bore.mjs';
import { europaIceLabels, europaIceHelp, europaIceInstruments } from './europa-ice-guidance.mjs';

const start = () => ({ ...europaDescentFields(), missionTime: 123000000, elapsed: 71, result: null,
  homebound: false, propellant: 5020, condition: 64 });
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-6, a + ' vs ' + b);
const controls = { A: { right: -1 }, D: { right: 1 }, W: { up: 1 }, S: { up: -1 },
  E: { forward: 1 }, Q: { forward: -1 }, Space: { brake: true } };
const tap = f => flyEuropaIce(f, controls.Space, 0);
function hold(f, seconds, key) {
  const stage = f.stage;
  for (let i = 0; i < Math.round(120 * seconds); i++) {
    const event = flyEuropaIce(f, controls[key] ?? {}, 1 / 120);
    if (event || f.result || f.stage !== stage) return event;
  }
}

function check(f, stage) {
  assert.equal(f.result, null);
  assert.equal(f.stage, stage);
  assert.ok(europaOnIce(f));
  assert.equal(safeEuropaIce(JSON.parse(JSON.stringify(f))), stage !== 'europaClimb');
  assert.ok(europaIceHelp(f));
  const { metrics, message } = europaIceInstruments(f);
  assert.ok(message);
  assert.equal(metrics.length, 4);
  assert.doesNotMatch(JSON.stringify(metrics), /undefined|NaN|null/);
  assert.equal(europaIceTap(f, 'Space'), ['europaLanded', 'europaLift', 'europaOrbit'].includes(stage));
  assert.equal(europaIceTap(f, 'KeyE'), false);
  assert.ok(Object.values(f).every(value => value === null || typeof value !== 'object'));
}

function deploy() {
  const f = start();
  check(f, 'europaDescent');
  hold(f, 2);
  near(f.elapsed, 73);
  assert.equal(f.missionTime, start().missionTime);
  hold(f, 4, 'D');
  hold(f, 3, 'W');
  hold(f, 5.5);
  assert.match(europaIceInstruments(f).message, /Hold R/);
  hold(f, 9, 'E');
  check(f, 'europaLanded');
  assert.ok(f.iceLanded && f.iceSink > 0);
  assert.ok(iceDescentFuel(f) > 0 && f.landerFuel < start().landerFuel);
  assert.equal(europaIceLabels(f).Space, 'Deploy');
  tap(f);
  check(f, 'iceMelt');
  return f;
}

function dive() {
  const f = deploy();
  for (const [seconds, key] of [[6, 'D'], [6.5, 'A'], [7, 'D'], [7, 'A']]) {
    hold(f, seconds, key);
    assert.equal(f.result, null);
    assert.equal(Math.abs(f.iceX), ICE_REACH);
    const snapshot = { ...f };
    hold(f, 2);
    assert.equal(f.probeHeat, 0);
    assert.equal(f.icePath, snapshot.icePath);
    assert.ok(snapshot.probeHeat > 0);
  }
  assert.equal(hold(f, 4, 'E'), 'dive');
  assert.equal(flyEuropaIce(f, controls.E, 1 / 120), undefined);
  assert.equal(f.iceDepth, SHELL_DEPTH);
  assert.equal(f.iceX, -ICE_REACH);
  assert.ok(validIcePath(f.icePath));
  f.stage = 'subDive';
  assert.ok(!europaOnIce(f) && safeEuropaIce(f));
  return f;
}

function recover(f) {
  Object.assign(f, europaWinchFields());
  check(f, 'iceWinch');
  const path = f.icePath;
  hold(f, 2.25, 'E');
  assert.ok(f.tension > 0 && f.iceDepth < SHELL_DEPTH);
  const depth = f.iceDepth;
  hold(f, 2);
  assert.equal(f.tension, 0);
  assert.equal(f.iceDepth, depth);
  for (let i = 0; i < 80 && f.stage === 'iceWinch'; i++) {
    hold(f, 0.4, f.tension > 0.45 ? 'Q' : 'E');
    assert.equal(f.icePath, path);
    near(f.iceX, tunnelX(path, f.iceDepth));
  }
  check(f, 'europaLift');
  assert.ok(f.vialRecovered && f.iceDepth === 0 && f.iceX === 0);
}

test('land, deploy, melt a 6 km tunnel, recover the vial and reach the waiting orbiter', () => {
  const f = dive();
  const snapshot = { ...f };
  recover(f);
  assert.equal(snapshot.iceDepth, SHELL_DEPTH);
  hold(f, 4, 'E');
  tap(f);
  assert.equal(f.stage, 'europaLift');
  hold(f, 1, 'E');
  tap(f);
  check(f, 'europaClimb');
  hold(f, 12.1);
  check(f, 'europaOrbit');
  near(f.altitude, 100000);
  const coastFuel = f.landerFuel, coastSpeed = f.speed;
  assert.equal(tap(f), 'rendezvous');
  near(coastFuel - f.landerFuel, Math.ceil(f.speed - coastSpeed));
  assert.equal(tap(f), undefined);
  assert.ok(f.europaOrbitReached && f.landerFuel >= EUROPA_RCS && f.landerFuel < coastFuel);
  assert.equal(f.condition, start().condition);
  assert.equal(f.propellant, start().propellant);
  assert.ok(f.missionTime > start().missionTime + 30 * 86400);
  Object.assign(f, { stage: 'europaDock', x: 3, y: -1.5 });
  assert.ok(safeEuropaIce(f));
  assert.ok(!safeEuropaIce({ ...f, vialRecovered: false }));
  assert.ok(!safeEuropaIce({ ...f, landerFuel: f.landerFuel + 1 }));
  Object.assign(f, { stage: 'escapeBelt', homebound: true, landerFuel: f.landerFuel - 16 });
  assert.ok(safeEuropaIce(f));
  assert.ok(safeEuropaIce({ ...f, stage: 'entry', altitude: 150000, speed: 7600 }));
});

test('one thumb can follow the live steering, cooling and cable prompts', () => {
  const f = start();
  for (let i = 0; i < 300 && f.stage !== 'europaLift' && !f.result; i++) {
    const { message } = europaIceInstruments(f);
    if (f.stage === 'europaLanded') tap(f);
    else {
      const key = promptedCommand(f, message.match(/^Hold (\w+)/)?.[1]);
      if (key) assert.ok(europaIceLabels(f)[key === ' ' ? 'Space' : 'Key' + key]);
      const event = hold(f, 0.4, key === ' ' ? 'Space' : key);
      if (event === 'dive') Object.assign(f, europaWinchFields());
    }
  }
  check(f, 'europaLift');
});

test('surface contact resolves terrain height, drift, sink, and the last usable drop of descent fuel', () => {
  for (const [fields, result] of [[{ x: 36 }, 'Fractured ice'], [{ vx: 2 }, 'Skidded on ice'],
    [{ sink: 3 }, 'Hard ice landing']]) {
    const f = { ...start(), x: 0, y: 0, vx: 0, vy: 0, sink: 1, ...fields };
    f.altitude = iceHeight(f.x, f.y) + 0.001;
    hold(f, 0.1, 'E');
    assert.equal(f.result, result);
    assert.equal(f.altitude, iceHeight(f.x, f.y));
    assert.ok(europaIceHelp(f));
  }
  const f = start();
  const { stopX, stopY } = iceLanding(f);
  hold(f, 3, 'Space');
  near(f.x, stopX);
  near(f.y, stopY);
  near(f.sink, 0);
  hold(f, 50, 'Space');
  assert.equal(f.result, 'Ice descent fuel depleted');
  near(iceDescentFuel(f), 0);
});

test('rock strike, thermal overload, cable overload and early cutoff all end the attempt', () => {
  const straight = deploy(), hot = { ...straight };
  hold(straight, 6, 'E');
  assert.equal(straight.result, 'Rock strike');
  hold(hot, 11, 'D');
  assert.equal(hot.result, 'Cryobot overheated');
  const f = dive();
  const cable = { ...f, ...europaWinchFields() };
  hold(cable, 25, 'E');
  assert.equal(cable.result, 'Cable snapped');
  assert.ok(!cable.vialRecovered);
  recover(f);
  const empty = { ...f, vialRecovered: false };
  hold(empty, 5, 'E');
  assert.equal(empty.boostBurn, 0);
  hold(f, 0.5, 'E');
  hold(f, 10);
  assert.equal(f.result, 'Europa launch failed');
});

test('heat and tension limits apply at exactly 100% regardless of tick size', () => {
  const hot = deploy(), cable = { ...dive(), ...europaWinchFields(), tension: 0.925 };
  for (const [initial, key, seconds, result] of [[hot, 'D', 10, 'Cryobot overheated'], [cable, 'E', 1, 'Cable snapped']]) {
    const ticks = { ...initial };
    hold(ticks, seconds - 1 / 120, key);
    assert.equal(ticks.result, null);
    hold(ticks, 1 / 120, key);
    flyEuropaIce(initial, controls[key], seconds);
    assert.equal(ticks.result, result);
    assert.equal(initial.result, result);
  }
});

test('reject unfinished or impossible tunnels and inconsistent landing and recovery evidence', () => {
  const f = dive();
  const { icePath } = f;
  for (const path of ['', icePath.slice(1), 'R'.repeat(icePath.length), 'D'.repeat(icePath.length),
    icePath.slice(0, -1) + '?']) assert.ok(!validIcePath(path));
  for (const fields of [{ icePath: '' }, { siteX: 9 }, { iceSink: 3 }, { iceDrift: 2 }, { iceLanded: false },
    { iceDepth: 0 }, { iceX: 0 }, { breakthrough: false }, { vialAttached: true }, { vialRecovered: true },
    { descentBurn: 0 }, { stage: 'iceWinch' }, { stage: 'europaLift' }]) {
    assert.ok(!safeEuropaIce({ ...f, ...fields }), JSON.stringify(fields));
  }
  recover(f);
  assert.ok(!safeEuropaIce({ ...f, icePath: '' }));
  assert.ok(!safeEuropaIce({ ...f, vialAttached: false }));
});

test('fractional steering and cooling survive replay, including the slow winch and a late turn', () => {
  const f = deploy();
  flyEuropaIce(f, controls.D, 1.31);
  assert.ok(f.iceDepth % 25 > 0);
  const retry = JSON.parse(JSON.stringify(f));
  for (const flight of [f, retry]) {
    flyEuropaIce(flight, controls.E, 4.69);
    for (const [seconds, key] of [[6.5, 'A'], [7, 'D'], [7, 'A'], [3.5, 'E']]) {
      flyEuropaIce(flight, {}, 2);
      flyEuropaIce(flight, controls[key], seconds);
    }
    assert.equal(flight.result, null);
    assert.ok(validIcePath(flight.icePath));
  }
  assert.deepEqual(f, retry);
  Object.assign(f, europaWinchFields());
  check(f, 'iceWinch');
  hold(f, 35, 'Q');
  check(f, 'europaLift');
  f.landerFuel -= iceDescentFuel(f);
  hold(f, 68, 'E');
  assert.ok(!f.throttle && f.climb < 0);
  tap(f);
  assert.equal(f.stage, 'europaClimb');
  hold(f, 13);
  assert.equal(tap(f), 'rendezvous');
  assert.equal(f.landerFuel, EUROPA_RCS);
});
