import { promptedCommand } from './journey-controls.test-helper.mjs';
import assert from 'node:assert/strict';
import test from 'node:test';
import { flyTitanFlight, safeTitanFlight, titanCanRecover, titanFlightFields, titanSailFields } from './titan-flight.mjs';
import { recoverTitan, sailToRings, splashTitan } from './titan-flight.test-helper.mjs';
import { carrierAt, titanDepth, titanSite } from './titan-world.mjs';
import { titanDiscovered } from './titan-survey.mjs';
import { titanTransferFields } from './titan-transfer.mjs';
import {
  flyTitanSub, safeTitanSub, titanDiving, titanPulse, titanSubFields, titanSubTap, titanSubTarget,
} from './titan-sub.mjs';
import { titanSubHelp, titanSubInstruments, titanSubLabels } from './titan-sub-guidance.mjs';
import { titanSubCamera } from './titan-sub-camera.mjs';
import { dockTitanSub, pilotTitanSub, soundTitan } from './titan-sub.test-helper.mjs';

function pilot(f) {
  return (ms, keys = '') => {
    const held = key => keys.includes(key);
    const c = { right: held('D') - held('A'), up: held('W') - held('S'), forward: held('E') - held('Q'), brake: held(' ') };
    const fly = titanDiving(f) ? flyTitanSub : flyTitanFlight;
    let event;
    if (!ms) event = fly(f, c, 0);
    for (let t = 0; t < ms; t += 1000 / 120) {
      const dt = Math.min(1 / 120, (ms - t) / 1000);
      fly(f, c, dt);
    }
    if (event === 'dive') Object.assign(f, titanSubFields(f));
    if (event === 'delivered' || event === 'surfaced') Object.assign(f, titanSailFields(f, event === 'delivered'));
    if (event === 'pickup') Object.assign(f, titanTransferFields(true));
    return event;
  };
}

function launch(titanOffset = 0, titanFree = false) {
  const f = { ...titanFlightFields({ titanOffset, titanFree }), condition: 97, propellant: 5800 };
  const hold = pilot(f);
  splashTitan(hold);
  sailToRings(hold);
  assert.ok(titanDiving(f));
  return f;
}

test('the pilot sounds two ends of Echo Rings and returns to a real anchor before carrier pickup', () => {
  for (const offset of [-180, 0, 180]) {
    const f = launch(offset);
    const release = { ...f };
    const hold = pilot(f);
    assert.ok(safeTitanFlight(f) && safeTitanSub(f));
    assert.deepEqual([f.subX, f.subY], [f.anchorX, f.anchorY]);
    assert.ok(!titanDiscovered(f, 'rings'));
    const ship = carrierAt(f.titanTime);
    for (const code of ['KeyW', 'KeyA', 'KeyS', 'KeyD', 'KeyE', 'KeyQ', 'Space']) {
      assert.ok(titanSubLabels(f)[code]);
      assert.equal(titanSubTap(f, code), code === 'Space');
    }
    assert.equal(titanSubInstruments(f).metrics.length, 4);
    assert.match(titanSubHelp(f), /Space/);
    hold(0, ' ');
    assert.ok(!f.subFirst);
    hold(600, 'Q');
    assert.equal(titanPulse(f).depth, release.subDepth);
    assert.ok(titanPulse(f).radius > 50);
    hold(700);
    soundTitan(f, hold);
    assert.ok(f.subFirst && !f.subSecond && !titanDiscovered(f, 'rings'));
    assert.equal(titanSubTarget(f).target.name, 'North');
    hold(0, ' ');
    assert.ok(!f.subSecond && safeTitanSub(f));
    const retry = JSON.parse(JSON.stringify(f));
    soundTitan(f, hold);
    assert.ok(titanDiscovered(f, 'rings') && !f.titanEvidence && f.subSecond);
    assert.ok(!titanCanRecover({ ...f, stage: 'titanFlight', ...carrierAt(f.titanTime) }));
    assert.ok(safeTitanSub(f) && safeTitanFlight(f));
    assert.match(titanSubInstruments(f).message, /Profile stored/);
    dockTitanSub(f, hold);
    assert.ok(f.titanEvidence && safeTitanSub(f) && safeTitanFlight(f));
    assert.equal(f.stage, 'titanSail');
    assert.equal(f.x, release.anchorX);
    assert.equal(f.y, release.anchorY);
    assert.ok(!titanDiscovered(release, 'rings') && !release.titanEvidence);
    assert.notDeepEqual(ship, carrierAt(f.titanTime));
    assert.equal(f.condition, release.condition);
    assert.equal(f.propellant, release.propellant);
    soundTitan(retry, pilot(retry));
    dockTitanSub(retry, pilot(retry));
    assert.deepEqual(retry, f);
    recoverTitan(f, hold);
    assert.equal(f.stage, 'titanLaunch');
    assert.ok(safeTitanFlight(f) && safeTitanSub(f));
    assert.ok(safeTitanSub({ ...f, stage: 'entry', x: 0, y: 0 }));
    for (const patch of [{ subSite: '' }, { subFirst: 0 }, { subSecondDepth: 3 }, { subFirstY: f.subSecondY },
      { subSecond: f.subFirst + 1 }, { subX: 1e5 }, { subDepth: 42 }, { subRings: 0 }, { titanFinds: 0 },
      { subSpires: 1 }, { titanEvidence: false }, { subDocked: false }, { subStart: Infinity }]) {
      assert.ok(!safeTitanSub({ ...f, ...patch }), JSON.stringify(patch));
    }
  }
});

test('one finger can complete the survey by following the live guidance', () => {
  for (const ms of [300, 500, 700]) {
    const f = launch(), hold = pilot(f);
    for (let i = 0; i < 250 && titanDiving(f); i++) {
      const { message } = titanSubInstruments(f);
      const key = message.match(/^(?:Tap|Hold) (\w+)/)?.[1];
      if (key === 'Space') hold(0, ' ');
      else hold(ms, promptedCommand(f, key));
    }
    assert.ok(f.titanEvidence && f.subDocked && safeTitanSub(f), JSON.stringify(f));
  }
});

test('abort a partial profile, return empty, then deliver two surveys and retain both on a later dive', () => {
  const f = launch(0, true), hold = pilot(f);
  soundTitan(f, hold);
  dockTitanSub(f, hold);
  assert.equal(f.stage, 'titanSail');
  assert.ok(!f.titanEvidence && !titanDiscovered(f, 'rings') && safeTitanSub(f));
  assert.ok(!safeTitanSub({ ...f, titanEvidence: true }));
  assert.equal(hold(0, ' '), 'dive');
  assert.ok(!f.subFirst && !f.subSecond);
  pilotTitanSub(f, hold);
  assert.ok(f.titanEvidence && titanDiscovered(f, 'rings') && safeTitanSub(f));
  assert.equal(f.subRings, 2);
  const spires = titanSite('spires');
  Object.assign(f, { x: spires.x, y: spires.y, titanTarget: 'spires' });
  assert.equal(hold(0, ' '), 'dive');
  assert.ok(safeTitanSub(f) && safeTitanFlight(f));
  assert.equal(titanSubTarget(f).target.name, 'West');
  pilotTitanSub(f, hold);
  assert.equal(f.subSpires, 3);
  assert.ok(titanDiscovered(f, 'spires') && safeTitanSub(f));
  assert.equal(f.titanTarget, 'spires');
  assert.equal(hold(0, ' '), 'dive');
  assert.ok(safeTitanSub(f));
  dockTitanSub(f, hold);
  assert.ok(safeTitanSub(f) && f.titanEvidence && f.titanDives === 4);
  assert.ok(titanDiscovered(f, 'rings') && titanDiscovered(f, 'spires'));
  assert.ok(!titanCanRecover({ ...f, stage: 'titanFlight', ...carrierAt(f.titanTime) }));
});

test('remote free dive sounds any seabed, stops short of terrain and requires surfacing at the boat', () => {
  const f = titanFlightFields({ titanFree: true }), hold = pilot(f);
  assert.ok(safeTitanSub(f));
  assert.ok(!safeTitanSub({ ...f, titanFinds: titanSite('rings').bit }));
  splashTitan(hold);
  assert.equal(hold(0, ' '), 'dive');
  assert.ok(!titanSubTarget(f).line);
  assert.equal(titanSubLabels(f).Space, 'Sonar');
  hold(5000, 'D');
  hold(1000);
  hold(30000, 'Q');
  assert.ok(titanSubInstruments(f).warning);
  assert.equal(f.subDepth, titanDepth(f.subX, f.subY, f.titanSeed) - 4);
  hold(1000, 'W');
  assert.ok(titanSubTarget(f).clearance >= 4 - 1e-8);
  hold(30000, 'E');
  assert.equal(hold(0, ' '), undefined);
  assert.ok(safeTitanSub(f) && titanPulse(f));
  dockTitanSub(f, hold);
  assert.equal(f.stage, 'titanSail');
  assert.ok(safeTitanSub(f) && safeTitanFlight(f) && !f.titanEvidence);
  assert.ok(!titanSubTap(f, 'Space'));
});

test('chase view clears the terrain and keeps the hull in the HUD gap on desktop and phone', () => {
  const f = launch();
  for (const [width, height, room] of [[1280, 800, 510], [390, 844, 340], [740, 330, 105]]) {
    const view = { left: width * .45, right: width * .45, centerY: height / 2, up: room * .6, down: room * .4 };
    for (const [x, y] of [[0, 0], [45, 93], [-2380, 3570]]) for (const d of [3, 80, titanDepth(x, y) - 4]) {
      Object.assign(f, { subX: x, subY: y, subDepth: d });
      const pose = titanSubCamera(f, view, width, height);
      assert.deepEqual(pose, titanSubCamera({ ...f }, view, width, height));
      assert.ok(pose.centerY < view.centerY + view.down && pose.centerY > view.centerY - view.up);
      const { eye, focus } = pose;
      for (let i = 1; i <= 25; i++) {
        const at = k => focus[k] + i / 25 * (eye[k] - focus[k]);
        assert.ok(at('depth') > 0 && at('depth') < titanDepth(at('x'), at('y')));
      }
    }
  }
});
