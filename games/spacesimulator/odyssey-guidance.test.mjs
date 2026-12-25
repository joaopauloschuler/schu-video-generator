import test from 'node:test';
import assert from 'node:assert/strict';
import { rewindCue } from './guidance.mjs';
import { flightInput } from './input.mjs';
import { lunarFlight } from './lunar.mjs';
import { CAPACITY } from './odyssey.mjs';
import { LUNAR_STAGES, lunarOrbitFields } from './odyssey-lunar.mjs';
import { TRANSFER_STAGES, transferFields, transferMap } from './odyssey-transfer.mjs';
import { kitStatus, missionClock, odysseyDetail, odysseyInstruments, odysseyLabels, odysseyLeg } from './odyssey-guidance.mjs';

test('mission time spans several days and the kit changes hands at Kestrel and the survey', () => {
  assert.equal(missionClock(59.99), '00:00:59');
  assert.equal(missionClock(6 * 86400 + 3661), '6d 01:01:01');
  const service = { stage: 'service', propellant: CAPACITY / 2, kit: false };
  assert.equal(kitStatus(service), 'No kit');
  assert.match(odysseyInstruments(service).message, /Hold E/);
  assert.equal(odysseyInstruments(service).metrics[1][1], 50);
  service.propellant = CAPACITY;
  service.kit = true;
  assert.equal(kitStatus(service), 'Kit aboard');
  assert.match(odysseyInstruments(service).message, /Space/);
  assert.equal(kitStatus({ stationInstalled: true, kit: false }), 'Kit installed');
});

test('each transfer and lunar handoff names the active leg, pilot controls and help', () => {
  for (const stage of ['service', ...TRANSFER_STAGES, ...LUNAR_STAGES, 'entry', 'glide', 'rollout']) {
    const flight = { ...lunarOrbitFields(), stage, odyssey: true, elapsed: 0 };
    assert.match(odysseyLeg(stage).title, /^[1-8]\/8 · [A-Z]/);
    assert.ok(odysseyDetail(flight), stage);
    const labels = odysseyLabels(flight);
    if (!labels) continue;
    const input = flightInput(flight);
    for (const code of ['KeyW', 'KeyA', 'KeyS', 'KeyD', 'KeyQ', 'KeyE', 'Space']) {
      if (input.enabled(code)) assert.ok(labels[code], stage + ' ' + code);
    }
  }
  const climb = { stage: 'moonClimb' };
  assert.equal(odysseyLabels(climb).Space, 'Resume');
  assert.match(rewindCue(climb, {}).message, /Space/);
  assert.equal(odysseyLabels(lunarFlight()), null);
});

test('node steering stays available and coast controls change with the selected view', () => {
  const flight = { ...transferFields(false), propellant: CAPACITY };
  assert.ok(transferMap(flight));
  assert.equal(odysseyLabels(flight).KeyD, 'Later burn');
  flight.stage = 'moonCoast';
  assert.equal(odysseyLabels(flight).Space, 'Map');
  assert.ok(!transferMap(flight));
  flight.showTrajectory = true;
  assert.equal(odysseyLabels(flight).Space, 'Ship');
  assert.ok(transferMap(flight));
});

test('Odyssey debrief explains failures and names the actual survey site at Earth landing', () => {
  assert.match(odysseyDetail({ result: 'Vehicle damaged' }), /rover/);
  assert.match(odysseyDetail({ result: 'Propellant depleted' }), /power/);
  assert.match(odysseyDetail({ ...lunarOrbitFields(), stage: 'moonLift', result: 'Liftoff failed' }), /45 m/);
  assert.match(odysseyDetail({ result: 'Landed', lunarSite: 1 }), /Dawn Rim/);
  assert.doesNotMatch(odysseyDetail({ stage: 'entry' }), /back away|retrograde/i);
});
