import test from 'node:test';
import assert from 'node:assert/strict';
import { flyMarsFlight, marsEntryFields, marsLaunchFields, terrainHeight } from './mars-flight.mjs';
import {
  CORE_DEPTH, DRONE_STAGES, HANDOFF_TIME, SCAN_TIME, drillLayer, droneClearance, droneTarget, flyMarsDrone,
  marsDroneFields, marsDroneTap, marsDroning, safeDroneCheckpoint,
} from './mars-drone.mjs';
import {
  marsDroneHelp, marsDroneInstruments, marsDroneLabels, marsDroneReport,
} from './mars-drone-guidance.mjs';

const STEP = 1 / 120;
const keys = { W: { up: 1 }, S: { up: -1 }, A: { right: -1 }, D: { right: 1 }, Space: { brake: true } };
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-5, a + ' vs ' + b);

// The 45 km pass and timed bank in mars-flight.test.mjs reach this final tick.
function start(x = 0.8335210057576026, y = 0.5) {
  const f = { ...marsEntryFields(), x, y, stage: 'marsDescent', descending: true, altitude: 0.003,
    sink: 1.1, elapsed: 132.25, missionTime: 23000315.8, condition: 100, propellant: 2045, result: null };
  assert.equal(flyMarsFlight(f, { forward: 1 }, STEP), 'landed');
  return Object.assign(f, marsDroneFields(f));
}

// A change of controls releases physical keys in flightInput.
function hold(f, seconds, key = {}) {
  const stage = f.stage;
  for (let i = 0; i < Math.round(seconds / STEP); i++) {
    const event = flyMarsDrone(f, keys[key] ?? key, STEP);
    if (event || f.stage !== stage) return event;
  }
}

function checkpoint(f, stage) {
  assert.equal(f.stage, stage);
  assert.ok(marsDroning(f));
  assert.ok(safeDroneCheckpoint(JSON.parse(JSON.stringify(f))));
  assert.ok(!safeDroneCheckpoint({ ...f, sampleDelivered: true }));
  assert.ok(!safeDroneCheckpoint({ ...f, droneVx: 4 }));
  assert.equal(marsDroneTap(f, 'Space'), stage === 'droneLand');
  assert.equal(marsDroneTap(f, 'KeyW'), false);
  assert.ok(marsDroneLabels(f).Space && marsDroneHelp(f) && marsDroneReport(f));
  const { message, metrics } = marsDroneInstruments(f);
  assert.ok(message);
  assert.equal(metrics.length, 4);
  assert.doesNotMatch(JSON.stringify(metrics), /undefined|NaN|null/);
  if (stage !== 'droneLand') {
    const copy = { ...f };
    flyMarsDrone(f, keys.Space, 0);
    assert.deepEqual(f, copy);
  }
}

test('land, scan, drill and hand off a sealed core using timed single-finger controls', () => {
  const f = start();
  const { x, y, altitude, landerFuel, propellant, condition } = f;
  assert.equal(f.droneX, x);
  assert.equal(f.droneY, y);
  checkpoint(f, DRONE_STAGES[0]);
  hold(f, 10, 'W');
  hold(f, 5.6, 'D');
  assert.match(marsDroneInstruments(f).message, /Hold Space/);
  hold(f, 3.5, 'Space');
  checkpoint(f, 'droneLand');
  assert.equal(f.droneScan, SCAN_TIME);
  assert.match(marsDroneInstruments(f).message, /Ancient clay reservoir/);
  const elapsed = f.elapsed;
  flyMarsDrone(f, keys.Space, 0);
  assert.equal(f.elapsed, elapsed);
  assert.ok(f.droneLanding && !safeDroneCheckpoint(f));
  hold(f, 2.2);
  checkpoint(f, 'droneDrill');
  assert.equal(droneClearance(f), 0);
  assert.equal(droneTarget(f).distance, 0);
  const strata = new Set();
  for (let i = 0; i < 6; i++) {
    strata.add(drillLayer(f.coreDepth).name);
    hold(f, 1, 'Space');
    assert.ok(!f.drillLocked);
    hold(f, 0.7);
  }
  assert.deepEqual([...strata], ['Dust', 'Salt', 'Clay']);
  checkpoint(f, 'droneBack');
  assert.equal(f.coreDepth, CORE_DEPTH);
  assert.ok(f.sampleSealed && !f.sampleDelivered);
  assert.ok(!safeDroneCheckpoint({ ...f, coreDepth: 0 }));
  hold(f, 12, 'S');
  hold(f, 6.1, 'A');
  hold(f, 1, 'Space');
  assert.ok(f.handoff > 0 && !f.sampleDelivered);
  assert.equal(hold(f, 2, 'Space'), 'delivered');
  assert.equal(f.handoff, HANDOFF_TIME);
  assert.ok(f.sampleDelivered);
  near(f.droneX, x);
  near(f.droneY, y);
  assert.match(marsDroneReport(f), /lander has/);
  const delivered = { ...f };
  assert.equal(hold(f, 1, 'Space'), undefined);
  assert.deepEqual(f, delivered);
  assert.deepEqual({ x: f.x, y: f.y, altitude: f.altitude, landerFuel: f.landerFuel,
    propellant: f.propellant, condition: f.condition }, { x, y, altitude, landerFuel, propellant, condition });
  Object.assign(f, marsLaunchFields());
  assert.ok(!marsDroning(f));
  hold(f, 1, 'W');
  assert.equal(f.elapsed, delivered.elapsed);
  flyMarsFlight(f, { forward: 1 }, STEP);
  assert.ok(f.altitude > 0);
});

function onSeam() {
  return { ...start(), droneX: 45, droneY: 82, droneAltitude: terrainHeight(45, 82) + 4 };
}

test('hover stabilizes against wind, leaving the seam breaks the scan, and partial docking cannot deliver', () => {
  const f = onSeam();
  hold(f, 1, 'Space');
  near(f.droneScan, 1);
  hold(f, 3);
  assert.equal(droneTarget(f).distance, 0);
  hold(f, 1.4, 'W');
  hold(f, 5, 'Space');
  assert.equal(f.droneScan, 0);
  assert.equal(f.stage, 'droneOut');
  const back = { ...start(-7, 0), stage: 'droneBack', sampleSealed: true, coreDepth: CORE_DEPTH, droneScan: SCAN_TIME };
  hold(back, 1, 'Space');
  hold(back, 2, 'D');
  hold(back, 3, 'Space');
  assert.equal(back.handoff, 0);
  assert.ok(!back.sampleDelivered);
  const bad = { ...back, droneX: back.x, droneY: back.y, coreDepth: 5 };
  hold(bad, 3, 'Space');
  assert.ok(!bad.sampleDelivered);
});

test('thermal cutout latches until the pilot releases Space, without losing the hole', () => {
  const f = { ...onSeam(), stage: 'droneLand', droneScan: SCAN_TIME };
  hold(f, 3, 'Space');
  const { elapsed, missionTime } = f;
  hold(f, 4, 'Space');
  near(f.elapsed, elapsed + 4);
  near(f.missionTime, missionTime + 120);
  assert.ok(f.drillLocked && !f.drilling && !f.sampleSealed);
  assert.match(marsDroneReport(f), /Release Space/);
  assert.ok(marsDroneInstruments(f).warning);
  const depth = f.coreDepth;
  hold(f, 5, 'Space');
  assert.equal(f.drillHeat, 100);
  hold(f, 1);
  hold(f, 1, 'Space');
  assert.equal(f.coreDepth, depth);
  hold(f, 0.5);
  assert.ok(!f.drillLocked && f.drillHeat <= 25);
  hold(f, 0.5, 'Space');
  assert.ok(f.coreDepth > depth && f.drilling);
});

test('throttle, repeatable gusts, terrain clearance and recovery at the range limit', () => {
  const fast = start(), replay = { ...fast }, slow = { ...fast };
  for (const f of [fast, replay]) hold(f, 4, { up: 1, forward: 1 });
  hold(slow, 4, { up: 1, forward: -1 });
  assert.deepEqual(fast, replay);
  assert.ok(fast.droneY > slow.droneY + 25 && fast.droneX !== fast.x);
  assert.ok(fast.droneThrottle > slow.droneThrottle);
  hold(fast, 1);
  near(droneClearance(fast), 4);
  near(fast.missionTime - slow.missionTime, 1);
  hold(fast, 15, 'D');
  assert.ok(Math.hypot(fast.droneX, fast.droneY) <= 116.001);
  hold(fast, 2, 'A');
  assert.ok(Math.hypot(fast.droneX, fast.droneY) < 110);
  assert.ok(droneClearance(fast) >= 2.5);
});

test('direction cues guide off-center landings both ways using one touch at a time', () => {
  for (const [x, y] of [[-8, 0], [8, 0], [0, -8], [0, 8]]) {
    const f = start(x, y);
    for (let i = 0; i < 210 && !f.sampleDelivered; i++) {
      const { message } = marsDroneInstruments(f);
      const key = message.match(/Hold (Space|[WASD])\b/)?.[1];
      if (f.stage === 'droneLand') flyMarsDrone(f, keys.Space, 0);
      if (f.stage === 'droneDrill') {
        hold(f, 1, 'Space');
        hold(f, 0.7);
      } else hold(f, 0.3, key);
    }
    assert.ok(f.sampleDelivered, JSON.stringify(f));
  }
});
