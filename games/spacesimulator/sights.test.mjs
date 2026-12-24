import assert from 'node:assert/strict';
import test from 'node:test';
import { chaseFrame, flightView, targetMarker } from './sights.mjs';

function compact(width) {
  return flightView(width, 360, { left: 12, right: width - 12, bottom: 52 },
    { top: 56, bottom: 94 }, { top: 203 }, { top: 254 });
}

test('the chase camera keeps a pitched or banked plane between the route and instruments', () => {
  const view = { up: 246, down: 141 };
  assert.deepEqual(chaseFrame(view, 100, 130), { zoom: 1, shift: 0 });
  assert.deepEqual(chaseFrame(view, 120, 230), { zoom: 1, shift: 89 });
  assert.deepEqual(chaseFrame(view, 260, 100), { zoom: 1, shift: -14 });

  const short = compact(320);
  const { zoom, shift } = chaseFrame(short, 75, 120);
  assert.ok(zoom < 1 && zoom > 0);
  assert.ok(short.centerY - shift - 75 * zoom >= 94 - 1e-8);
  assert.ok(short.centerY - shift + 120 * zoom <= 203 + 1e-8);
});

test('two-row controls leave room below the crosshair for both a diamond and a chevron', () => {
  for (const width of [320, 360]) {
    const view = compact(width);
    const diamond = targetMarker(view, -12, 30, 8);
    assert.deepEqual(diamond, { x: -12, y: 30, clipped: false, angle: 0, ring: 8 });
    const arrow = targetMarker(view, 0, 100, 8);
    assert.equal(arrow.clipped, true);
    assert.equal(arrow.angle, Math.PI / 2);
    assert.ok(arrow.y > 27 * view.scale);
    assert.ok(view.centerY + arrow.y + 17.5 * view.scale < 203);
    assert.equal(arrow.ring, 0);
  }
});

test('wrapped guidance and safe insets leave the crosshair and marker between HUD elements', () => {
  const view = flightView(320, 360, { left: 20, right: 300, bottom: 72 },
    { top: 76, bottom: 118 }, { top: 185 }, { top: 178 });
  for (const sign of [-1, 1]) {
    const marker = targetMarker(view, 0, sign * 300, 10);
    const y = view.centerY + marker.y;
    assert.ok(y - 17.5 * view.scale > 118 && y + 17.5 * view.scale < 178);
    assert.ok(sign * marker.y > 27 * view.scale);
  }
});

test('all four edges clip at the first intersection and keep the original bearing', () => {
  const view = compact(360);
  for (const [x, y] of [[-400, 50], [400, -50], [-180, -400], [180, 400]]) {
    const marker = targetMarker(view, x, y, 10);
    assert.equal(marker.clipped, true);
    assert.equal(marker.angle, Math.atan2(y, x));
    assert.ok(Math.abs(marker.x / x - marker.y / y) < 1e-12);
    const gap = Math.min(view.left + marker.x, view.right - marker.x, view.up + marker.y, view.down - marker.y);
    assert.ok(Math.abs(gap - 18 * view.scale) < 1e-12);
  }
});

test('resizing restores the centered sight, the projected diamond and a fitting ring', () => {
  const wide = flightView(1024, 768, { left: 32, right: 992, bottom: 66 },
    { top: 550, bottom: 584 }, { top: 550 }, { top: 634 });
  assert.equal(wide.centerY, 384);
  assert.equal(wide.scale, 1);
  assert.equal(targetMarker(compact(320), 30, 100, 20).clipped, true);
  assert.deepEqual(targetMarker(wide, 30, 100, 20), { x: 30, y: 100, clipped: false, angle: 0, ring: 20 });
  assert.equal(targetMarker(wide, 0, 0, 4).ring, 0);
  assert.equal(targetMarker(wide, 0, 0, 165).ring, 165);
  assert.equal(targetMarker(wide, 0, 0, 166).ring, 0);
});
