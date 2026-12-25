import test from 'node:test';
import assert from 'node:assert/strict';
import { createTitanAtlasView } from './titan-atlas-view.mjs';
import { titanExploration } from './titan.mjs';
import { TITAN_SITES } from './titan-world.mjs';
import { discoverTitan, titanCoverage, titanSiteCount } from './titan-survey.mjs';
import { profileStatus } from './odyssey-guidance.mjs';

function atlasPanel(t) {
  const elements = new Map();
  const context = {
    createImageData: (w, h) => ({ data: new Uint8ClampedArray(w * h * 4) }),
  };
  const ctx = new Proxy(context, {
    get: (obj, key) => obj[key] ?? ((...args) => {
      for (const arg of args) if (typeof arg === 'number') assert.ok(Number.isFinite(arg), key);
    }),
  });
  const createElement = () => ({
    width: 480, height: 480, children: [], dataset: {}, classList: { toggle() {} },
    getContext() { ctx.canvas = this; return ctx; },
    getBoundingClientRect: () => ({ width: 240, height: 240 }),
    scrollIntoView(options) { this.scroll = options.block; },
    setAttribute(name, value) { this[name] = String(value); },
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = items; },
  });
  function getElementById(id) {
    if (!elements.has(id)) elements.set(id, createElement());
    return elements.get(id);
  }
  const old = globalThis.document;
  globalThis.document = { createElement, getElementById };
  t.after(() => {
    if (old === undefined) delete globalThis.document;
    else globalThis.document = old;
  });
  return getElementById;
}

test('auto guidance shows the carrier instead of directing the returning pilot to Echo Rings', t => {
  const panel = atlasPanel(t);
  const trip = titanExploration(() => null);
  const show = createTitanAtlasView(trip.atlas, trip.target);
  const { flight } = trip.start();
  show({ ...flight, titanFree: false, titanEvidence: true, titanTime: 450 });
  assert.equal(panel('titanSiteName').textContent, 'Carrier');
  assert.match(panel('titanFinding').textContent, /1220 m.*500 m/);
  assert.ok(panel('titanWaypoint').disabled);
  panel('titanSites').children[0].onclick();
  assert.equal(panel('titanSiteName').textContent, 'Echo Rings');
  assert.ok(!panel('titanWaypoint').disabled);
});

test('the atlas previews sites, steers only the live survey and reveals science after discovery', t => {
  const panel = atlasPanel(t);
  const trip = titanExploration(() => null);
  const show = createTitanAtlasView(trip.atlas, trip.target);
  show(null);
  assert.ok(panel('titanTargets').hidden);
  assert.match(panel('titanProgress').textContent, /0\/10.*0%/);
  const { flight } = trip.start();
  show(flight);
  assert.ok(!panel('titanTargets').hidden && panel('titanAuto').disabled);
  assert.equal(panel('titanSiteName').textContent, 'Saturn Rise');
  assert.equal(panel('titanFieldNotes').scroll, undefined);
  const sites = panel('titanSites').children;
  assert.equal(sites.length, TITAN_SITES.length);
  TITAN_SITES.forEach((site, i) => {
    sites[i].onclick();
    assert.equal(panel('titanSiteName').textContent, site.name);
    assert.match(panel('titanCoordinates').textContent, /m [EW] · .*m [NS]/);
    assert.notEqual(panel('titanFinding').textContent, site.info);
    assert.equal(panel('titanFinding').textContent.includes('undefined'), false);
  });
  panel('titanChart').onclick({ offsetX: 120, offsetY: 120 });
  assert.equal(panel('titanFieldNotes').scroll, 'nearest');
  assert.equal(panel('titanTargets').scroll, 'nearest');
  panel('titanWaypoint').onclick();
  assert.equal(trip.checkpoint.titanTarget, 'rings');
  show(flight);
  assert.equal(sites[0].dataset.site, 'rings');
  assert.ok(!panel('titanAuto').disabled && panel('titanWaypoint').disabled);
  panel('titanAuto').onclick();
  assert.equal(trip.checkpoint.titanTarget, '');
  discoverTitan(flight, 'sky');
  show(flight, true);
  assert.match(panel('titanAtlasNote').textContent, /Practice/);
  assert.match(profileStatus(flight), /1\/10/);
  assert.equal(titanSiteCount(trip.atlas.survey), '0/10');
  trip.atlas.sync(flight);
  show(null);
  panel('titanSites').children.at(-1).onclick();
  assert.equal(panel('titanFinding').textContent, TITAN_SITES.at(-1).info);
  assert.match(panel('titanProgress').textContent, /1\/10 sites · 2%/);
  assert.equal(titanCoverage({ titanRadar: 'f'.repeat(flight.titanRadar.length) }), '100%');
});
