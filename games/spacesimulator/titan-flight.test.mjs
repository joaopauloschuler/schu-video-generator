import test from 'node:test';
import assert from 'node:assert/strict';
import {
  advanceTitanClock, flyTitanFlight, safeTitanFlight, titanCanDive, titanCanRecover, titanFlightFields,
  titanFlightTap, titanNavigation, titanObservation, titanSailFields,
} from './titan-flight.mjs';
import { titanFlightHelp, titanFlightInstruments, titanFlightLabels } from './titan-flight-guidance.mjs';
import { titanTransferFields } from './titan-transfer.mjs';
import { carrierAt, titanDepth, titanHeight, titanSite, titanWeather } from './titan-world.mjs';
import { discoverTitan, titanDiscovered, titanMapped } from './titan-survey.mjs';
import { recoverTitan, sailToRings, splashTitan } from './titan-flight.test-helper.mjs';

function release(titanOffset = 0, titanFree = false) {
  const f = { elapsed: 87, missionTime: 193402009.9, propellant: 5800, condition: 97, titanOffset, titanFree };
  return Object.assign(f, titanFlightFields(f));
}

function pilot(f) {
  return (ms, keys = '') => {
    const held = key => keys.includes(key);
    const stage = f.stage;
    const c = { right: held('D') - held('A'), up: held('W') - held('S'), forward: held('E') - held('Q'), brake: held(' ') };
    if (!ms) return flyTitanFlight(f, c, 0);
    for (let t = 0; t < ms; t += 1000 / 120) {
      const dt = Math.min(1 / 120, (ms - t) / 1000);
      flyTitanFlight(f, stage === f.stage ? c : {}, dt);
    }
  };
}

test('pilot splashes down, sails, dives, then flies to a moving pickup at different carrier phases', () => {
  for (const [offset, duration] of [[-180, 20], [0, 44], [180, 100]]) {
    const f = release(offset), hold = pilot(f);
    assert.ok(safeTitanFlight(f));
    assert.equal(f.x, offset);
    assert.equal(f.altitude, 4000);
    assert.equal(titanNavigation(f).id, 'rings');
    assert.match(titanFlightInstruments(f).message, /Hold S/);
    const replay = { ...f };
    splashTitan(hold);
    assert.equal(f.stage, 'titanSail');
    assert.ok(!f.result && safeTitanFlight(f));
    assert.ok(titanCanDive(f));
    assert.notEqual(f.titanRadar, replay.titanRadar);
    assert.ok(titanMapped(f, replay.x, replay.y));
    f.titanTarget = 'rings';
    sailToRings(hold);
    assert.ok(f.titanAnchored);
    assert.ok(Math.hypot(f.anchorX, f.anchorY) < 225);
    assert.ok(titanDepth(f.anchorX, f.anchorY) > 85);
    f.stage = 'titanDive';
    assert.ok(safeTitanFlight(f));
    const ship = carrierAt(f.titanTime);
    advanceTitanClock(f, duration);
    assert.notDeepEqual(ship, carrierAt(f.titanTime));
    discoverTitan(f, 'rings');
    Object.assign(f, titanSailFields(f, true));
    assert.ok(safeTitanFlight(f) && f.titanEvidence);
    assert.equal(titanNavigation(f).id, 'carrier');
    recoverTitan(f, (ms, keys) => {
      if (keys === ' ') {
        assert.ok(titanCanRecover(f));
        assert.match(titanFlightInstruments(f).message, /pickup/);
        assert.equal(hold(ms, keys), 'pickup');
      } else hold(ms, keys);
      if (keys === 'E') assert.ok(safeTitanFlight(f));
    });
    Object.assign(f, titanTransferFields(true));
    assert.equal(f.stage, 'titanLaunch');
    assert.ok(f.titanRecovered && safeTitanFlight(f));
    assert.ok(titanDiscovered(f, 'rings'));
    assert.equal(f.propellant, replay.propellant);
    assert.equal(f.condition, replay.condition);
    assert.equal(f.missionTime, replay.missionTime + f.titanTime);
    assert.ok(Math.abs((f.elapsed - replay.elapsed) * 6 - f.titanTime) < 1e-6);
    assert.ok(safeTitanFlight({ ...f, stage: 'entry', returnEpoch: f.missionTime, x: 0, y: 0, altitude: 150000 }));
    for (const patch of [{ titanEvidence: false }, { titanDives: 0 }, { titanRecovered: false }, { titanFree: true },
      { titanTime: 0 }, { titanSeed: 0 }, { x: 0 }, { anchorX: 1e9 }, { heading: 370 }]) {
      assert.ok(!safeTitanFlight({ ...f, ...patch }));
    }
  }
});

test('splashdown carries heading and momentum into sailing, and waits for a slow boat to drop anchor', () => {
  const f = release(0, true), hold = pilot(f);
  hold(16000, 'S');
  assert.match(titanFlightInstruments(f).message, /Hold Q/);
  hold(8000, 'Q');
  assert.equal(f.stage, 'titanFlight');
  const before = { ...f };
  flyTitanFlight(f, { forward: -1 }, 4);
  assert.equal(f.stage, 'titanSail');
  assert.ok(f.speed > 15 && f.vy > 15 && Math.abs(f.heading - before.heading) < 1);
  assert.ok(f.y > before.y && f.y < before.y + 250);
  assert.ok(safeTitanFlight(f));
  assert.equal(hold(0, ' '), undefined);
  assert.ok(!f.titanAnchored);
  hold(1500);
  assert.equal(hold(0, ' '), 'dive');
  Object.assign(f, titanSailFields(f, false));
  assert.ok(!f.titanEvidence && !f.titanAnchored);
  hold(2000, 'S');
  assert.ok(f.y < f.anchorY);
  hold(2000, 'D');
  assert.ok(f.heading > 100 && f.heading < 130);
  hold(0, 'E');
  assert.ok(safeTitanFlight(f));
  hold(6100, 'W');
  assert.ok(f.altitude > 1050 && !f.result);
});

test('standalone free flight keeps both clocks and guides a return to the sky scan', () => {
  const f = titanFlightFields({ titanFree: true });
  assert.ok(safeTitanFlight(f));
  assert.ok(!safeTitanFlight({ ...f, elapsed: NaN }));
  assert.ok(!safeTitanFlight({ ...f, titanEpoch: Infinity, missionTime: Infinity }));
  flyTitanFlight(f, { up: 1 }, 10);
  assert.ok(Math.abs(f.elapsed - 10) < 1e-8);
  assert.ok(Math.abs(f.missionTime - 60) < 1e-8 && f.titanTime === f.missionTime);
  f.titanTarget = 'sky';
  const target = titanNavigation(f);
  assert.ok(target.distance > target.radius);
  f.heading = target.bearing;
  const { message, metrics } = titanFlightInstruments(f);
  assert.match(message, /Saturn Rise/);
  assert.doesNotMatch(metrics[1][3], /Q/);
});

test('touch taps scan Saturn above the deck, photograph a cone and sample a river on the same chart', () => {
  const f = release(0, true), hold = pilot(f);
  for (const code of ['KeyW', 'KeyA', 'KeyS', 'KeyD', 'KeyE', 'KeyQ', 'Space']) {
    assert.ok(titanFlightLabels(f)[code]);
    assert.equal(titanFlightTap(f, code), code === 'Space');
  }
  assert.equal(titanNavigation(f).id, 'sky');
  hold(5800, 'W');
  assert.ok(f.altitude > titanWeather(f).top);
  assert.match(titanFlightInstruments(f).message, /Space/);
  hold(0, ' ');
  assert.ok(titanDiscovered(f, 'sky'));
  for (const id of ['caldera', 'dunes', 'river']) {
    const { x, y } = titanSite(id);
    f.x = x;
    f.y = y;
    f.titanTarget = id;
    if (id === 'river') {
      Object.assign(f, { stage: 'titanSail', altitude: 0, speed: 0, vx: 0, vy: 0 });
      assert.ok(titanFlightTap(f, 'KeyQ') && titanFlightTap(f, 'KeyE') && titanFlightTap(f, 'Space'));
      assert.ok(!titanCanDive(f));
    } else f.altitude = titanHeight(x, y) + 360;
    assert.equal(titanNavigation(f).id, id);
    assert.equal(titanObservation(f).id, id);
    assert.equal(titanFlightInstruments(f).metrics.length, 4);
    hold(0, id === 'river' ? 'Q' : ' ');
    assert.ok(titanDiscovered(f, id));
  }
  hold(0, 'E');
  assert.equal(f.stage, 'titanFlight');
  assert.ok(!f.titanEvidence && !f.titanRecovered);
});

test('wind and turbulence perturb the same commands and the shore arrests a boat without stranding it', () => {
  const f = { ...release(), y: 0, altitude: 400 };
  const storm = { ...f, titanTime: 720 };
  flyTitanFlight(f, { up: 1 }, 1);
  flyTitanFlight(storm, { up: 1 }, 1);
  assert.notEqual(f.vx, storm.vx);
  assert.notEqual(f.climb, storm.climb);
  const boat = { ...release(), stage: 'titanSail', altitude: 0, x: 0, y: 950, heading: 90, vy: 0, speed: 0 };
  flyTitanFlight(boat, { up: 1 }, 25);
  assert.ok(boat.x > 500 && titanDepth(boat.x, boat.y) >= 1.4 && boat.speed === 0);
  const shore = boat.x;
  flyTitanFlight(boat, { up: -1 }, 4);
  assert.ok(boat.x < shore - 100 && !boat.result);
});

test('a takeoff facing a steep shore cannot displace the safe sailing checkpoint', () => {
  const f = { ...release(0, true), stage: 'titanSail', altitude: 0, x: 0, y: -2650, heading: 90,
    speed: 0, vy: 0, titanLandings: 1 };
  advanceTitanClock(f, 100);
  flyTitanFlight(f, { up: 1 }, 60);
  assert.ok(safeTitanFlight(f));
  flyTitanFlight(f, { forward: 1 }, 0);
  assert.equal(f.stage, 'titanFlight');
  assert.ok(!safeTitanFlight(f));
  pilot(f)(1500, 'W');
  assert.equal(f.result, 'Titan terrain strike');
});

test('warn about terrain, explain hard impact, and bar recovery without evidence', () => {
  const f = release();
  pilot(f)(25000, 'S');
  assert.equal(f.result, 'Hard splashdown');
  assert.match(titanFlightHelp(f), /Q/);
  assert.ok(!safeTitanFlight(f));
  const { x, y } = titanSite('island');
  const land = { ...release(), x, y, altitude: titanHeight(x, y) + 2, climb: -25 };
  assert.ok(titanFlightInstruments(land).warning);
  flyTitanFlight(land, { up: -1 }, 1);
  assert.equal(land.result, 'Titan terrain strike');
  const early = { ...release(), ...carrierAt(0) };
  assert.ok(!titanCanRecover(early));
  assert.equal(pilot(early)(0, ' '), undefined);
});

test('free exploration can dive again, relaunch, land elsewhere and keep its discoveries', () => {
  const f = release(0, true), hold = pilot(f);
  splashTitan(hold);
  assert.equal(hold(0, ' '), 'dive');
  Object.assign(f, titanSailFields(f, false));
  hold(2000, 'W');
  hold(1500);
  assert.equal(hold(0, ' '), 'dive');
  discoverTitan(f, 'rings');
  f.titanTarget = 'spires';
  Object.assign(f, titanSailFields(f, true));
  assert.equal(titanNavigation(f).id, 'spires');
  assert.equal(f.titanDives, 2);
  assert.ok(safeTitanFlight(f));
  hold(0, 'E');
  assert.match(titanFlightInstruments(f).message, /Hold W/);
  hold(3000, 'W');
  hold(10500, 'Q');
  assert.equal(f.titanLandings, 2);
  assert.ok(f.y > f.anchorY + 1000 && titanDiscovered(f, 'rings'));
  assert.ok(safeTitanFlight(f) && !f.titanRecovered);
});
