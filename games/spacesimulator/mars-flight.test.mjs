import test from 'node:test';
import assert from 'node:assert/strict';
import {
  CHUTE, INSERTION, MARS_RCS, SITE, TURN_HEIGHT, chuteReady, descentFuel, flyMarsFlight,
  marsEntryFields, marsFlightTap, marsFlying, marsLanding, marsLaunchFields, safeMarsDescent, terrainHeight,
} from './mars-flight.mjs';
import {
  marsFlightHelp, marsFlightInstruments, marsFlightLabels, marsFlightReport,
} from './mars-flight-guidance.mjs';

const STEP = 1 / 120;
const space = { brake: true };
const flare = { forward: 1 };
const start = (pass = 45) => ({ ...marsEntryFields(pass), condition: 100, propellant: 2045,
  missionTime: 23000000, elapsed: 75, result: null });
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-6, a + ' vs ' + b);

function hold(flight, seconds, commands = {}) {
  for (let i = 0; i < Math.round(seconds / STEP); i++) {
    const event = flyMarsFlight(flight, commands, STEP);
    if (event || flight.result) return event;
  }
}

function checkStage(flight, stage) {
  assert.equal(flight.result, null);
  assert.equal(flight.stage, stage);
  assert.ok(marsFlying(flight));
  const { metrics, message } = marsFlightInstruments(flight);
  assert.equal(metrics.length, 4);
  assert.ok(message && marsFlightHelp(flight));
  assert.doesNotMatch(JSON.stringify(metrics), /undefined|NaN|null/);
  assert.equal(marsFlightTap(flight, 'Space'), ['marsEntry', 'marsLift', 'marsOrbit'].includes(stage));
  assert.equal(marsFlightTap(flight, 'KeyA'), false);
}

function approach(pass, bank = -1) {
  const flight = start(pass);
  checkStage(flight, 'marsEntry');
  hold(flight, 2);
  assert.equal(flight.missionTime, 23000000);
  near(flight.elapsed, 77);
  hold(flight, 20, { right: bank });
  assert.ok(chuteReady(flight));
  assert.match(marsFlightInstruments(flight).message, /Space now/);
  flyMarsFlight(flight, space, 0);
  checkStage(flight, 'marsChute');
  hold(flight, 16);
  checkStage(flight, 'marsDescent');
  assert.ok(safeMarsDescent(flight));
  assert.ok(!safeMarsDescent({ ...flight, landerFuel: flight.landerFuel + 1 }));
  const takeover = { ...flight };
  hold(flight, 3);
  near(flight.elapsed, takeover.elapsed + 3);
  assert.equal(flight.missionTime, takeover.missionTime);
  assert.equal(flight.altitude, 42);
  assert.ok(descentFuel(flight) < 300);
  return flight;
}

for (const pass of [40, 45, 50]) {
  test('bank, deploy, land from a ' + pass + ' km pass and launch to the orbiter', () => {
    const flight = approach(pass);
    assert.equal(marsFlightLabels(flight).KeyE, 'Flare');
    // Timed one-finger sequence. Releasing WASD brakes the lateral jets.
    hold(flight, 3, { up: 1 });
    hold(flight, 2, { right: -1 });
    hold(flight, 5.2);
    assert.match(marsFlightInstruments(flight).message, /Hold R/);
    assert.equal(hold(flight, 8, flare), 'landed');
    assert.equal(flyMarsFlight(flight, flare, STEP), undefined);
    const { x, y, landerFuel, condition } = flight;
    assert.ok(landerFuel < start().landerFuel && descentFuel(flight) > 0);
    assert.equal(condition, 100);
    assert.ok(marsLanding(flight).offset < SITE.offset);
    assert.equal(flight.altitude, terrainHeight(x, y));
    assert.ok(flight.marsLanded);
    Object.assign(flight, marsLaunchFields());
    checkStage(flight, 'marsLift');
    const onGround = flight.missionTime;
    hold(flight, 1, flare);
    assert.equal(flight.missionTime, onGround);
    flight.sampleDelivered = true;
    hold(flight, 4, flare);
    flyMarsFlight(flight, space, 0);
    checkStage(flight, 'marsLift');
    hold(flight, 1, flare);
    assert.ok(flight.altitude > TURN_HEIGHT);
    assert.equal(flight.x, x);
    assert.equal(flight.y, y);
    near(flight.landerFuel, landerFuel - flight.boostBurn);
    flyMarsFlight(flight, space, 0);
    checkStage(flight, 'marsClimb');
    hold(flight, 10.1);
    assert.ok(flight.altitude >= 90000 && !flight.throttle);
    const coastFuel = flight.landerFuel;
    hold(flight, 5);
    checkStage(flight, 'marsOrbit');
    near(flight.altitude, 250000);
    const arrival = flight.missionTime;
    assert.ok(arrival > onGround + 3000);
    hold(flight, 3);
    assert.equal(arrival, flight.missionTime);
    assert.equal(coastFuel, flight.landerFuel);
    assert.equal(flyMarsFlight(flight, space, 0), 'rendezvous');
    assert.equal(flyMarsFlight(flight, space, 0), undefined);
    near(flight.landerFuel, coastFuel - INSERTION);
    assert.ok(flight.landerFuel >= MARS_RCS);
    assert.equal(flight.propellant, 2045);
    assert.ok(flight.sampleDelivered && flight.marsOrbitReached);
  });
}

test('directional guidance flies an opposite bank with touch-sized holds', () => {
  const flight = approach(40, 1);
  for (let i = 0; i < 80 && !flight.marsLanded && !flight.result; i++) {
    const { message } = marsFlightInstruments(flight);
    const controls = { right: -Number(message.startsWith('Hold A')), up: Number(message.startsWith('Hold W')),
      forward: Number(message.includes('Hold R')) };
    hold(flight, 0.3, controls);
  }
  assert.ok(flight.marsLanded);
  assert.ok(marsLanding(flight).drift <= SITE.drift);
});

test('early deployment interlocks, peak heat, and a generous chute window before the floor', () => {
  const flight = start();
  flyMarsFlight(flight, space, 0);
  checkStage(flight, 'marsEntry');
  const hot = { ...flight };
  hold(hot, 0.08, { right: 1 });
  hold(hot, 6);
  assert.equal(hot.result, 'Mars shield lost');
  hold(flight, 17, { right: -1 });
  assert.ok(chuteReady(flight));
  hold(flight, 7);
  assert.ok(chuteReady(flight));
  const late = { ...flight, altitude: CHUTE.floor };
  flyMarsFlight(late, space, 0);
  hold(late, 12);
  checkStage(late, 'marsDescent');
  assert.ok(safeMarsDescent(late));
  hold(flight, 6);
  assert.equal(flight.result, 'Missed parachute');
  assert.match(marsFlightReport(flight), /540/);
});

test('contact checks use the local terrain, vertical and horizontal velocities, and protect the launch reserve', () => {
  const f = { ...start(), stage: 'marsDescent', descending: true, x: 0, y: 0, altitude: 0.001, sink: 1.1 };
  for (const [properties, result] of [
    [{ sink: 3.4 }, 'Hard Mars landing'], [{ vx: 2 }, 'Lander tipped'],
    [{ x: 45, y: 82, altitude: 0.001 + terrainHeight(45, 82) }, 'Missed lakebed'],
  ]) {
    const trial = { ...f, ...properties };
    flyMarsFlight(trial, flare, STEP);
    assert.equal(trial.result, result);
    assert.equal(trial.altitude, terrainHeight(trial.x, trial.y));
    assert.ok(marsFlightReport(trial));
  }
  const marginal = { ...f, vx: 1.4, sink: 2 };
  assert.equal(flyMarsFlight(marginal, flare, STEP), 'landed');
  assert.ok(marginal.condition < f.condition);
  const hover = { ...f, altitude: 10, landerFuel: f.landerFuel - descentFuel(f) + 2 };
  hold(hover, 2, space);
  assert.equal(hover.result, 'Descent fuel depleted');
  near(descentFuel(hover), 0);
});

test('hover stops motion, Q increases sink, and an abandoned boost falls back to the lakebed', () => {
  const flight = { ...start(), stage: 'marsDescent', x: 4, y: 3, altitude: 18, sink: 3.4, vx: 2 };
  const predicted = marsLanding(flight).stopX;
  hold(flight, 2, space);
  near(flight.x, predicted);
  near(flight.sink, 0);
  near(flight.vx, 0);
  hold(flight, 1.5, { forward: -1 });
  assert.ok(flight.sink > 5);
  Object.assign(flight, marsLaunchFields(), { sampleDelivered: true });
  hold(flight, 0.4, flare);
  hold(flight, 6);
  assert.equal(flight.result, 'Launch failed');
  assert.equal(flight.altitude, 0);
});

test('a late turn after booster cutoff keeps speed positive and preserves the full RCS reserve', () => {
  const flight = { ...start(), ...marsLaunchFields(), sampleDelivered: true };
  flight.landerFuel -= descentFuel(flight);
  hold(flight, 68, flare);
  assert.ok(flight.altitude > TURN_HEIGHT && flight.climb < 0 && !flight.throttle);
  flyMarsFlight(flight, space, 0);
  checkStage(flight, 'marsClimb');
  flyMarsFlight(flight, {}, STEP);
  assert.ok(flight.speed > 0);
  hold(flight, 15);
  assert.equal(flyMarsFlight(flight, space, 0), 'rendezvous');
  assert.equal(flight.landerFuel, MARS_RCS);
});
