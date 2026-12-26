import test from 'node:test';
import assert from 'node:assert/strict';
import { crossingFrame, modulePose, shiftSky } from './proxima-framing.mjs';
import { crossingMap, departureFrame } from './proxima-transfer-map.mjs';
import { PROXIMA_TRANSFER_STAGES, proximaTransferFields, proximaTransferPlan } from './proxima-transfer.mjs';

const start = proximaTransferFields();
const views = [[1180, 720, 384], [390, 844, 330], [740, 330, 105]].map(([width, height, room]) => ({
  width, height, left: width / 2 - 24, right: width / 2 - 18, centerY: height / 2, up: room * .6, down: room * .4,
}));

test('the forward sky compresses and blueshifts while aft stars redden, including after a seek', () => {
  const rest = [0,0,-1, .6,.8,0, 0,0,1], colors = Array(12).fill(1);
  const dirs = [], tint = [];
  shiftSky(.8, rest, dirs, colors, tint);
  assert.ok(Math.abs(dirs[5] + .8) < 1e-9);
  for (let i = 0; i < 9; i += 3) assert.ok(Math.abs(Math.hypot(...dirs.slice(i, i + 3)) - 1) < 1e-9);
  assert.ok(tint[2] > tint[0] && tint[10] < tint[8]);
  shiftSky(0, rest, dirs, colors, tint);
  assert.ok(dirs.every((value, i) => value === rest[i]));
  assert.deepEqual(tint, colors);
});

test('Saturn and Neptune pass on opposite sides as the Sun shrinks into the star field', () => {
  for (const view of views) {
    const frame = crossingFrame(view, { stage: 'proximaBeam' }, {});
    const plot = sunAU => departureFrame({ sunAU }, frame);
    const first = plot(9.6), last = plot(30.1);
    assert.ok(first.saturn.x < 0 && last.neptune.x > 0);
    assert.ok(first.saturn.radius > .12 * frame.size && last.neptune.radius > .15 * frame.size);
    assert.ok(first.saturn.radius > last.saturn.radius && first.neptune.radius < last.neptune.radius);
    assert.ok(first.pan >= 0 && last.pan <= 0);
    for (const body of [first.saturn, last.neptune]) {
      assert.ok(Math.abs(body.x) < frame.width / 2);
      assert.ok(body.y + body.radius < frame.height / 2 - frame.font * 1.38);
    }
    assert.ok(plot(1).sun.radius > first.sun.radius && first.sun.radius > last.sun.radius);
    assert.ok(plot(50000).sun.radius < 1);
  }
});

test('only the incoming module follows the live trim, gap and roll', () => {
  for (let i = 0; i < 3; i++) {
    const f = { ...start, stage: PROXIMA_TRANSFER_STAGES[i], collarRoll: 2, collarGap: .6 };
    for (let j = 0; j < 3; j++) {
      const pose = modulePose(f, j);
      assert.equal(pose.visible, j <= i);
      if (j === i) {
        assert.equal(pose.x, f.trimX);
        assert.equal(pose.z, -f.trimY);
        assert.equal(pose.y, i ? .6 : -.6);
        assert.equal(pose.roll, Math.PI / 6);
      } else assert.equal(Math.hypot(pose.x, pose.y, pose.z, pose.roll), 0);
    }
  }
  assert.ok([0, 1, 2].every(i => modulePose({ stage: 'proximaSail' }, i).visible));
});

test('the EVA target, tether extremes and all 15 shield sectors clear the instruments', () => {
  for (const view of views) {
    const check = f => {
      const p = proximaTransferPlan(f);
      const { walk, grid, width, height } = crossingFrame(view, f, p);
      if (grid) {
        for (const cell of [grid.shield, grid.dust]) {
          assert.ok(Math.abs(cell.x) + grid.step / 2 < width / 2);
          assert.ok(Math.abs(cell.y) + grid.step / 2 < height / 2);
        }
        assert.equal(grid.shield.x === grid.dust.x && grid.shield.y === grid.dust.y, p.ready);
      } else {
        assert.ok(Math.abs(walk.x) + walk.ppm < width / 2);
        assert.ok(Math.abs(walk.y) + walk.ppm < height / 2);
        assert.ok(Math.abs(walk.originX + f.trimX * walk.ppm + walk.x) < 1e-8);
        assert.ok(Math.abs(walk.originY - f.trimY * walk.ppm + walk.y) < 1e-8);
      }
    };
    for (const stage of ['proximaEva', 'proximaReturn']) for (let i = 0; i < 24; i++) {
      check({ ...start, stage, trimX: 6 * Math.cos(i), trimY: 6 * Math.sin(i) });
    }
    for (const stage of ['proximaCruise', 'proximaCoast']) for (const crossingTime of [0, 5]) {
      for (let trimX = -2; trimX <= 2; trimX++) for (let trimY = -1; trimY <= 1; trimY++) {
        check({ ...start, stage, trimX, trimY, crossingTime });
      }
    }
  }
});

test('all ten overlays repaint from a flight snapshot and agree after a backwards seek', t => {
  const pixel = globalThis.devicePixelRatio;
  globalThis.devicePixelRatio = 1.5;
  t.after(() => {
    if (pixel === undefined) delete globalThis.devicePixelRatio;
    else globalThis.devicePixelRatio = pixel;
  });
  for (const view of views) {
    const paint = stage => {
      const f = Object.freeze({ ...start, stage, crossingTime: 1 });
      const p = proximaTransferPlan(f), commands = [];
      const ctx = new Proxy({}, { get: (_, key) => (...args) => {
        assert.ok(args.every(arg => typeof arg !== 'number' || Number.isFinite(arg)), stage + ' ' + key);
        commands.push([key, ...args]);
      } });
      const canvas = { clientWidth: view.width, clientHeight: view.height, getContext: () => ctx };
      crossingMap(canvas, view, f, p, crossingFrame(view, f, p));
      assert.equal(commands[1][0], 'clearRect');
      return commands;
    };
    const first = PROXIMA_TRANSFER_STAGES.map(paint);
    assert.deepEqual([...PROXIMA_TRANSFER_STAGES].reverse().map(paint), first.reverse());
  }
});
