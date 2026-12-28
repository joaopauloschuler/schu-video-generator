import test from 'node:test';
import assert from 'node:assert/strict';
import { earthEntry } from './odyssey-flight.mjs';
import { inEntryCorridor } from './return.mjs';
import {
  DAY, EUROPA_TRANSFER_CAPACITY, EUROPA_TRANSFER_STAGES, europaTransferCoast, europaTransferFields,
  europaTransferMap, europaTransferPlan, europaTransferTap, europaTransferring, flyEuropaTransfer, safeEuropaTransfer,
} from './europa-transfer.mjs';
import { europaTransferHelp, europaTransferInstruments, europaTransferLabels } from './europa-transfer-guidance.mjs';
import { drawEuropaTransferMap } from './europa-transfer-map.mjs';

const start = () => ({
  ...europaTransferFields(false), elapsed: 98, missionTime: 1234.5,
  propellant: EUROPA_TRANSFER_CAPACITY, condition: 98, orbitTime: 60, result: null,
});
const tap = (flight, command) => flyEuropaTransfer(flight, command, 0);
const commit = flight => tap(flight, { brake: true });
const wait = (flight, seconds) => flyEuropaTransfer(flight, {}, seconds);

function steer(flight, count) {
  for (let i = 0; i < Math.abs(count); i++) tap(flight, { right: Math.sign(count) });
}

function outbound(path = 1, fast = false) {
  const f = start();
  if (fast) tap(f, { up: 1 });
  steer(f, -4);
  commit(f);
  wait(f, 6);
  steer(f, 3);
  commit(f);
  wait(f, 8);
  wait(f, fast ? 9 : 12);
  assert.equal(f.stage, 'ganymedeBrake');
  steer(f, -4);
  commit(f);
  assert.equal(f.stage, 'approachBelt');
  steer(f, path - 1);
  return f;
}

function returnFlight(f) {
  commit(f);
  wait(f, 12);
  assert.equal(commit(f), 'captured');
  f.stage = 'iceSortie';
  assert.ok(safeEuropaTransfer(f));
  f.missionTime += DAY;
  Object.assign(f, europaTransferFields(true));
  assert.ok(safeEuropaTransfer(f));
  return f;
}

function instruments(f) {
  assert.ok(europaTransferring(f));
  assert.ok(europaTransferTap(f, 'Space'));
  assert.ok(europaTransferLabels(f).Space);
  assert.ok(europaTransferHelp(f).length);
  const cue = europaTransferInstruments(f);
  assert.equal(cue.metrics.length, 4);
  assert.doesNotMatch(JSON.stringify(cue), /NaN|undefined|Infinity/);
  return cue;
}

test('round trip from Kestrel to capture and from rendezvous to the Earth entry interface', () => {
  const f = start();
  const commands = { venusAim: -4, earthAim: 3, ganymedeBrake: -4, ganymedeBoost: 4, terraAim: 4 };
  const checkpoints = [];
  for (const stage of EUROPA_TRANSFER_STAGES) {
    assert.equal(f.stage, stage);
    assert.ok(safeEuropaTransfer(f), stage);
    assert.ok(!safeEuropaTransfer({ ...f, propellant: f.propellant - 1 }));
    checkpoints.push(JSON.parse(JSON.stringify(f)));
    instruments(f);
    if (europaTransferCoast(f)) {
      const { duration, warp } = europaTransferPlan(f);
      const old = f.missionTime;
      wait(f, duration / warp);
      assert.equal(f.missionTime, old + duration);
      continue;
    }
    const before = { ...f };
    if (commands[stage]) {
      commit(f);
      assert.deepEqual(f, before);
      steer(f, commands[stage]);
      assert.equal(instruments(f).warning, false);
      assert.ok(!safeEuropaTransfer(f));
    }
    const plan = europaTransferPlan(f);
    assert.ok(plan.ready);
    const handoff = commit(f);
    assert.equal(f.propellant, before.propellant - plan.cost);
    if (stage === 'europaCapture') {
      assert.equal(handoff, 'captured');
      f.stage = 'iceSortie';
      f.missionTime += 2 * DAY;
      assert.ok(safeEuropaTransfer(f));
      Object.assign(f, europaTransferFields(true));
    } else if (stage === 'terraAim') {
      assert.equal(handoff, 'entry');
      assert.ok(inEntryCorridor(f.entryBurn));
      assert.equal(f.entryBurn, 90);
      earthEntry(f);
      assert.equal(f.stage, 'entry');
      assert.equal(f.burn, 90);
    } else assert.equal(handoff, undefined);
  }
  assert.equal(f.condition, start().condition - 24);
  assert.ok(safeEuropaTransfer(f));
  assert.equal(f.missionTime, start().missionTime + 2432 * DAY + (2 * 54 + 4) * 3600);
  assert.ok(checkpoints.every(safeEuropaTransfer));
  for (const [field, value] of Object.entries({
    returnEpoch: 0, outwardEpoch: f.returnEpoch, entryBurn: 92, venusPass: -3, brakePass: 1.5,
    boostPass: -1, escapePath: 3, condition: 100, homebound: false, fastTransfer: true, missionTime: f.missionTime + 1,
  })) assert.ok(!safeEuropaTransfer({ ...f, [field]: value }), field);
});

test('outgoing asymptotes change with pass altitude and fast launch buys 240 days', () => {
  const f = start();
  assert.match(instruments(f).message, /A ×4/);
  const before = { ...f };
  wait(f, 3);
  assert.deepEqual(f, { ...before, elapsed: before.elapsed + 3 });
  steer(f, -20);
  assert.equal(f.venusPass, -5);
  steer(f, 4);
  const low = europaTransferPlan(f);
  steer(f, 1);
  const center = europaTransferPlan(f);
  steer(f, 1);
  const high = europaTransferPlan(f);
  assert.ok(low.angle > center.angle && center.angle > high.angle);
  assert.ok(low.delta > center.delta && center.delta > high.delta);
  assert.ok(low.cost > center.cost && high.cost > center.cost);
  assert.ok(low.ready && center.ready && high.ready);
  const slow = outbound(), fast = outbound(1, true);
  assert.equal(slow.missionTime - fast.missionTime, 240 * DAY);
  assert.equal(slow.propellant - fast.propellant, 450);
  assert.ok(safeEuropaTransfer(fast));
});

test('Ganymede waits for the pilot, times out off course, and permits recovery on either pass', () => {
  const out = start();
  steer(out, -4);
  commit(out);
  wait(out, 20);
  steer(out, 3);
  commit(out);
  wait(out, 20);
  wait(out, 20);
  const home = returnFlight(outbound());
  commit(home);
  wait(home, 9);
  for (const checkpoint of [out, home]) {
    const f = { ...checkpoint };
    const sign = f.homebound ? 1 : -1;
    assert.ok(safeEuropaTransfer(f));
    wait(f, 18);
    assert.equal(f.missionTime, checkpoint.missionTime);
    steer(f, sign);
    wait(f, 5);
    assert.equal(europaTransferPlan(f).secondsLeft, 3);
    const retry = JSON.parse(JSON.stringify(f));
    wait(f, 3);
    assert.equal(f.result, 'Missed Ganymede');
    assert.match(europaTransferHelp(f), /Restart/);
    assert.ok(!safeEuropaTransfer(f));
    steer(retry, sign * 3);
    const pass = europaTransferPlan(retry);
    assert.ok(pass.ready && pass.delta > 1000 && pass.delta < 1300);
    wait(retry, 3);
    assert.equal(retry.result, null);
    assert.equal(retry.missionTime, checkpoint.missionTime + 7200);
    assert.equal(retry.propellant, checkpoint.propellant - pass.cost);
    assert.ok(safeEuropaTransfer(retry));
    const lock = { ...checkpoint };
    steer(lock, sign * 4);
    commit(lock);
    assert.deepEqual(retry, { ...lock, elapsed: retry.elapsed });
  }
});

test('higher crossings trade time and propellant for protection, preserving entry fuel', () => {
  const direct = returnFlight(outbound(0));
  const inclined = returnFlight(outbound(1));
  const polar = returnFlight(outbound(2));
  assert.equal(polar.condition - direct.condition, 36);
  assert.equal(polar.condition - inclined.condition, 12);
  assert.equal(polar.missionTime - direct.missionTime, 30 * 3600);
  assert.equal(direct.propellant - polar.propellant, 900);
  const fast = returnFlight(outbound(2, true));
  steer(fast, 1);
  assert.equal(europaTransferPlan(fast).affordable, false);
  assert.match(instruments(fast).message, /fuel/);
  commit(fast);
  assert.equal(fast.stage, 'escapeBelt');
  steer(fast, -1);
  assert.ok(europaTransferPlan(fast).ready);
  commit(fast);
  wait(fast, 9);
  steer(fast, 5);
  commit(fast);
  wait(fast, 15);
  steer(fast, 3);
  assert.equal(commit(fast), 'entry');
  assert.equal(fast.entryBurn, 94);
  assert.ok(fast.propellant >= 0);
  direct.condition = 12;
  assert.equal(europaTransferPlan(direct).safe, false);
  commit(direct);
  assert.equal(direct.stage, 'escapeBelt');
  steer(direct, 1);
  assert.ok(europaTransferPlan(direct).ready);
});

test('checkpoints must survive committed radiation and leave an affordable way home', () => {
  const f = outbound(2, true);
  commit(f);
  for (const stage of ['europaCoast', 'europaCapture', 'iceSortie', 'escapeBelt']) {
    assert.equal(f.stage, stage);
    // At 12% only a polar crossing is survivable, but it exceeds our reserve.
    assert.ok(!safeEuropaTransfer({ ...f, condition: 12 }), stage);
    assert.ok(safeEuropaTransfer({ ...f, condition: 13 }), stage);
    if (stage === 'europaCoast') wait(f, 12);
    else if (stage === 'europaCapture') {
      assert.equal(commit(f), 'captured');
      f.stage = 'iceSortie';
    } else if (stage === 'iceSortie') Object.assign(f, europaTransferFields(true));
  }
  steer(f, -1);
  commit(f);
  assert.equal(f.stage, 'escapeCoast');
  assert.ok(!safeEuropaTransfer({ ...f, condition: 36 }));
  assert.ok(safeEuropaTransfer({ ...f, condition: 37 }));
});

test('map toggles, fractional warp and replay preserve cumulative radiation damage', () => {
  const f = outbound();
  commit(f);
  for (let i = 0; i < 4; i++) tap(f, { forward: -1 });
  assert.equal(europaTransferPlan(f).warp, 1);
  assert.ok(!europaTransferMap(f));
  commit(f);
  assert.ok(europaTransferMap(f));
  assert.equal(europaTransferLabels(f).Space, 'Ship');
  wait(f, 0.125);
  assert.equal(f.coastSeconds, 0.125);
  assert.ok(!safeEuropaTransfer(f));
  const replay = JSON.parse(JSON.stringify(f));
  for (const state of [f, replay]) {
    for (let i = 0; i < 3; i++) tap(state, { forward: 1 });
    wait(state, 4.5);
    assert.equal(state.condition, 92);
    wait(state, 4.5);
    assert.equal(state.condition, 86);
    assert.ok(!europaTransferMap(state));
    assert.ok(safeEuropaTransfer(state));
  }
  assert.deepEqual(f, replay);
});

test('schematics keep every enlarged globe inside portrait, landscape and desktop flight areas', t => {
  const original = globalThis.devicePixelRatio;
  t.after(() => {
    if (original === undefined) delete globalThis.devicePixelRatio;
    else globalThis.devicePixelRatio = original;
  });
  globalThis.devicePixelRatio = 2;
  for (const [width, height] of [[320, 340], [700, 125], [1200, 620]]) {
    const ctx = new Proxy({}, { get: () => (...args) => {
      for (const arg of args) if (typeof arg === 'number') assert.ok(Number.isFinite(arg));
    } });
    const canvas = { clientWidth: width, clientHeight: height + 200, getContext: () => ctx };
    const view = { left: width / 2, right: width / 2, up: 75, down: height - 75, centerY: 125 };
    for (const stage of EUROPA_TRANSFER_STAGES) {
      const f = { ...start(), stage, showTrajectory: true, homebound: stage === 'ganymedeBoost' };
      if (!europaTransferMap(f)) continue;
      const plot = drawEuropaTransferMap(canvas, f, view, europaTransferPlan(f));
      for (const p of Object.values(plot)) {
        assert.ok(Math.abs(p.x) + p.radius < width / 2);
        assert.ok(Math.abs(p.y) + p.radius < height / 2);
      }
    }
  }
});

test('all accepted steering offsets leave a viable route through both belts', () => {
  const offsets = [-1, 0, 1];
  for (const fastTransfer of [false, true]) for (const venusPass of offsets) {
    for (const earthPass of offsets) for (const brakePass of offsets) {
      const f = { ...start(), fastTransfer, venusPass, earthPass };
      commit(f);
      wait(f, 6);
      commit(f);
      wait(f, 8);
      wait(f, 12);
      steer(f, -4 + brakePass);
      commit(f);
      assert.equal(f.stage, 'approachBelt');
      assert.ok(europaTransferPlan(f).ready);
      for (const approachPath of [0, 1, 2]) {
        const outward = { ...f, approachPath };
        if (!europaTransferPlan(outward).ready) continue;
        const home = returnFlight(outward);
        let options = 0;
        for (const escapePath of [0, 1, 2]) {
          const crossing = { ...home, escapePath };
          if (!europaTransferPlan(crossing).ready) continue;
          options++;
          commit(crossing);
          wait(crossing, 12);
          for (const boostPass of offsets) {
            const trial = { ...crossing };
            steer(trial, 4 + boostPass);
            commit(trial);
            wait(trial, 13);
            steer(trial, 5);
            assert.equal(commit(trial), 'entry');
            assert.ok(trial.propellant >= 0);
          }
        }
        assert.ok(options > 0);
      }
    }
  }
});
