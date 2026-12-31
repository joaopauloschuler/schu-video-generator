import { promptedCommand } from './journey-controls.test-helper.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  PROXIMA_SURFACE_STAGES, flyProximaSurface, proximaMilestone, proximaSurfaceFields, proximaSurfaceTap, safeProximaSurface,
} from './proxima-surface.mjs';
import { PROXIMA_SITES, proximaHeight, proximaLight, proximaFlare } from './proxima-world.mjs';
import { proximaSurfaceHelp, proximaSurfaceInstruments, proximaSurfaceLabels } from './proxima-surface-guidance.mjs';
import { analyseProxima, buildProxima, landProxima, surveyProxima } from './proxima-surface.test-helper.mjs';
import { crossToProxima } from './proxima-transfer.test-helper.mjs';
import { flyProximaTransfer, proximaTransferFields, proximaTransferTap, safeProximaTransfer } from './proxima-transfer.mjs';

const start = () => ({ ...proximaSurfaceFields(), result: null });
const run = (f, dt, controls = {}) => flyProximaSurface(f, controls, dt);
const copy = f => JSON.parse(JSON.stringify(f));
const code = k => k === ' ' ? 'Space' : 'Key' + k;
const controls = k => ({ right: (k === 'D') - (k === 'A'), up: (k === 'W') - (k === 'S'),
  forward: (k === 'E') - (k === 'Q'), brake: k === ' ' });

let trip;
function visit() {
  if (trip) return structuredClone(trip);
  const f = { ...proximaTransferFields(), result: null, elapsed: 117, missionTime: 1990 };
  const stages = new Set(), events = [], saves = [];
  crossToProxima((ms, key = '') => {
    const dt = proximaTransferTap(f, code(key)) ? 0 : ms / 1000;
    if (flyProximaTransfer(f, controls(key), dt) === 'arrival') Object.assign(f, proximaSurfaceFields(f));
  });
  function check() {
    stages.add(f.stage);
    assert.ok(safeProximaTransfer(f));
    assert.ok(proximaSurfaceHelp(f));
    const hud = proximaSurfaceInstruments(f);
    assert.equal(hud.metrics.length, 4);
    assert.doesNotMatch(JSON.stringify(hud), /NaN|undefined|Infinity/);
  }
  check();
  saves.push(copy(f));
  function hold(ms, key = '') {
    if (key) assert.ok(Object.hasOwn(proximaSurfaceLabels(f), code(key)), code(key) + ' at ' + f.stage);
    const stage = f.stage;
    const tap = key && proximaSurfaceTap(f, code(key));
    const step = dt => {
      const before = proximaMilestone(f), old = f.stage;
      const event = run(f, dt, stage === f.stage && (!tap || !dt) ? controls(key) : {});
      if (event) events.push(event);
      assert.equal(f.result, null, JSON.stringify([key, f.stage, f.x, f.y, f.altitude, f.flareTime, f.result]));
      if (proximaMilestone(f) !== before || f.stage !== old) {
        if (safeProximaSurface(f)) saves.push(copy(f));
        check();
      }
    };
    if (tap) step(0);
    for (let left = ms / 1000; left > 1e-9; left -= 1 / 120) step(Math.min(left, 1 / 120));
    check();
  }
  landProxima(hold);
  buildProxima(hold);
  assert.equal(f.base, 5);
  surveyProxima(hold);
  assert.equal(f.landings, 1, JSON.stringify(f));
  assert.equal(f.samples, 3);
  analyseProxima(hold);
  assert.equal(f.reports, 1, JSON.stringify(f));
  trip = { f, stages, events, saves };
  return structuredClone(trip);
}

test('the same physical controls take the crossing to a working strip, two flybys, landing and lab comparison', () => {
  const { f, stages, events, saves } = visit();
  assert.deepEqual([...stages], PROXIMA_SURFACE_STAGES);
  assert.deepEqual(events, ['settled', 'built', 'built', 'built', 'built', 'airfield', 'sample', 'sample', 'landed', 'sample', 'report']);
  assert.deepEqual([...new Set(saves.map(s => s.base))], [0, 1, 2, 3, 4, 5]);
  assert.ok(saves.some(s => s.samples === 3 && s.stage === 'proximaFlight'));
  for (const s of saves) {
    assert.ok(safeProximaSurface(s));
    assert.ok(safeProximaTransfer(s));
    assert.ok(!safeProximaSurface({ ...s, missionTime: s.missionTime + 1 }));
  }
  assert.equal(f.result, null);
  assert.equal(f.samples, 0);
  assert.match(proximaSurfaceInstruments(f).message, /Possible signs of life/);
  assert.ok(safeProximaSurface(f));
});

test('descent waits for control, requires landing thrust and checks actual pad contact', () => {
  const f = start();
  run(f, 180);
  assert.ok(safeProximaSurface(f));
  run(f, 3, { right: -1 });
  assert.ok(!safeProximaSurface(f));
  run(f, 2, { up: 1 });
  run(f, 10);
  assert.equal(f.result, 'Hard landing');
  const miss = start();
  run(miss, 42, { forward: 1 });
  assert.equal(miss.result, 'Missed Dusk pad');
});

test('tidally locked sites keep distinct illumination and the shelf is flat', () => {
  const lights = PROXIMA_SITES.map(p => proximaLight(p.x, p.y));
  assert.deepEqual(lights.map(l => l.zone), ['Night', 'Day', 'Twilight']);
  assert.ok(lights[0].ice === 1 && lights[0].daylight < lights[2].daylight && lights[2].daylight < lights[1].daylight);
  for (const y of [-120, 0, 120]) assert.equal(proximaHeight(0, y), 0);
});

test('survey coverage, station range and task order protect the construction checkpoints', () => {
  const { saves } = visit();
  const stake = saves.find(s => s.base === 4);
  run(stake, 3, { brake: true });
  assert.equal(stake.base, 4);
  run(stake, 2, { right: 1 });
  run(stake, 0, { forward: -1 });
  run(stake, 20, { up: 1 });
  assert.ok(stake.surveyY < 0);
  assert.ok(!safeProximaSurface({ ...saves.find(s => s.base === 5), surveyY: 22 }));
  assert.ok(!safeProximaSurface({ ...saves.find(s => s.base === 3), samples: 2 }));
  const rover = saves.find(s => s.samples === 7);
  assert.ok(!safeProximaSurface({ ...rover, landings: 0 }));
  assert.ok(!safeProximaSurface({ ...rover, reports: rover.landings }));
  assert.ok(!safeProximaSurface({ ...rover, flareTime: 0 }));
  run(rover, 2, { brake: true });
  assert.equal(rover.reports, 0);
});

test('the habitat, deep night and closed shutters protect against recurring flares', () => {
  const { saves } = visit();
  const outside = saves.find(s => s.base === 4);
  const habitat = saves.find(s => s.stage === 'proximaRadio');
  assert.match(proximaSurfaceInstruments(habitat).message, /Earth/);
  run(habitat, 0, { brake: true });
  run(habitat, 26);
  assert.equal(habitat.result, null);
  assert.ok(proximaFlare(outside).warning);
  const protectedRover = copy(outside);
  run(protectedRover, 0, { forward: -1 });
  assert.ok(protectedRover.shutters);
  run(protectedRover, 16);
  assert.ok(!protectedRover.shutters);
  assert.equal(protectedRover.result, null);
  run(protectedRover, 80);
  assert.equal(protectedRover.result, 'Stellar flare');
  run(outside, 16);
  assert.equal(outside.result, 'Stellar flare');
  const ice = saves.find(s => s.samples === 1);
  assert.ok(proximaFlare(ice).sheltered);
});

test('the plane can fly again, while unsafe takeoffs, impacts and low saves are rejected', () => {
  const { saves } = visit();
  const plane = saves.find(s => s.stage === 'proximaStrip' && s.landings === 1);
  assert.ok(!safeProximaSurface({ ...plane, y: -119 }));
  run(plane, 1.1, { up: 1 });
  assert.equal(plane.stage, 'proximaFlight');
  assert.ok(!safeProximaSurface(plane));
  run(plane, 2, { up: -1 });
  assert.equal(plane.result, 'Hard landing');
  const approach = { ...saves.find(s => s.stage === 'proximaFlight'), final: true, x: 0, heading: 0 };
  const before = copy(approach);
  run(approach, 0, { forward: 1, brake: true });
  assert.deepEqual(approach, before);
  assert.ok(!safeProximaSurface(approach));
});

test('a pilot following the turn and approach cues reaches both sites and lands', () => {
  const { saves } = visit();
  const plane = saves.find(s => s.stage === 'proximaStrip');
  run(plane, 1.1, { up: 1 });
  for (let i = 0; i < 320 && !plane.result && plane.stage === 'proximaFlight'; i++) {
    const { message } = proximaSurfaceInstruments(plane);
    const key = message.match(/(?:Hold|Turn) ([ADWEQSR+])/)?.[1];
    if (message.includes('Tap Space')) run(plane, 0, { brake: true });
    if (message.includes('Tap Q')) run(plane, 0, { forward: -1 });
    run(plane, 0.25, controls(promptedCommand(plane, key)));
  }
  assert.equal(plane.result, null);
  assert.equal(plane.landings, 1, JSON.stringify(plane));
  assert.equal(plane.samples, 3);
});

test('both directions permit a flare and touchdown across the runway midpoint', () => {
  const { saves } = visit();
  const aircraft = saves.find(s => s.stage === 'proximaFlight');
  for (const direction of [-1, 1]) {
    const approach = { ...aircraft, x: 0, y: 920 * direction, heading: direction > 0 ? 180 : 0 };
    run(approach, 16, { forward: 1 });
    assert.equal(approach.result, null);
    assert.equal(approach.stage, 'proximaStrip');
    assert.equal(approach.landings, 1);
    assert.ok(safeProximaSurface(approach));
  }
});

test('the assisted landing works at the boundaries of the approach cone', () => {
  const { saves } = visit();
  const plane = saves.find(s => s.stage === 'proximaFlight');
  for (const heading of [138, 180, 222]) for (const altitude of [48, 117]) for (const climb of [-14, 0, 14]) {
    const f = { ...plane, x: 260, y: 650, heading, altitude, climb, flareTime: 26 };
    run(f, 24, { forward: 1 });
    assert.equal(f.stage, 'proximaStrip', JSON.stringify([heading, altitude, climb, f]));
  }
});

test('a flare on short final prompts the pilot to keep holding E while shielding', () => {
  const { saves } = visit();
  const f = saves.find(s => s.stage === 'proximaFlight');
  Object.assign(f, { x: 0, y: 800, heading: 180, flareTime: 3 });
  run(f, 3, { forward: 1 });
  assert.match(proximaSurfaceInstruments(f).message, /Hold E.*Tap Q/);
  run(f, 0, { fireQ: true, fireE: true });
  run(f, 15, { forward: 1 });
  assert.equal(f.landings, 1);
});

test('following the landing and construction cues in short holds reaches the aircraft', () => {
  const f = start();
  for (let i = 0; i < 360 && !f.result && f.base < 5; i++) {
    const { message } = proximaSurfaceInstruments(f);
    const key = message.match(/Hold (Space|[ADWEQSR+])/)?.[1];
    if (f.stage === 'proximaRadio') run(f, 0, { brake: true });
    else if (message.includes('Tap Q')) run(f, 0, { forward: -1 });
    else run(f, 0.25, controls(promptedCommand(f, key)));
  }
  assert.equal(f.result, null);
  assert.equal(f.base, 5, JSON.stringify(f));
  assert.ok(safeProximaSurface(f));
});

test('rover and flight cues lead to the lab on successive surveys', () => {
  const { saves } = visit();
  const f = saves.find(s => s.stage === 'proximaStrip' && s.landings === 1);
  for (let i = 0; i < 1000 && !f.result && f.reports < 2; i++) {
    const { message } = proximaSurfaceInstruments(f);
    const key = message.match(/(?:Hold|Turn) (Space|[ADWEQSR+])/)?.[1];
    if (message.includes('Tap Q')) run(f, 0, { forward: -1 });
    else if (message.includes('Tap Space')) run(f, 0, { brake: true });
    else if (message.includes('Tap E')) run(f, 0, { forward: 1 });
    else run(f, 0.25, controls(promptedCommand(f, key)));
  }
  assert.equal(f.reports, 2, proximaSurfaceInstruments(f).message);
  assert.ok(safeProximaSurface(f));
});
