import test from 'node:test';
import assert from 'node:assert/strict';
import { inEntryCorridor } from './return.mjs';
import {
  AU, DAY, MARS_TRANSFER_CAPACITY, MIN_MARS_INBOUND, MIN_MARS_OUTBOUND, flyMarsTransfer,
  marsTransferCoast, marsTransferFields, marsTransferMap, marsTransferNode, marsTransferPlan,
  marsTransferTrim, marsTransferring,
} from './mars-transfer.mjs';
import { marsTransferHelp, marsTransferInstruments, marsTransferLabels } from './mars-transfer-guidance.mjs';
import { drawMarsTransferMap } from './mars-transfer-map.mjs';

const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-5, a + ' vs ' + b);
const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
const space = { brake: true };
const tap = (flight, command) => flyMarsTransfer(flight, command, 0);
const start = homebound => ({
  ...marsTransferFields(homebound), elapsed: 41, missionTime: homebound ? 310 * DAY : 430,
  propellant: MARS_TRANSFER_CAPACITY, condition: 98,
});

function adjust(flight, taps) {
  for (let i = 0; i < Math.abs(taps); i++) tap(flight, { right: Math.sign(taps) });
}

function inject(flight, offset = 0) {
  adjust(flight, marsTransferPlan(flight).taps + offset);
  const plan = marsTransferPlan(flight);
  assert.ok(plan.ready);
  tap(flight, space);
  assert.ok(marsTransferCoast(flight));
  return plan;
}

function checkCue(flight, action) {
  assert.ok(marsTransferring(flight));
  assert.equal(marsTransferLabels(flight).Space, action);
  assert.ok(marsTransferHelp(flight).length);
  const cue = marsTransferInstruments(flight);
  assert.equal(cue.metrics.length, 4);
  assert.doesNotMatch(JSON.stringify(cue), /NaN|undefined|Infinity/);
  return cue;
}

for (const homebound of [false, true]) {
  const name = homebound ? 'Earth' : 'Mars';
  test(name + ' launch, midcourse trim and arrival follow the preview and stop warp', () => {
    const f = start(homebound);
    const before = { ...f };
    assert.match(checkCue(f, 'Burn').message, /A ×4/);
    tap(f, space);
    assert.deepEqual(f, before);
    const p = inject(f);
    assert.equal(Math.round(p.duration / DAY), 259);
    assert.equal(f.propellant, before.propellant - p.injection);
    near(f.missionTime, before.missionTime + p.delay);
    checkCue(f, 'Map');
    assert.ok(!marsTransferMap(f));
    const quarter = p.duration / (4 * p.warp);
    flyMarsTransfer(f, space, quarter);
    checkCue(f, 'Ship');
    assert.ok(marsTransferMap(f));
    near(distance(marsTransferPlan(f).ship, p.path(p.duration / 4)), 0);
    flyMarsTransfer(f, {}, 100);
    assert.ok(marsTransferTrim(f) && marsTransferMap(f));
    assert.equal(f.transferTime, p.midpoint);
    near(f.missionTime, p.departureTime + p.midpoint);
    const hold = { ...f };
    assert.equal(checkCue(f, 'Trim').warning, true);
    flyMarsTransfer(f, space, 2);
    assert.deepEqual(f, { ...hold, elapsed: hold.elapsed + 2 });
    const trim = marsTransferPlan(f);
    assert.ok(!trim.inside);
    adjust(f, trim.trimTaps);
    const corrected = marsTransferPlan(f);
    assert.ok(corrected.ready);
    near(distance(trim.ship, corrected.ship), 0);
    near(distance(trim.path(p.duration), corrected.path(p.duration)), 20);
    assert.equal(corrected.trim, p.trim);
    tap(f, space);
    assert.ok(marsTransferCoast(f));
    assert.equal(f.propellant, before.propellant - p.cost);
    flyMarsTransfer(f, {}, quarter);
    near(distance(marsTransferPlan(f).ship, p.path(p.duration * 0.75)), 0);
    flyMarsTransfer(f, {}, 100);
    checkCue(f, homebound ? 'Enter' : 'Capture');
    const arrival = marsTransferPlan(f);
    near(distance(arrival.ship, p.path(p.duration)), 0);
    near(homebound ? arrival.earthDistance : arrival.marsDistance, (homebound ? 6371 : 3390) + p.aim);
    flyMarsTransfer(f, {}, 10);
    near(f.missionTime, p.departureTime + p.duration);
    near(f.elapsed, before.elapsed + 2 * quarter + 212);
    assert.equal(tap(f, space), homebound ? 'entry' : 'mars');
    if (homebound) assert.ok(inEntryCorridor(f.entryBurn));
    assert.equal(f.condition, before.condition);
  });

  test(name + ' launch guidance finds every energy window from both limits', () => {
    const f = start(homebound);
    let previous;
    for (let i = 0; i < 4; i++) {
      for (const limit of [-10, 10]) {
        adjust(f, limit * 2);
        assert.equal(f.windowOffset, limit);
        const plan = marsTransferPlan(f);
        assert.ok(!plan.aligned);
        assert.ok(plan.miss > 1e7);
        adjust(f, plan.taps);
        const aligned = marsTransferPlan(f);
        assert.ok(aligned.ready);
        near(aligned.miss, 0);
        if (previous) {
          assert.ok(aligned.injection > previous.injection);
          assert.ok(aligned.duration < previous.duration);
        }
      }
      previous = marsTransferPlan(f);
      tap(f, { up: 1 });
    }
    assert.equal(f.burnIndex, 3);
    const p = marsTransferPlan(f);
    tap(f, { right: 1 });
    const late = marsTransferPlan(f);
    assert.ok(late.ready && late.trim > p.trim);
    assert.ok(distance(p.target, late.target) > 1e6);
    near(late.delay - p.delay, DAY);
  });

  test(name + ' exact windows stay available and the hold is at closest approach', () => {
    for (let burnIndex = 0; burnIndex < 4; burnIndex++) {
      const f = { ...start(homebound), burnIndex, windowOffset: 0 };
      const { departureTime } = marsTransferPlan(f);
      f.missionTime = departureTime;
      near(marsTransferPlan(f).delay, 0);
      f.missionTime -= DAY;
      tap(f, { right: -1 });
      near(marsTransferPlan(f).delay, 0);
      for (const windowOffset of [-1, 0, 1]) {
        const p = marsTransferPlan({ ...f, windowOffset });
        const planet = homebound ? p.earth : p.mars;
        const range = t => distance(p.path(t), planet(t));
        near(range(p.duration), (homebound ? 6371 : 3390) + p.periapsis);
        assert.ok(range(p.duration - 1) > range(p.duration));
        assert.ok(range(p.duration + 1) > range(p.duration));
      }
    }
  });

  test(name + ' minimum budget protects reserves through every trim command', () => {
    const f = start(homebound);
    f.transferReserve += 50;
    f.propellant = f.transferReserve + (homebound ? MIN_MARS_INBOUND : MIN_MARS_OUTBOUND);
    adjust(f, -4);
    tap(f, { up: 1 });
    tap(f, space);
    assert.ok(marsTransferNode(f));
    assert.match(checkCue(f, 'Burn').message, /Tap S/);
    tap(f, { up: -1 });
    tap(f, { right: -1 });
    tap(f, space);
    assert.ok(marsTransferNode(f));
    const plan = inject(f);
    flyMarsTransfer(f, {}, 30);
    for (let index = -6; index <= 6; index++) {
      const trial = { ...f };
      adjust(trial, index);
      const trim = marsTransferPlan(trial);
      if (!trim.ready) {
        tap(trial, space);
        assert.ok(marsTransferTrim(trial));
      }
      adjust(trial, trim.trimTaps);
      tap(trial, space);
      assert.ok(marsTransferCoast(trial));
      assert.equal(trial.propellant, trial.transferReserve);
      flyMarsTransfer(trial, {}, 30);
      near(distance(plan.target, marsTransferPlan(trial).ship), (homebound ? 6371 : 3390) + plan.periapsis);
      tap(trial, space);
      if (homebound) assert.ok(inEntryCorridor(trial.entryBurn));
    }
  });
}

test('return window preserves both planetary longitudes through the Mars stay', () => {
  const f = start(false);
  const outward = inject(f, -1);
  flyMarsTransfer(f, {}, 40);
  adjust(f, marsTransferPlan(f).trimTaps);
  tap(f, space);
  flyMarsTransfer(f, {}, 40);
  assert.equal(tap(f, space), 'mars');
  f.missionTime += 17 * DAY;
  Object.assign(f, marsTransferFields(true));
  const back = inject(f);
  assert.ok(back.delay > 400 * DAY && back.delay < 500 * DAY);
  const gap = back.departureTime - outward.departureTime;
  for (const planet of ['earth', 'mars']) near(distance(outward[planet](gap), back[planet](0)), 0);
  assert.ok(Math.abs(outward.sunDistance - AU) < 7000);
  assert.ok(back.sunDistance > 1.52 * AU);
  const late = { ...start(true), missionTime: back.departureTime + 10 * DAY };
  const next = inject(late);
  near(Math.round((next.departureTime - back.departureTime) / DAY), 780);
  flyMarsTransfer(f, {}, 40);
  adjust(f, marsTransferPlan(f).trimTaps);
  tap(f, space);
  flyMarsTransfer(f, {}, 40);
  assert.equal(tap(f, space), 'entry');
  assert.equal(f.propellant, MARS_TRANSFER_CAPACITY - outward.cost - back.cost);
});

test('zero-time warp and chart taps replay deterministically from a flat snapshot', () => {
  const f = start(false);
  const plan = inject(f);
  for (let i = 0; i < 6; i++) tap(f, { forward: -1 });
  assert.equal(marsTransferPlan(f).warp, 1);
  flyMarsTransfer(f, space, 1);
  assert.equal(f.transferTime, 1);
  assert.ok(marsTransferMap(f));
  const replay = JSON.parse(JSON.stringify(f));
  for (const state of [f, replay]) {
    tap(state, space);
    assert.ok(!marsTransferMap(state));
    for (let i = 0; i < 6; i++) tap(state, { forward: 1 });
    assert.equal(marsTransferPlan(state).warp, plan.warp);
    flyMarsTransfer(state, {}, 100);
    adjust(state, -20);
    assert.equal(state.trimStep, -6);
    adjust(state, 20);
    assert.equal(state.trimStep, 6);
    adjust(state, marsTransferPlan(state).trimTaps);
    tap(state, space);
  }
  assert.deepEqual(f, replay);
});

test('the solar map keeps all three bodies inside desktop and phone flight areas', t => {
  const original = globalThis.devicePixelRatio;
  t.after(() => {
    if (original === undefined) delete globalThis.devicePixelRatio;
    else globalThis.devicePixelRatio = original;
  });
  globalThis.devicePixelRatio = 2;
  for (const [width, height] of [[320, 340], [700, 125], [1200, 620]]) {
    const ctx = {};
    for (const name of ['setTransform', 'clearRect', 'save', 'restore', 'beginPath', 'arc', 'setLineDash',
      'stroke', 'lineTo', 'fill', 'translate', 'rotate', 'scale', 'moveTo', 'closePath', 'strokeText',
      'fillText', 'fillRect', 'strokeRect']) ctx[name] = (...args) => {
        for (const arg of args) if (typeof arg === 'number') assert.ok(Number.isFinite(arg));
      };
    const canvas = { clientWidth: width, clientHeight: height + 200, getContext: () => ctx };
    const view = { left: width / 2, right: width / 2, up: 75, down: height - 75, centerY: 125 };
    for (const homebound of [false, true]) {
      const f = start(homebound);
      function check() {
        assert.ok(marsTransferMap(f));
        const plot = drawMarsTransferMap(canvas, f, view, marsTransferPlan(f));
        near(plot.centerY, height / 2 + 50);
        for (const p of [plot.sun, plot.earth, plot.mars]) {
          assert.ok(Math.abs(p.x) + p.radius < width / 2);
          assert.ok(Math.abs(p.y) + p.radius < height / 2);
        }
        near(distance(plot.earth, plot.sun) * 1.52368, distance(plot.mars, plot.sun));
      }
      check();
      inject(f);
      flyMarsTransfer(f, space, 3);
      check();
      flyMarsTransfer(f, {}, 100);
      check();
    }
  }
});
