import test from 'node:test';
import assert from 'node:assert/strict';
import {
  TITAN_SEED, TITAN_SITES, carrierAt, titanDepth, titanHeight, titanRiverY, titanSite, titanWeather,
} from './titan-world.mjs';
import {
  TITAN_GRID, discoverTitan, mapTitan, titanDiscovered, titanMapped, titanSurveyFields, validTitanSurvey,
} from './titan-survey.mjs';

test('one continuous seeded chart joins the mare, islands, river, mountains and submarine relief', () => {
  const height = id => {
    const { x, y } = titanSite(id);
    return titanHeight(x, y);
  };
  assert.ok(height('rings') < -90 && height('spires') < -90 && height('island') > 200);
  assert.ok(height('range') > height('dunes') + 700);
  assert.ok(height('river') < 0 && height('inlet') < 0 && height('valley') < 0);
  assert.ok(titanHeight(22, 0) < height('rings') - 20);
  assert.ok(titanHeight(-2450 + 80, 3600) > height('spires') + 25);
  const cone = titanSite('caldera');
  assert.ok(titanHeight(cone.x + 390, cone.y) > height('caldera') + 700);
  for (let x = 3400; x < 11100; x += 50) assert.ok(titanDepth(x, titanRiverY(x)) > 1, x);
  assert.ok(titanHeight(8400, titanRiverY(8400) + 620) > 500);
  for (const { x, y } of TITAN_SITES) {
    const h = titanHeight(x, y);
    assert.equal(h, titanHeight(x, y, TITAN_SEED));
    assert.notEqual(h, titanHeight(x, y, TITAN_SEED + 1));
    assert.equal(titanDepth(x, y), Math.max(0, -h));
    assert.ok(Math.abs(h - titanHeight(x + 0.001, y)) < 0.1);
  }
});

test('scans cover wider swaths at altitude, preserve replay and stay bounded outside the chart', () => {
  const f = { ...titanSurveyFields(), x: 0, y: 0, altitude: 0 };
  const blank = { ...f };
  mapTitan(f);
  assert.ok(titanMapped(f, 0, 0));
  assert.ok(!titanMapped(f, 0, 1800) && !titanMapped(blank, 0, 0));
  f.altitude = 4000;
  mapTitan(f);
  assert.ok(titanMapped(f, 0, 1800));
  const { size, step } = TITAN_GRID;
  for (let y = -size; y <= size; y += 2) {
    for (let x = -size; x <= size; x += 2) {
      f.x = x * step;
      f.y = y * step;
      mapTitan(f);
    }
  }
  assert.equal(f.titanRadar, 'f'.repeat(blank.titanRadar.length));
  assert.ok(!titanMapped(f, size * step, 0));
  for (const { id } of TITAN_SITES) {
    assert.ok(discoverTitan(f, id));
    assert.ok(!discoverTitan(f, id) && titanDiscovered(f, id) && !titanDiscovered(blank, id));
  }
  assert.ok(validTitanSurvey(f));
  for (const patch of [{ titanTarget: 'missing' }, { titanFinds: -1 }, { titanFinds: f.titanFinds + 1 },
    { titanRadar: 'bad' }, { titanRadar: 'x'.repeat(f.titanRadar.length) }]) {
    assert.ok(!validTitanSurvey({ ...f, ...patch }));
  }
});

test('weather drifts, rains below the deck, clears aloft and darkens on the same clock as the ship', () => {
  const sky = (titanTime, altitude = 100) => titanWeather({ x: 0, y: 0, titanTime, altitude });
  assert.equal(sky(0).daylight, 1);
  assert.equal(sky(1800).daylight, 0);
  assert.equal(sky(0).rain, 0);
  assert.equal(sky(720).rain, 1);
  assert.equal(sky(720, 3000).cloud, 1);
  assert.equal(sky(720, 6000).cloud, 0);
  assert.equal(sky(720, 6000).rain, 0);
  assert.notEqual(sky(720).top, sky(0).top);
  assert.notEqual(sky(720).vertical, sky(0).vertical);
  assert.notDeepEqual(carrierAt(0), carrierAt(720));
});
