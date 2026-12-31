import test from 'node:test';
import assert from 'node:assert/strict';
import { FUEL, lunarFlight } from './lunar.mjs';
import { MIN_INBOUND, MIN_OUTBOUND, transferFields, transferPlan } from './odyssey-transfer.mjs';
import {
  CIRCULARIZE, DEPLOY_TIME, LUNAR_SITES, MIN_LUNAR, SURVEY_RADIUS, TURN_HEIGHT, flyLunarVisit,
  lunarGlobe, lunarOrbitFields, lunarPlan, lunarVisit, roverTarget, roving,
} from './odyssey-lunar.mjs';
import {
  lunarVisitHelp, lunarVisitInstruments, lunarVisitLabels, lunarVisitReport,
} from './odyssey-lunar-guidance.mjs';

const STEP = 1 / 120;
const space = { brake: true };
const trim = { forward: -1 };
const start = () => ({ ...lunarOrbitFields(), condition: 100, kit: true, elapsed: 100, missionTime: 300000,
  propellant: MIN_LUNAR, goal: 'Home', result: null });
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-6, a + ' vs ' + b);

function hold(flight, seconds, controls = {}) {
  for (let i = 0; i < Math.round(seconds / STEP); i++) flyLunarVisit(flight, controls, STEP);
}

function checkStage(flight, stage) {
  assert.equal(flight.stage, stage);
  assert.ok(lunarVisit(flight));
  assert.equal(flight.result, null);
  const { metrics, message } = lunarVisitInstruments(flight);
  assert.equal(metrics.length, 4);
  assert.ok(message && lunarVisitHelp(flight));
  assert.doesNotMatch(JSON.stringify(metrics), /undefined|NaN|null/);
}

test('the outbound reserve buys one complete visit and blocks a costlier descent', () => {
  assert.ok(!lunarVisit(lunarFlight()));
  const flight = start();
  const outbound = { ...transferFields(false, MIN_LUNAR), burnIndex: 0, nodeStep: 25,
    propellant: MIN_OUTBOUND + MIN_LUNAR };
  assert.ok(transferPlan(outbound).ready);
  assert.equal(transferPlan(outbound).remaining, flight.propellant);
  flyLunarVisit(flight, { right: 1, brake: true }, STEP);
  checkStage(flight, 'moonSite');
  assert.match(lunarVisitInstruments(flight).message, /cheaper/);
  assert.equal(flight.propellant, MIN_LUNAR);
  flight.kit = false;
  flyLunarVisit(flight, { right: -1, brake: true }, STEP);
  assert.ok(!lunarPlan(flight).ready);
  assert.equal(flight.missionTime, 300000);
  flight.kit = true;
  flyLunarVisit(flight, space, STEP);
  checkStage(flight, 'lunar');
});

for (const [site, { name, burn }] of LUNAR_SITES.entries()) {
  test(name + ' → touchdown → seismic station → lander → 100 km orbit with pilot controls', () => {
    const flight = start();
    flight.propellant += burn - LUNAR_SITES[0].burn;
    assert.ok(lunarGlobe(flight));
    flyLunarVisit(flight, { right: site }, STEP);
    assert.ok(lunarVisitInstruments(flight).message.includes(name));
    const budget = flight.propellant;
    flyLunarVisit(flight, space, STEP);
    checkStage(flight, 'lunar');
    assert.ok(!lunarGlobe(flight));
    const handoff = { ...flight };
    hold(flight, 3);
    near(flight.elapsed, handoff.elapsed + 3);
    assert.equal(flight.missionTime, handoff.missionTime);
    assert.equal(flight.altitude, handoff.altitude);
    assert.equal(flight.propellant, budget - burn);
    assert.match(lunarVisitInstruments(flight).message, site ? /Tap A/ : /Tap W/);
    const pulse = site ? 0.75 : 0.6;
    hold(flight, pulse, { ...trim, right: -site, up: 1 - site });
    hold(flight, 11.5 - pulse, trim);
    hold(flight, 1, { ...space, forward: 1 });
    hold(flight, 0.75);
    checkStage(flight, 'moonLanded');
    near(flight.propellant, budget - burn - (FUEL - flight.fuel));
    assert.equal(flight.goal, 'Home');
    assert.equal(lunarVisitLabels(flight).Space, 'Rover');
    flyLunarVisit(flight, space, STEP);
    checkStage(flight, 'roverOut');
    const landed = { ...flight };
    hold(flight, DEPLOY_TIME + 0.1);
    near(flight.roverY, flight.y + 5.6);
    assert.equal(flight.stationInstalled, false);
    assert.ok(roving(flight));
    for (const stage of ['roverBack', 'moonLift']) {
      const turn = roverTarget(flight).turn;
      hold(flight, Math.abs(turn) / 1.3, { right: Math.sign(turn) });
      for (let i = 0; i < 1800 && !roverTarget(flight).stopping; i++) {
        const { roverSpeed, wheelTravel } = flight;
        flyLunarVisit(flight, { up: 1 }, STEP);
        near(flight.wheelTravel - wheelTravel, (roverSpeed + flight.roverSpeed) * STEP / 2);
      }
      const snapshot = { ...flight };
      hold(flight, 2, space);
      hold(snapshot, 2, space);
      assert.deepEqual(flight, snapshot);
      checkStage(flight, stage);
      assert.equal(flight.x, landed.x);
      assert.equal(flight.y, landed.y);
      assert.ok(flight.stationInstalled && !flight.kit);
      assert.equal(flight.propellant, landed.propellant);
      const { x, y } = LUNAR_SITES[site];
      assert.ok(Math.hypot(flight.stationX - x, flight.stationY - y) <= SURVEY_RADIUS);
    }
    if (site) assert.ok(flight.condition < landed.condition);
    assert.ok(Math.hypot(flight.x - flight.roverX, flight.y - flight.roverY) <= 8.5);
    assert.equal(flight.altitude, 0);
    hold(flight, 3.6, { forward: 1 });
    assert.ok(flight.altitude >= TURN_HEIGHT);
    near(flight.propellant, landed.propellant - flight.boostBurn);
    flyLunarVisit(flight, space, STEP);
    checkStage(flight, 'moonClimb');
    assert.ok(lunarGlobe(flight));
    const turnTime = flight.missionTime;
    hold(flight, 6.1);
    assert.ok(flight.altitude >= 15000 && flight.throttle === 0);
    const beforeCoast = flight.propellant;
    hold(flight, 4);
    checkStage(flight, 'moonOrbit');
    near(flight.altitude, 100000);
    assert.ok(flight.missionTime > turnTime + 3000);
    near(flight.propellant, beforeCoast);
    assert.equal(flyLunarVisit(flight, space, STEP), 'ascent');
    assert.equal(flyLunarVisit(flight, space, STEP), undefined);
    near(flight.propellant, beforeCoast - CIRCULARIZE);
    assert.ok(flight.propellant >= MIN_INBOUND);
    const home = transferPlan({ ...flight, ...transferFields(true), burnIndex: 0, nodeStep: 6 });
    assert.ok(home.ready);
  });
}

test('manual touchdown retains failure details and deducts wear on marginal success', () => {
  const flight = start();
  flyLunarVisit(flight, space, STEP);
  const failed = { ...flight };
  hold(failed, 10, { right: 1 });
  assert.equal(failed.result, 'Off pad');
  assert.match(lunarVisitReport(failed), /pad/);
  Object.assign(flight, { altitude: 0.01, sink: 2.4, x: 2, y: -3, vx: 0.7, vy: 0 });
  flyLunarVisit(flight, trim, STEP);
  checkStage(flight, 'moonLanded');
  assert.ok(flight.condition < 100);
  flyLunarVisit(flight, space, STEP);
  near(flight.roverX, flight.x);
  near(flight.roverY, flight.y + 5.6);
  hold(flight, 4, space);
  assert.ok(!flight.stationInstalled && flight.kit);
});

test('turning too early cannot skip launch, and losing thrust can bring the lander back down', () => {
  const flight = { ...start(), stage: 'moonLift', altitude: 0, throttle: 0 };
  hold(flight, 0.5, { ...space, forward: 1 });
  assert.equal(flight.stage, 'moonLift');
  hold(flight, 7);
  assert.equal(flight.result, 'Liftoff failed');
  assert.match(lunarVisitReport(flight), /Hold \+/);
  near(flight.propellant, MIN_LUNAR - flight.boostBurn);
});

test('empty landing tanks and a full boost still protect the exact Earth burn', () => {
  const flight = { ...start(), stage: 'moonLift', altitude: 0, throttle: 0,
    propellant: MIN_LUNAR - LUNAR_SITES[0].burn - FUEL };
  hold(flight, 7, { forward: 1 });
  assert.equal(flight.throttle, 0);
  flyLunarVisit(flight, space, STEP);
  hold(flight, 10.1);
  assert.equal(flyLunarVisit(flight, space, STEP), 'ascent');
  assert.equal(flight.propellant, MIN_INBOUND);
});
