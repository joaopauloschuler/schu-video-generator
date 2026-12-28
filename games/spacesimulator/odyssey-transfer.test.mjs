import test from 'node:test';
import assert from 'node:assert/strict';
import { inEntryCorridor } from './return.mjs';
import {
  MIN_INBOUND, MIN_OUTBOUND, flyTransfer, transferCoast, transferFields, transferMap, transferNode, transferPlan,
} from './odyssey-transfer.mjs';
import { transferInstruments, transferLabels } from './odyssey-transfer-guidance.mjs';
import { drawTransferMap } from './odyssey-transfer-map.mjs';

const STEP = 1 / 120;
const space = { brake: true };
const later = { right: 1 };
const start = homebound => ({ elapsed: 3, missionTime: 450, propellant: 6500, ...transferFields(homebound) });
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-6, a + ' vs ' + b);

function inject(flight) {
  flyTransfer(flight, later, STEP);
  flyTransfer(flight, later, STEP);
  const plan = transferPlan(flight);
  assert.ok(plan.ready);
  assert.match(transferInstruments(flight).message, /Space to burn/);
  flyTransfer(flight, space, STEP);
  assert.ok(transferCoast(flight));
  return plan;
}

for (const homebound of [false, true]) {
  const leg = homebound ? 'Earth' : 'Moon';
  test(leg + ' node → burn → coast → manual arrival follows the preview', () => {
    const flight = start(homebound);
    assert.ok(transferNode(flight) && transferMap(flight));
    assert.match(transferInstruments(flight).message, /D ×2/);
    flyTransfer(flight, space, STEP);
    assert.ok(transferNode(flight));
    assert.equal(flight.propellant, 6500);
    assert.equal(flight.missionTime, 450);
    const plan = inject(flight);
    const pilotStart = flight.elapsed;
    assert.equal(flight.propellant, 6500 - plan.injection - plan.trim);
    assert.equal(flight.missionTime, 450 + plan.delay);
    const coast = plan.duration / plan.warp;
    assert.ok(coast > 12 && coast < 25);
    for (const fraction of [0, 0.25, 0.5, 0.75, 1]) {
      if (fraction) flyTransfer(flight, {}, coast / 4);
      const { ship } = transferPlan(flight);
      const forecast = plan.path(fraction * plan.duration);
      near(ship.x, forecast.x);
      near(ship.y, forecast.y);
    }
    flyTransfer(flight, {}, STEP);
    assert.equal(flight.stage, homebound ? 'earthApproach' : 'moonCapture');
    assert.equal(flight.transferTime, plan.duration);
    const arrival = transferPlan(flight);
    near(homebound ? arrival.earthDistance : arrival.moonDistance, homebound ? 6521 : 1837);
    flyTransfer(flight, {}, 5);
    assert.equal(flight.missionTime, 450 + plan.delay + plan.duration);
    near(flight.elapsed, pilotStart + coast + STEP + 5);
    assert.equal(flyTransfer(flight, space, STEP), homebound ? 'entry' : 'captured');
    if (homebound) assert.ok(inEntryCorridor(flight.entryBurn));
    assert.equal(flight.propellant, 6500 - plan.cost);
  });

  test(leg + ' timing guidance reaches a valid window for every node and energy', () => {
    let previous;
    for (let burnIndex = 0; burnIndex <= 6; burnIndex++) {
      let aligned;
      for (let nodeStep = 0; nodeStep <= (homebound ? 25 : 32); nodeStep++) {
        const flight = { ...start(homebound), burnIndex, nodeStep };
        const before = { ...flight };
        const { taps } = transferPlan(flight);
        assert.deepEqual(flight, before);
        for (let i = 0; i < Math.abs(taps); i++) flyTransfer(flight, { right: Math.sign(taps) }, STEP);
        const plan = transferPlan(flight);
        assert.ok(plan.ready, JSON.stringify({ burnIndex, nodeStep, taps }));
        aligned = plan;
        if (previous) {
          assert.ok(plan.duration < previous.duration);
          assert.ok(plan.cost > previous.cost);
        }
      }
      previous = aligned;
    }
  });

  test(leg + ' blocks overspending including arrival and the protected reserve', () => {
    const flight = { ...start(homebound), transferReserve: 223 };
    flight.propellant = 223 + (homebound ? MIN_INBOUND : MIN_OUTBOUND);
    for (const command of [later, later, space]) flyTransfer(flight, command, STEP);
    assert.ok(transferNode(flight));
    assert.match(transferInstruments(flight).message, /save fuel/);
    for (let i = 0; i < 3; i++) flyTransfer(flight, { up: -1 }, STEP);
    assert.equal(flight.burnIndex, 0);
    const { taps } = transferPlan(flight);
    for (let i = 0; i < Math.abs(taps); i++) flyTransfer(flight, { right: Math.sign(taps) }, STEP);
    assert.ok(transferPlan(flight).ready);
    flyTransfer(flight, space, STEP);
    flyTransfer(flight, {}, 30);
    flyTransfer(flight, space, STEP);
    assert.equal(flight.propellant, 223);
  });
}

test('equal coast intervals cover more distance near Earth, in both directions', () => {
  for (const homebound of [false, true]) {
    const { path, duration } = inject(start(homebound));
    const radius = time => Math.hypot(path(time).x, path(time).y);
    const fromEarth = t => radius(homebound ? duration - t : t);
    near(fromEarth(0), 6521);
    near(fromEarth(duration), 384400 - 1837);
    assert.ok(fromEarth(duration / 2) > 250000);
    const displacement = time => Math.hypot(path(time).x - path(time + 1).x, path(time).y - path(time + 1).y);
    near(Math.round(displacement(homebound ? duration - 1 : 0)), 11);
    assert.ok(displacement(homebound ? 0 : duration - 1) < 1);
  }
});

test('the chart registers both globes inside portrait and landscape flight views', t => {
  const original = globalThis.devicePixelRatio;
  t.after(() => {
    if (original === undefined) delete globalThis.devicePixelRatio;
    else globalThis.devicePixelRatio = original;
  });
  globalThis.devicePixelRatio = 2;
  for (const [width, height] of [[320, 340], [700, 125]]) {
    const ctx = {};
    for (const name of ['setTransform', 'clearRect', 'save', 'restore', 'beginPath', 'arc', 'setLineDash',
      'stroke', 'lineTo', 'fill', 'translate', 'rotate', 'scale', 'moveTo', 'closePath', 'strokeText',
      'fillText', 'fillRect', 'strokeRect']) ctx[name] = () => {};
    const canvas = { clientWidth: width, clientHeight: height + 200, getContext: () => ctx };
    const view = { left: width / 2, right: width / 2, up: 75, down: height - 75, centerY: 125 };
    for (const homebound of [false, true]) {
      const flight = start(homebound);
      for (const command of [null, later, later, space, space]) {
        if (command) flyTransfer(flight, command, command === space ? 8 : STEP);
        if (!transferMap(flight)) continue;
        const plot = drawTransferMap(canvas, flight, view, transferPlan(flight));
        assert.equal(plot.centerY, height / 2 + 50);
        for (const body of [plot.earth, plot.moon]) {
          assert.ok(Math.abs(body.x) + body.radius < width / 2);
          assert.ok(Math.abs(body.y) + body.radius < height / 2);
        }
      }
    }
    // At the center of the entry window the drawn path and approaching ship
    // should both meet the gold target outside the magnified Earth.
    const flight = { ...start(true), burnIndex: 0, nodeStep: 6 };
    flyTransfer(flight, space, STEP);
    const { duration, warp } = transferPlan(flight);
    flyTransfer(flight, space, (duration - 1e-6) / warp);
    let arc, target, end, ship;
    ctx.arc = (x, y) => { arc = { x, y }; };
    ctx.stroke = () => { if (ctx.strokeStyle === '#ffc66a') target = arc; };
    ctx.lineTo = (x, y) => { if (!ship) end = { x, y }; };
    ctx.translate = (x, y) => { ship ??= { x, y }; };
    const { earth } = drawTransferMap(canvas, flight, view, transferPlan(flight));
    assert.ok(Math.hypot(end.x - earth.x, end.y - earth.y) > earth.radius);
    near(target.x, end.x);
    near(target.y, end.y);
    near(ship.x, end.x);
    near(ship.y, end.y);
  }
});

test('warp, map and cap at arrival survive a shallow recorder rewind', () => {
  const flight = start(false);
  const plan = inject(flight);
  assert.equal(transferLabels(flight).Space, 'Map');
  for (let i = 0; i < 5; i++) flyTransfer(flight, { forward: -1 }, STEP);
  assert.equal(transferPlan(flight).warp, 1);
  const t = flight.missionTime;
  flyTransfer(flight, space, 2);
  assert.equal(flight.missionTime, t + 2);
  assert.ok(transferMap(flight));
  assert.equal(transferLabels(flight).Space, 'Ship');
  const replay = { ...flight };
  for (const state of [flight, replay]) {
    flyTransfer(state, space, STEP);
    assert.ok(!transferMap(state));
    for (let i = 0; i < 5; i++) flyTransfer(state, { forward: 1 }, STEP);
    assert.equal(transferPlan(state).warp, 16000);
    flyTransfer(state, {}, 20);
    assert.equal(state.transferTime, plan.duration);
    assert.equal(state.missionTime, 450 + plan.delay + plan.duration);
    assert.equal(transferLabels(state).Space, 'Capture');
  }
  assert.deepEqual(flight, replay);
});
