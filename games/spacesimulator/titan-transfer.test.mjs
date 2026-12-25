import test from 'node:test';
import assert from 'node:assert/strict';
import { earthEntry } from './odyssey-flight.mjs';
import { inEntryCorridor } from './return.mjs';
import { TITAN_CHUTE } from './titan-entry.mjs';
import {
  DAY, TITAN_TRANSFER_CAPACITY, TITAN_TRANSFER_STAGES, flyTitanTransfer, safeTitanTransfer, titanTransferCoast,
  titanTransferFields, titanTransferMap, titanTransferPlan, titanTransferTap, titanTransferring,
} from './titan-transfer.mjs';
import { titanTransferHelp, titanTransferInstruments, titanTransferLabels } from './titan-transfer-guidance.mjs';
import { drawTitanTransferMap } from './titan-transfer-map.mjs';

const start = () => ({
  ...titanTransferFields(false), propellant: TITAN_TRANSFER_CAPACITY, condition: 98, missionTime: 1123.75,
  elapsed: 75.5, orbitTime: 51, result: null,
});
const tick = (f, dt, controls = {}) => flyTitanTransfer(f, controls, dt);
const press = f => tick(f, 0, { brake: true });
const pulse = (f, count, axis = 'right') => {
  for (let n = 0; n < Math.abs(count); n++) tick(f, 0, { [axis]: Math.sign(count) });
};
function approach(fast = false) {
  const f = start();
  if (fast) pulse(f, 1);
  press(f);
  tick(f, fast ? 8 : 11);
  return f;
}
function cross(f, offset = 0, angle = 24) {
  pulse(f, offset - f.ringOffset);
  pulse(f, (angle - f.ringAngle) / 6, 'up');
  tick(f, 10);
}
function atmosphere() {
  const f = approach();
  cross(f);
  tick(f, 8);
  assert.equal(f.stage, 'titanShield');
  return f;
}
function deploy(f, right = 1) {
  tick(f, 17, { right });
  assert.ok(titanTransferPlan(f).ready);
  press(f);
  assert.equal(f.stage, 'titanCanopy');
  assert.equal(tick(f, 7), 'deploy');
  f.stage = 'localAircraft';
}
function recover(f) {
  f.missionTime += 7200;
  Object.assign(f, titanTransferFields(true));
  press(f);
  tick(f, 8);
  assert.equal(f.stage, 'titanBoost');
}

test('every fresh stage resumes through both handoffs and a centered Earth entry', () => {
  const f = start();
  for (const stage of TITAN_TRANSFER_STAGES) {
    assert.equal(f.stage, stage);
    assert.ok(titanTransferring(f));
    assert.ok(safeTitanTransfer(JSON.parse(JSON.stringify(f)), { maxDockWear: 2 }), stage);
    assert.ok(!safeTitanTransfer({ ...f, propellant: f.propellant + 1 }), stage);
    assert.ok(!safeTitanTransfer({ ...f, condition: f.condition - 1 }, { maxDockWear: 2 }));
    assert.ok(titanTransferHelp(f).length);
    const cue = titanTransferInstruments(f);
    assert.equal(cue.metrics.length, 4);
    assert.doesNotMatch(JSON.stringify(cue), /NaN|undefined|Infinity/);
    for (const key of Object.keys(titanTransferLabels(f))) {
      const hold = key !== 'Space' && ['titanShield', 'titanCanopy'].includes(stage);
      assert.equal(titanTransferTap(f, key), !hold);
    }
    const before = f.missionTime;
    if (titanTransferCoast(f) || stage === 'titanClimb') {
      const { duration, warp } = titanTransferPlan(f);
      tick(f, duration / warp);
      assert.equal(f.missionTime, before + duration);
    } else if (stage === 'cassiniPass') {
      cross(f);
      assert.equal(f.condition, start().condition);
    } else if (stage === 'titanShield') {
      tick(f, 17, { right: 1 });
      press(f);
    } else if (stage === 'titanCanopy') {
      assert.equal(tick(f, 7), 'deploy');
      assert.ok(f.wingsReleased && f.titanOffset > 0);
      assert.equal(tick(f, 1), undefined);
      f.stage = 'localAircraft';
      assert.ok(safeTitanTransfer(f));
      const fuel = f.propellant;
      f.missionTime += DAY;
      Object.assign(f, titanTransferFields(true));
      assert.equal(f.propellant, fuel);
    } else if (stage === 'titanEarth') {
      press(f);
      assert.equal(f.stage, stage);
      pulse(f, -3);
      assert.equal(press(f), 'entry');
      assert.equal(f.entryBurn, 90);
      earthEntry(f);
    } else {
      if (stage === 'titanBoost') pulse(f, 4);
      press(f);
    }
  }
  assert.equal(f.stage, 'entry');
  assert.ok(safeTitanTransfer(f));
  for (const [field, value] of Object.entries({
    ringAngle: 12, ringOffset: 4, titanPass: 1.5, returnPass: 1, missionTime: f.missionTime - 1,
    homebound: false, returnEpoch: 0, entryBurn: 78, shieldHeight: 95000, shieldSpeed: 0, wingsReleased: false,
  })) assert.ok(!safeTitanTransfer({ ...f, [field]: value }), field);
});

test('fractional warp, chart toggle and the fast injection change pilot and mission clocks independently', () => {
  const f = start();
  press(f);
  pulse(f, -5, 'forward');
  assert.equal(titanTransferPlan(f).warp, 1);
  assert.ok(!titanTransferMap(f));
  press(f);
  assert.ok(titanTransferMap(f));
  tick(f, 0.125);
  assert.equal(f.missionTime, start().missionTime + 0.125);
  assert.equal(f.elapsed, start().elapsed + 0.125);
  assert.ok(!safeTitanTransfer(f));
  pulse(f, 3, 'forward');
  tick(f, 11);
  const fast = approach(true);
  assert.equal(f.missionTime - fast.missionTime, 600 * DAY);
  assert.equal(f.propellant - fast.propellant, 700);
  assert.equal(f.showTrajectory, false);
  assert.ok(safeTitanTransfer(fast));
});

test('the first tap starts the ring clock, and the last correction can avert an impact or fuel shortfall', () => {
  const f = approach();
  tick(f, 40);
  assert.ok(safeTitanTransfer(f));
  pulse(f, -1);
  tick(f, 9.5);
  assert.equal(titanTransferPlan(f).secondsLeft.toFixed(1), '0.5');
  const retry = JSON.parse(JSON.stringify(f));
  tick(f, 0.5);
  assert.equal(f.result, 'Ring impact');
  assert.ok(!safeTitanTransfer(f));
  pulse(retry, -5);
  tick(retry, 0.5);
  assert.equal(retry.stage, 'titanCoast');
  const steep = approach();
  cross(steep);
  assert.ok(steep.condition > retry.condition);
  assert.ok(steep.propellant < retry.propellant);
  const damaged = retry.condition;
  tick(retry, 8);
  deploy(retry);
  assert.equal(retry.condition, damaged);
  assert.ok(safeTitanTransfer(retry, { maxDockWear: 2 }));
  assert.ok(!safeTitanTransfer({ ...retry, condition: 99 }));
  retry.condition -= 3;
  recover(retry);
  assert.equal(retry.condition, damaged - 3);
  assert.ok(safeTitanTransfer(retry, { maxDockWear: 2, maxLocalWear: 3 }));
  const fast = approach(true);
  pulse(fast, -6);
  pulse(fast, 4, 'up');
  const short = { ...fast };
  tick(short, 10);
  assert.equal(short.result, 'Escape fuel short');
  assert.match(titanTransferInstruments(fast).message, /Tap S/);
  pulse(fast, -1, 'up');
  tick(fast, 10);
  assert.ok(safeTitanTransfer(fast));
});

test('bank through peak heating, respect the chute interlock and deploy before the floor', () => {
  const f = atmosphere();
  tick(f, 25);
  assert.ok(safeTitanTransfer(f));
  tick(f, 0.4, { right: 1 });
  press(f);
  assert.equal(f.stage, 'titanShield');
  const late = { ...f };
  tick(f, 19);
  assert.equal(f.result, 'Titan shield lost');
  tick(late, 21, { right: 1 });
  assert.equal(late.result, 'Missed Titan chute');
  const left = atmosphere(), right = atmosphere();
  deploy(left, -1);
  deploy(right, 1);
  assert.equal(left.titanOffset, -right.titanOffset);
  assert.ok(Math.abs(left.titanOffset) <= TITAN_CHUTE.drift);
  assert.ok(!safeTitanTransfer({ ...left, titanOffset: TITAN_CHUTE.drift + 1 }));
});

test('fractional entry and canopy steering replay exactly from the recorded scalar state', () => {
  const f = atmosphere();
  for (let i = 0; i < 2040; i++) tick(f, 1 / 120, { right: -1 });
  press(f);
  assert.equal(f.stage, 'titanCanopy');
  assert.ok(safeTitanTransfer(f));
  tick(f, 2.5, { right: 1 });
  assert.ok(Math.abs(f.titanOffset) < 10);
  assert.ok(!safeTitanTransfer(f));
  const replay = JSON.parse(JSON.stringify(f));
  for (const state of [f, replay]) {
    assert.equal(tick(state, 4.51, { right: 1 }), 'deploy');
    assert.equal(state.titanOffset, TITAN_CHUTE.drift);
    state.stage = 'localAircraft';
    assert.ok(safeTitanTransfer(state));
  }
  assert.deepEqual(f, replay);
});

test('a chute checkpoint must have survived peak heating even on a late deployment', () => {
  const f = atmosphere();
  tick(f, 20, { right: 1 });
  press(f);
  assert.equal(f.stage, 'titanCanopy');
  assert.ok(Math.abs(f.shieldHeight - 100000) < 1e-6);
  assert.ok(safeTitanTransfer(f));
  // 107 m/s at 100 km requires almost no bank through the heating peak.
  assert.ok(!safeTitanTransfer({ ...f, shieldSpeed: 107, titanOffset: 0 }));
});

test('every affordable ring angle leaves enough fuel for all legal flybys and Earth passes', () => {
  for (const fast of [true, false]) for (const angle of [6, 12, 18, 24, 30]) for (const offset of [0, 1, 2, 3]) {
    const f = approach(fast);
    cross(f, offset, angle);
    if (f.result) continue;
    assert.ok(safeTitanTransfer(f));
    tick(f, 8);
    deploy(f);
    recover(f);
    const missed = { ...f };
    pulse(missed, 1);
    tick(missed, 8);
    assert.equal(missed.result, 'Missed Titan boost');
    for (const pass of [-1, 0, 1]) for (const entry of [-1, 0, 1]) {
      const trial = { ...f };
      pulse(trial, 4 + pass);
      assert.ok(titanTransferPlan(trial).delta > 1000);
      tick(trial, 8);
      tick(trial, 11);
      pulse(trial, -3 + entry);
      assert.equal(press(trial), 'entry');
      assert.ok(inEntryCorridor(trial.entryBurn));
      assert.ok(trial.propellant >= 0);
      earthEntry(trial);
      assert.ok(safeTitanTransfer(trial));
    }
  }
});

test('all route charts and chase gauges fit the free flight area in three aspect ratios', t => {
  const old = globalThis.devicePixelRatio;
  t.after(() => {
    if (old === undefined) delete globalThis.devicePixelRatio;
    else globalThis.devicePixelRatio = old;
  });
  globalThis.devicePixelRatio = 2;
  const panels = [];
  const ctx = new Proxy({}, { get: (_, method) => (...args) => {
    if (method === 'fillRect') panels.push(args);
    assert.ok(args.filter(arg => typeof arg === 'number').every(Number.isFinite));
  } });
  for (const [width, height] of [[320, 340], [700, 125], [1200, 620]]) {
    const canvas = { clientWidth: width, clientHeight: height + 180, getContext: () => ctx };
    const view = { left: width / 2, right: width / 2, up: height / 3, down: 2 * height / 3, centerY: height / 2 };
    for (const stage of TITAN_TRANSFER_STAGES) {
      const f = { ...start(), stage, showTrajectory: true, homebound: stage === 'titanBoost' };
      if (!titanTransferMap(f)) continue;
      panels.length = 0;
      const plot = drawTitanTransferMap(canvas, f, view, titanTransferPlan(f));
      if (!plot) {
        const [x, , w, h] = panels[0];
        assert.ok(x > -width / 2 && x + w < width / 2 && h < height);
        continue;
      }
      for (const [body, p] of Object.entries(plot)) {
        const extent = p.radius * (body === 'saturn' ? 2.27 : 1);
        assert.ok(Math.abs(p.x) + extent < width / 2);
        assert.ok(Math.abs(p.y) + extent < height / 2);
      }
    }
  }
});
