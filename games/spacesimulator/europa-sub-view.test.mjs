import test from 'node:test';
import assert from 'node:assert/strict';
import { bathymetry, caveRing } from './europa-bathymetry.mjs';
import {
  BERTH, CAVE_END, CAVE_LANES, CAVE_START, VENT, caveSection, oceanContact, oceanSeed, separation,
} from './europa-ocean.mjs';
import { armTarget, europaSubFields } from './europa-sub.mjs';
import { subCamera } from './europa-sub-camera.mjs';

const screens = [[1280, 800, 570, 510], [390, 844, 176, 340], [740, 330, 330, 105]];

function pose(f, [width, height, margin, room]) {
  const view = { left: margin, right: margin, centerY: height / 2, up: room * 0.6, down: room * 0.4 };
  return subCamera(f, view, width, height);
}

test('the cave mouths share the exact collision ellipses across bore seeds', () => {
  for (const seed of [oceanSeed('D'), oceanSeed('LRRL')]) {
    for (const lane of CAVE_LANES) for (const y of [CAVE_START, CAVE_END]) {
      const wall = caveSection(seed, lane, y);
      for (let i = 0; i < 64; i++) {
        const rim = caveRing(seed, lane, y, i * Math.PI / 32);
        const ratio = Math.hypot((rim.x - wall.x) / wall.rx, (rim.depth - wall.depth) / wall.rd);
        assert.ok(Math.abs(ratio - 1) < 1e-8);
      }
    }
  }
});

test('the floor, ice, cliff, horizon and chimney surfaces form a finite indexed mesh', () => {
  const { positions, indices, surface } = bathymetry(oceanSeed('RRRDDD'));
  assert.ok(positions.every(Number.isFinite));
  assert.equal(positions.length * 2, surface.length * 3);
  assert.equal(indices.length % 3, 0);
  assert.ok(indices.every(i => i >= 0 && i < positions.length / 3));
  for (const face of [0, 2]) for (const side of [-1, 1]) {
    const boundary = positions.filter((_, i) => i % 3 === face);
    const edge = boundary.reduce((extreme, n) => Math.max(extreme, side * n), 0);
    const heights = boundary.flatMap((n, i) => n * side === edge ? [positions[i * 3 + 1]] : []);
    assert.ok(heights.some(y => y >= 1) && heights.some(y => y <= -100));
  }
});

test('the chase boom clears ice, walls and chimneys while facing the way home', () => {
  const start = europaSubFields({ icePath: 'DDLLR' });
  for (const screen of screens) for (const stage of ['subDive', 'subBack']) {
    const spots = [[0, 0, 1.21], [0, 0, 49], [24, 98, 60], [26, 98.6, 65], [0, 28.7, 18]];
    for (const lane of CAVE_LANES) {
      for (const y of [30, 45, 70]) {
        const wall = caveSection(start.subSeed, lane, y);
        spots.push([wall.x, y, wall.depth], [wall.x - wall.rx + 1.3, y, wall.depth]);
      }
    }
    for (const [subX, subY, subDepth] of spots) {
      const f = { ...start, stage, subX, subY, subDepth };
      const { eye, focus } = pose(f, screen);
      assert.equal(oceanContact(f.subSeed, subX, subY, subDepth), '');
      assert.ok(separation(focus, eye) > 2.5);
      if (subX === 0 && subY === 0) assert.equal(eye.y < focus.y, stage === 'subDive');
      for (let i = 1; i <= 30; i++) {
        const at = key => focus[key] + (eye[key] - focus[key]) * i / 30;
        assert.equal(oceanContact(f.subSeed, at('x'), at('y'), at('depth'), 0.25), '');
      }
    }
  }
});

test('the arm camera shifts from both endpoints to the filling vial, including on replay', () => {
  const f = { ...europaSubFields({}), subX: BERTH.x, subY: BERTH.y, subDepth: BERTH.depth, stage: 'subArm' };
  const full = { ...f, subArmX: 2, subArmY: 4, subArmDepth: 2 };
  for (const screen of screens) {
    const wide = pose(f, screen), close = pose(full, screen);
    assert.ok(separation(wide.eye, wide.focus) > separation(close.eye, close.focus) * 2);
    assert.deepEqual(close.focus, { x: VENT.x, y: VENT.y, depth: VENT.depth - 0.5 });
    assert.ok(separation(wide.focus, armTarget(f)) < 3);
    assert.deepEqual(pose(JSON.parse(JSON.stringify(f)), screen), wide);
  }
});
