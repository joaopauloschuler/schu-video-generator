import test from 'node:test';
import assert from 'node:assert/strict';
import { debrief, rewindCue } from './guidance.mjs';
import { flightInput } from './input.mjs';
import { odysseyDetail, odysseyInstruments } from './odyssey-guidance.mjs';
import { journeyDeck, showOdysseyLeg, updateOdysseyHud } from './odyssey-view.mjs';
import { proximaTransferFields, PROXIMA_TRANSFER_STAGES } from './proxima-transfer.mjs';
import { proximaSurfaceFields, PROXIMA_SURFACE_STAGES } from './proxima-surface.mjs';
import { PROXIMA_PAD } from './proxima-world.mjs';

const crossing = { destination: 'proxima', odyssey: true, ...proximaTransferFields() };
const dusk = { ...crossing, ...proximaSurfaceFields(), crossingEpoch: 900, earthYears: 6.5, shipYears: 4.8 };

test('Kestrel and every Proxima stage route to the correct help and instruments', () => {
  const service = { destination: 'proxima', stage: 'service', propellant: 1200 };
  assert.match(odysseyDetail(service), /assemble|assembling/);
  assert.match(odysseyInstruments(service).message, /outpost/);
  for (const stage of [...PROXIMA_TRANSFER_STAGES, ...PROXIMA_SURFACE_STAGES]) {
    const f = { ...(PROXIMA_TRANSFER_STAGES.includes(stage) ? crossing : dusk), stage };
    const cue = odysseyInstruments(f);
    assert.ok(cue.message && odysseyDetail(f), stage);
    assert.equal(cue.metrics.length, 4);
    assert.doesNotMatch(JSON.stringify(cue), /NaN|undefined/);
  }
  const burn = { ...crossing, stage: 'proximaBrake', brakeRange: 0.8 };
  assert.match(rewindCue(burn, {}).message, /Space to resume/);
  assert.match(odysseyDetail(burn), /automatically/);
});

test('Q restarts a restored survey clock without changing course or opening shutters', () => {
  const plane = { ...dusk, stage: 'proximaFlight', base: 5, altitude: 90, heading: 180, speed: 42, climb: 0 };
  const rover = { ...dusk, stage: 'proximaRover', base: 4, shutters: true, flareTime: 20 };
  for (const f of [plane, rover]) {
    Object.assign(f, { surfaceTime: 120, propellant: 8600, condition: 100 });
    const input = flightInput(f);
    assert.ok(!input.advance(100));
    assert.ok(input.press('KeyQ', 'KeyQ', 100));
    input.release('KeyQ', 100);
    assert.ok(input.advance(300) && f.surfaceTime > 120);
  }
  assert.equal(plane.heading, 180);
  assert.equal(plane.altitude, 90);
  assert.ok(rover.shutters && rover.flareTime > 20 && !rover.exposure);
});

test('failure reports distinguish the two runways and the Dusk descent limits', () => {
  const result = 'Runway overrun';
  assert.equal(odysseyDetail({ ...crossing, stage: 'runway', result }), null);
  assert.match(odysseyDetail({ ...dusk, stage: 'proximaStrip', result }), /27 m\/s/);
  assert.match(odysseyDetail({ ...crossing, result: 'Module collision' }), /roll to 0/);
  assert.match(odysseyDetail({ ...dusk, stage: 'proximaFlight', result: 'Hard landing' }), /Hold E/);
  const flare = { ...dusk, stage: 'proximaRover', base: 4, flareTime: 22, exposure: 5.003, result: 'Stellar flare' };
  assert.match(odysseyInstruments(flare).message, /· 0\.0 s left/);
  const { checks } = debrief({ ...dusk, result: 'Hard landing', x: PROXIMA_PAD.x, y: PROXIMA_PAD.y });
  assert.ok(checks.sink.exceeded && !checks.drift.exceeded && !checks.offset.exceeded);
});

function board(t) {
  const elements = new Map();
  const make = () => ({
    classList: { toggle() {} }, children: [], setAttribute() {}, after() {},
    focus() {}, scrollIntoView() {},
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = items; },
  });
  function get(id) {
    if (!elements.has(id)) elements.set(id, make());
    return elements.get(id);
  }
  const original = globalThis.document;
  globalThis.document = { getElementById: get, createElement: make };
  t.after(() => { if (original) globalThis.document = original; else delete globalThis.document; });
  get('journeyActions').content = { cloneNode: () => ({ querySelector: get, querySelectorAll: () => [] }) };
  return get;
}

test('the saved airfield opens for exploration and only an explicit replacement restarts the trip', t => {
  const get = board(t);
  const checkpoint = { ...dusk, stage: 'proximaRover', base: 5, reports: 1, landings: 1, samples: 4 };
  const trip = { status: 'active', checkpoint, saved: true, resume: () => checkpoint, start: () => 'new' };
  let selection;
  const deck = journeyDeck('proxima', trip, session => { selection = session; });
  deck.showBoard(null);
  assert.match(get('proximaStatus').textContent, /^Explore/);
  assert.match(get('proximaPlan').textContent, /8 legs complete/);
  assert.match(get('proximaBrief').textContent, /Airfield open.*1 field report/);
  assert.match(get('proximaBrief').textContent, /Earth 6.50 yr.*Ship 4.80 yr/);
  assert.ok(get('proximaTrack').children.every(row => row.className === 'done'));
  assert.match(get('proximaLog').children[1].textContent, /seeds/);
  assert.ok(get('launchProxima').hidden && !get('resumeProxima').hidden);
  get('resumeProxima').onclick();
  assert.equal(selection, checkpoint);
  showOdysseyLeg(deck, checkpoint.stage, checkpoint);
  updateOdysseyHud(checkpoint, deck, false, false);
  assert.equal(get('odysseyFuel').textContent, '1/3');
  assert.equal(get('odysseyKit').textContent, 'Airfield open');
  const earlier = { ...checkpoint, base: 3, samples: 0, reports: 0, landings: 0 };
  showOdysseyLeg(deck, earlier.stage, earlier);
  updateOdysseyHud(earlier, deck, true, false);
  assert.equal(get('odysseyFuel').textContent, '3/5');
  assert.equal(get('odysseyCondition').textContent, 'South end');
  assert.equal(get('odysseySave').textContent, 'Replay');
  assert.equal(get('odysseyProgress').children.at(-1).className, 'current');
  get('restartProxima').onclick();
  get('keepProxima').onclick();
  assert.ok(get('confirmProxima').hidden);
  assert.equal(selection, checkpoint);
  get('restartProxima').onclick();
  get('replaceProxima').onclick();
  assert.equal(selection, 'new');
});
