import { promptedCommand } from './journey-controls.test-helper.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { boreFields, europaWinchFields, meltIce, validIcePath, winchVial } from './europa-bore.mjs';
import {
  BERTH, BORE, CAVE_DEPTH, CAVE_END, CAVE_LANES, CAVE_START, CHIMNEYS, PING_RANGE, SUB_RADIUS, VENT,
  caveSection, oceanContact, oceanSeed, seabedDepth, sonarMapped, sonarPulses, subPosition, subTether,
} from './europa-ocean.mjs';
import {
  CRUSH_DEPTH, EUROPA_SUB_STAGES, SAMPLE_SECONDS, armTarget, europaDiving, europaSubFields, europaSubTap,
  flyEuropaSub, safeEuropaSub, subEcho, subPressure, subTarget, subVialDelivered,
} from './europa-sub.mjs';
import { europaSubHelp, europaSubInstruments, europaSubLabels, europaSubReport } from './europa-sub-guidance.mjs';
import { diveToVent, pilotEuropaSub } from './europa-sub.test-helper.mjs';

const STEP = 1 / 120;
const keys = { A: { right: -1 }, D: { right: 1 }, W: { up: 1 }, S: { up: -1 },
  Q: { forward: -1 }, E: { forward: 1 }, ' ': { brake: true } };
const json = value => JSON.parse(JSON.stringify(value));

function start() {
  const f = { ...boreFields(), x: -0.5, y: 1.7, altitude: 0, propellant: 5042, landerFuel: 1700,
    elapsed: 192, missionTime: 123000000, result: null };
  for (const [seconds, key] of [[6, 'D'], [6.5, 'A'], [7, 'D'], [7, 'A']]) {
    meltIce(f, keys[key], seconds);
    meltIce(f, {}, 2);
  }
  assert.equal(meltIce(f, keys.E, 4), 'dive');
  assert.ok(validIcePath(f.icePath));
  return Object.assign(f, europaSubFields(f));
}

function pilot(f, handoff = () => {}) {
  return (ms, key) => {
    const stage = f.stage;
    const tap = key === ' ' && europaSubTap(f, 'Space');
    if (tap) flyEuropaSub(f, keys[key], 0);
    for (let i = 0; i < Math.round(0.12 * ms); i++) {
      const previous = f.stage;
      const event = flyEuropaSub(f, !tap && stage === f.stage ? keys[key] ?? {} : {}, STEP);
      if (f.stage !== previous || event) handoff(event);
      if (event || f.result) break;
    }
  };
}

function check(f) {
  assert.ok(safeEuropaSub(json(f)), JSON.stringify(f));
  assert.ok(!safeEuropaSub({ ...f, subVx: 1 }));
  assert.ok(!safeEuropaSub({ ...f, subSeed: f.subSeed + 1 }));
  assert.ok(Object.values(f).every(value => value === null || typeof value !== 'object'));
  if (!europaDiving(f)) return;
  assert.equal(europaSubTap(f, 'Space'), f.stage !== 'subArm');
  assert.equal(europaSubTap(f, 'KeyW'), false);
  assert.ok(europaSubHelp(f) && europaSubReport(f) && europaSubLabels(f).Space);
  const { metrics, message } = europaSubInstruments(f);
  assert.ok(message);
  assert.equal(metrics.length, 4);
  assert.doesNotMatch(JSON.stringify(metrics), /undefined|NaN|null/);
}

test('pilot a real bore to the vent and back, preserving cargo evidence after winching', () => {
  const f = start(), initial = { ...f }, stages = [f.stage];
  check(f);
  pilotEuropaSub(pilot(f, event => {
    if (event) {
      assert.equal(event, 'delivered');
      assert.ok(subVialDelivered(f));
      assert.deepEqual(subPosition(f), BORE);
      const frozen = { ...f };
      flyEuropaSub(f, keys.W, STEP);
      assert.deepEqual(f, frozen);
      Object.assign(f, europaWinchFields());
    } else {
      stages.push(f.stage);
      assert.deepEqual(subPosition(f), BERTH);
      assert.ok(!safeEuropaSub({ ...f, subCharge: 3 }));
      assert.ok(!safeEuropaSub({ ...f, subSealed: !f.subSealed }));
    }
    check(f);
  }));
  assert.deepEqual(stages, EUROPA_SUB_STAGES);
  assert.equal(f.stage, 'iceWinch');
  assert.ok(f.subEchoSeen && f.subMapped && f.subCharge > 55 && f.subCharge < 75);
  assert.ok(Math.abs((f.elapsed - initial.elapsed) - (f.missionTime - initial.missionTime)) < 0.001);
  for (const name of Object.keys(initial)) {
    if (!name.startsWith('sub') && !['elapsed', 'missionTime', 'vialAttached', 'stage'].includes(name)) {
      assert.equal(f[name], initial[name], name);
    }
  }
  winchVial(f, keys.Q, 40);
  assert.ok(f.vialRecovered);
  for (const stage of ['europaLift', 'europaOrbit', 'europaDock', 'escapeBelt', 'entry']) {
    f.stage = stage;
    f.homebound = ['escapeBelt', 'entry'].includes(stage);
    check(f);
    for (const bad of [{ subDelivered: false }, { subSealed: false }, { subX: 1 }, { subPings: '0,0,4' },
      { subSample: SAMPLE_SECONDS - 0.1 }, { subMapped: false }, { subPings: 'NaN' }, { subPulse: 5 }]) {
      assert.ok(!safeEuropaSub({ ...f, ...bad }));
    }
  }
});

test('one finger can follow the live prompts through each change of controls', () => {
  for (const ms of [300, 500, 700]) {
    const f = start(), hold = pilot(f);
    for (let i = 0; i < 260 && !f.subDelivered && !f.result; i++) {
      const { message } = europaSubInstruments(f);
      const key = promptedCommand(f, message.match(/^(?:Tap|Hold) (\w+)/)?.[1]);
      if (key) assert.ok(europaSubLabels(f)[key === ' ' ? 'Space' : 'Key' + key]);
      hold(ms, key);
    }
    assert.ok(subVialDelivered(f), JSON.stringify(f));
  }
});

test('guidance clears the entire hull before turning out of a side passage', () => {
  for (const lane of CAVE_LANES.filter(x => x !== 0)) {
    for (const back of [false, true]) {
      const direction = back ? -1 : 1, cliff = back ? CAVE_START : CAVE_END;
      const f = { ...start(), subMapped: true, subPings: '0,40,53', subSealed: back,
        stage: back ? 'subBack' : 'subDive', subLane: back ? 0 : lane, subTime: 30,
        subX: lane, subY: cliff + direction * SUB_RADIUS / 2, subDepth: CAVE_DEPTH };
      assert.equal(subTarget(f).x, lane);
      assert.match(europaSubInstruments(f).message, back ? /^Hold S / : /^Hold W /);
      pilot(f)(500, back ? 'S' : 'W');
      assert.ok(direction * (f.subY - cliff) > SUB_RADIUS);
      assert.equal(subTarget(f).x, 0);
    }
  }
});

test('each seeded passage is open end to end, with walls, roofs, floors, mountains and chimneys', () => {
  const fixed = start().subSeed;
  assert.notDeepEqual(caveSection(fixed, 0, 40), caveSection(oceanSeed('D'), 0, 40));
  for (const seed of [fixed, 0, 1, 42, 10067, 65520]) {
    for (const lane of CAVE_LANES) {
      for (let y = CAVE_START; y <= CAVE_END; y += 0.5) {
        const { x, depth, rx, rd } = caveSection(seed, lane, y);
        assert.equal(oceanContact(seed, lane, y, CAVE_DEPTH), '');
        assert.equal(oceanContact(seed, x + rx, y, depth), 'Rock');
        assert.equal(oceanContact(seed, x, y, depth + rd), 'Rock');
        assert.equal(oceanContact(seed, x, y, depth - rd), 'Rock');
      }
    }
    const ridge = Array.from({ length: 150 }, (_, x) => seabedDepth(seed, x, 0));
    assert.ok(Math.max(...ridge) - Math.min(...ridge) > 25);
    for (const { x, y, depth } of CHIMNEYS) {
      assert.equal(oceanContact(seed, x, y, depth), 'Chimney');
      assert.ok(seabedDepth(seed, x, y) > depth);
    }
  }
});

test('ping coverage grows in three dimensions, keeps old soundings and reveals a closing echo', () => {
  const f = start(), hold = pilot(f);
  hold(5000);
  assert.equal(f.subCharge, 100);
  assert.deepEqual(sonarPulses(f), []);
  hold(0, ' ');
  hold(500);
  const frame = { ...f };
  const [wave] = sonarPulses(f);
  assert.ok(wave.radius > 0 && wave.radius < PING_RANGE);
  assert.equal(subEcho(f), null);
  hold(0, ' ');
  assert.deepEqual(f, frame);
  hold(500);
  const echo = subEcho(f);
  assert.ok(echo && echo.distance > 20);
  hold(1500);
  assert.ok(subEcho(f).distance < echo.distance);
  const bed = seabedDepth(f.subSeed, 0, 0);
  assert.ok(!sonarMapped(sonarPulses(frame), 0, 0, bed));
  assert.ok(sonarMapped(sonarPulses(f), 0, 0, bed));
  assert.ok(!sonarMapped(sonarPulses(f), VENT.x, VENT.y, VENT.depth));
  hold(9600, 'Q');
  hold(6000, 'W');
  hold(0, ' ');
  hold(550);
  const replay = json(f);
  for (const state of [f, replay]) {
    pilot(state)(4500, 'W');
    assert.ok(state.subMapped && sonarMapped(sonarPulses(state), 0, 0, bed));
  }
  assert.deepEqual(f, replay);
  assert.equal(sonarPulses(frame).length, 1);
});

test('ballast and cross-current produce drift, release holds depth, collisions stop penetration', () => {
  const f = start(), hold = pilot(f);
  hold(500, 'Q');
  assert.ok(f.subSink > 0 && f.subBallast > 0 && f.subX !== 0);
  const depth = f.subDepth;
  hold(1000);
  assert.ok(f.subDepth > depth && f.subBallast === 0);
  const stopped = subPosition(f);
  hold(2000);
  assert.deepEqual(subPosition(f), stopped);
  hold(7000, 'W');
  assert.equal(f.subContact, 'Rock');
  assert.ok(f.subY <= CAVE_START - SUB_RADIUS && f.subCharge < 93);
  hold(2000, 'S');
  assert.ok(!f.subContact && f.subY < 20);
  hold(3000, 'E');
  assert.equal(f.subContact, 'Ice');
  assert.ok(f.subDepth >= SUB_RADIUS);
});

test('pressure, charge and link failures are distinct and a prompt turn saves the cable', () => {
  const crushed = start(), empty = { ...crushed, subCharge: 1 };
  pilot(crushed)(20000, 'Q');
  assert.equal(crushed.result, 'Pressure hull crushed');
  assert.ok(subPressure(crushed.subDepth) >= subPressure(CRUSH_DEPTH));
  pilot(empty)(0, ' ');
  assert.equal(empty.result, 'Sub battery empty');
  const f = start(), hold = pilot(f);
  hold(30000, 'S');
  assert.ok(subTether(f).taut && f.subStrain > 0 && europaSubInstruments(f).warning);
  const lost = { ...f };
  pilot(lost)(5500);
  assert.equal(lost.result, 'Tether severed');
  hold(4000, 'W');
  assert.ok(!f.result && !subTether(f).taut && !f.subStrain);
  for (const failure of [crushed, empty, lost]) assert.ok(europaSubHelp(failure) && !safeEuropaSub(failure));
});

test('manual sampling needs all three axes and a complete fill, followed by docking at the bore', () => {
  const f = start(), hold = pilot(f);
  diveToVent(hold);
  assert.equal(f.stage, 'subArm');
  hold(3000, ' ');
  hold(2800, 'W');
  hold(1400, 'D');
  hold(3000, ' ');
  assert.equal(f.subSample, 0);
  hold(1400, 'Q');
  assert.ok(armTarget(f).inside);
  hold(1500, ' ');
  assert.ok(f.subSample > 0 && !f.subSealed && !safeEuropaSub(f));
  hold(1000, 'A');
  assert.equal(f.subSample, 0);
  hold(1000, 'D');
  hold(2600, ' ');
  assert.ok(f.subSealed && !subTarget(f).ready);
  hold(0, ' ');
  assert.ok(!f.subDelivered && !f.subCoupling);
  const fake = { ...start(), stage: 'subBack', subSealed: true };
  pilot(fake)(2000, ' ');
  assert.ok(!fake.subDelivered);
});
