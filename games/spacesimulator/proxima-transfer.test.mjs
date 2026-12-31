import test from 'node:test';
import assert from 'node:assert/strict';
import { YEAR, GAMMA, PROXIMA_LY, PUSH_YEARS, arrivalYears, coastYears, crossingMotion, starShift } from './proxima-motion.mjs';
import {
  PROXIMA_TRANSFER_STAGES, flyProximaTransfer, proximaTransferFields, proximaTransferPlan,
  proximaTransferTap, proximaTransferring, safeProximaTransfer,
} from './proxima-transfer.mjs';
import { proximaTransferHelp, proximaTransferInstruments, proximaTransferLabels } from './proxima-transfer-guidance.mjs';
import { crossToProxima } from './proxima-transfer.test-helper.mjs';

const start = () => ({ ...proximaTransferFields(), result: null, elapsed: 113, missionTime: 1678.5 });
const press = (f, dt, controls = {}) => flyProximaTransfer(f, controls, dt);
const near = (a, b, tol = 1e-8) => assert.ok(Math.abs(a - b) < tol, a + ' vs ' + b);
const copy = f => JSON.parse(JSON.stringify(f));

function journey() {
  const f = start(), stages = new Map([[f.stage, copy(f)]]);
  function run(keys, dt) {
    const previous = f.stage;
    const event = press(f, dt, {
      right: keys.includes('D') - keys.includes('A'), up: keys.includes('W') - keys.includes('S'),
      forward: keys.includes('E') - keys.includes('Q'), brake: keys.includes(' '),
    });
    assert.equal(f.result, null);
    if (event) {
      assert.equal(event, 'arrival');
      assert.equal(press(f, 1), undefined);
      f.stage = 'local';
    }
    if (previous !== f.stage) stages.set(f.stage, copy(f));
  }
  crossToProxima((ms, keys = '') => {
    const code = keys === ' ' ? 'Space' : 'Key' + keys;
    if (keys) assert.ok(Object.hasOwn(proximaTransferLabels(f), code), code + ' in ' + f.stage);
    const startStage = f.stage;
    if (keys && proximaTransferTap(f, code)) run(keys, 0);
    for (let i = 0; i < Math.round(ms * 0.12); i++) run(f.stage === startStage ? keys : '', 1 / 120);
  });
  return stages;
}

test('fly each module, sail, dust, tether, repair and brake with physical holds and taps', () => {
  const stages = journey();
  assert.deepEqual([...stages.keys()], [...PROXIMA_TRANSFER_STAGES, 'local']);
  for (const [stage, f] of stages) {
    assert.ok(safeProximaTransfer(f), stage);
    assert.ok(!safeProximaTransfer({ ...f, shipYears: f.shipYears + 0.01 }));
    assert.ok(!safeProximaTransfer({ ...f, trimY: f.trimY + 0.1 }));
    assert.ok(!safeProximaTransfer({ ...f, missionTime: 0 }));
    assert.equal(proximaTransferring(f), stage !== 'local');
    if (stage === 'local') continue;
    assert.ok(proximaTransferHelp(f));
    const cue = proximaTransferInstruments(f);
    assert.equal(cue.metrics.length, 4);
    assert.doesNotMatch(JSON.stringify(cue), /NaN|undefined|Infinity/);
  }
  const arrival = stages.get('local');
  assert.equal(arrival.lightYears, PROXIMA_LY);
  assert.equal(arrival.beta, 0);
  assert.ok(arrival.earthYears > arrival.shipYears && arrival.shipYears > 4);
  assert.equal(arrival.missionTime, arrival.crossingEpoch + YEAR * arrival.earthYears);
  assert.equal(arrival.deflector, 100);
  for (const [key, value] of Object.entries({ beta: 0.01, lightYears: 4.1, patched: false,
    brakeRange: 0.1, evaSeconds: 0, missionTime: arrival.missionTime - 1, deflector: 80 })) {
    assert.ok(!safeProximaTransfer({ ...arrival, [key]: value }), key);
  }
});

test('beam warp crosses Saturn and Neptune before reaching the same cruise state in ten seconds', () => {
  const f = journey().get('proximaBeam');
  for (let i = 1; i <= 200; i++) {
    const { beta, shipYears, earthYears, lightYears } = f;
    const right = i <= 16 || i > 184 ? 1 : i > 84 && i <= 116 ? -1 : 0;
    press(f, .05, { right });
    assert.ok(f.earthYears > earthYears && f.shipYears > shipYears && f.lightYears > lightYears && f.beta > beta);
    if (i === 60 || i === 111) {
      near(proximaTransferPlan(f).sunAU, i === 60 ? 9.6 : 30.1, .2);
      assert.match(proximaTransferInstruments(f).metrics[0][3], /^Sun .* AU$/);
    }
  }
  assert.equal(f.stage, 'proximaCruise');
  assert.equal(f.earthYears, PUSH_YEARS);
  assert.ok(safeProximaTransfer(f));
});

test('solar-frame velocity, proper time, aberration and frequency use the same beta', () => {
  for (const range of [0.75, 0.94]) {
    const end = arrivalYears(range), change = coastYears(PROXIMA_LY - range);
    for (const t of [0.05, PUSH_YEARS, 2.5, change, end - 0.01]) {
      const before = crossingMotion(t - 1e-6, range), after = crossingMotion(t + 1e-6, range);
      const { beta } = crossingMotion(t, range);
      assert.ok(beta > 0 && beta < 1);
      near((after.lightYears - before.lightYears) / 2e-6, beta, 1e-6);
      near((after.shipYears - before.shipYears) / 2e-6, Math.sqrt(1 - beta ** 2), 1e-6);
    }
  }
  near(starShift(0.8, 1).doppler, 3);
  near(starShift(0.8, -1).doppler, 1 / 3);
  near(starShift(0.8, 0).cosine, 0.8);
  near(starShift(0.8, 0).doppler, GAMMA);
  assert.deepEqual(starShift(0, 0.42), { cosine: 0.42, doppler: 1 });
});

test('an unlevel collar collides, and an unsteered sail loses the moving beam', () => {
  const stages = journey(), hab = stages.get('proximaHab'), beam = stages.get('proximaBeam');
  press(hab, 1.8, { right: -1 });
  press(hab, 1.4, { up: -1 });
  press(hab, 2, { brake: true });
  assert.equal(hab.result, 'Module collision');
  press(beam, 40);
  assert.ok(safeProximaTransfer(beam));
  press(beam, 0.1, { right: 1 });
  press(beam, 10);
  assert.equal(beam.result, 'Laser lock lost');
});

test('a late shield correction prevents a hit, while three exposed bands breach the deflector', () => {
  const stages = journey(), f = stages.get('proximaCruise');
  press(f, 4.99, { right: -1 });
  const late = copy(f);
  press(late, 0, { right: -1 });
  press(late, 0.01);
  assert.equal(late.deflector, 100);
  press(f, 5.01);
  assert.equal(f.stage, 'proximaEva');
  assert.equal(f.deflector, 8);
  assert.ok(safeProximaTransfer(f));
  const coast = stages.get('proximaCoast');
  coast.deflector = 20;
  assert.ok(safeProximaTransfer(coast));
  press(coast, 5, { right: -1 });
  assert.equal(coast.result, 'Deflector breached');
});

test('the tether arrests outward thrust, and repair and boarding require a stop within reach', () => {
  const stages = journey(), f = stages.get('proximaEva');
  press(f, 5, { right: 1 });
  const p = proximaTransferPlan(f);
  near(Math.hypot(f.trimX, f.trimY), p.tether);
  near(p.speed, 0);
  near((f.earthYears - stages.get('proximaReturn').earthYears) * YEAR,
    (f.evaSeconds - stages.get('proximaReturn').evaSeconds) * GAMMA, 1e-6);
  press(f, 3, { brake: true });
  assert.ok(!f.patched && !safeProximaTransfer(f));
  press(f, 53);
  assert.equal(f.result, 'EVA timeout');
  const back = stages.get('proximaReturn');
  press(back, 0, { brake: true });
  assert.equal(back.stage, 'proximaReturn');
});

test('early brake taps are ignored, missing the window fails and burn timing changes the clocks', () => {
  const f = journey().get('proximaBrake');
  press(f, 30);
  assert.ok(safeProximaTransfer(f));
  press(f, 0, { brake: true });
  press(f, 2);
  press(f, 0, { brake: true });
  assert.equal(f.brakeRange, 0);
  const early = copy(f), late = copy(f);
  press(f, 7);
  assert.equal(f.result, 'Missed Proxima');
  press(early, 2);
  press(late, 5);
  for (const craft of [early, late]) {
    press(craft, 0, { brake: true });
    press(craft, 3);
    assert.ok(craft.beta > 0 && craft.beta < 0.8);
    const replay = copy(craft);
    assert.equal(press(craft, 3), 'arrival');
    assert.equal(press(replay, 3), 'arrival');
    assert.deepEqual(craft, replay);
    assert.ok(safeProximaTransfer({ ...craft, stage: 'local' }));
  }
  assert.ok(early.brakeRange > late.brakeRange && early.shipYears > late.shipYears);
});

test('following live steering cues in quarter-second holds clears the beam and reaches the leak', () => {
  const stages = journey();
  for (const stage of ['proximaBeam', 'proximaEva']) {
    const f = stages.get(stage);
    for (let i = 0; i < 80 && f.stage === stage && !f.result; i++) {
      const { message } = proximaTransferInstruments(f);
      const key = message.match(/Hold (Space|[RAFD])/)?.[1];
      press(f, 0.25, { right: (key === 'D') - (key === 'A'), up: (key === 'R') - (key === 'F'), brake: key === 'Space' });
    }
    assert.equal(f.result, null);
    assert.equal(f.stage, stage === 'proximaBeam' ? 'proximaCruise' : 'proximaReturn');
  }
});
