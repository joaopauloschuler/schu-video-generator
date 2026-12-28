import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, starter, newBlueprint } from './yard-blueprint.mjs';
import {
  analyze, createFlight, stepFlight, inspectFlight, restoreFlight, setLoads, STEP,
  startEVA, evaDistance, board, repair, stage, impact, worldPoint, pointVelocity,
} from './yard-flight.mjs';

const near = (n, expected, epsilon = 1e-7) => assert.ok(Math.abs(n - expected) <= epsilon, `${n} != ${expected}`);
const fly = (f, seconds, controls) => {
  for (let i = 0; i < Math.round(seconds / STEP); i++) stepFlight(f, controls);
};
const add = (bp,type,at,options) => edit(bp, { op: 'add', type, at, ...options });
const idOf = (f,type) => f.blueprint.parts.find(p => p.type === type).id;
const engineering = { mode: 'engineering' };

test('engineering launches the four presets, checks hardware and budget, creative allows experiments', () => {
  for (const key of ['tug','explorer','carrier','station']) {
    const f = createFlight(starter(key), { ...engineering, environment: key === 'explorer' ? 'air' : 'orbit' });
    const r = inspectFlight(f);
    assert.equal(r.canLaunch, true);
    assert.ok(r.coolingKW >= r.heatKW && r.outputKW > r.powerKW);
    assert.ok(r.cost > 0 && r.inertia.every(n => n > 0));
    if (key !== 'station') {
      assert.ok(r.acceleration > 0 && r.deltaV > 0);
      near(Math.hypot(...r.torqueNm), 0);
    }
  }
  const bp = add(newBlueprint(), 'chemical', [0,0,1]);
  assert.throws(() => createFlight(bp, engineering), /methalox/);
  assert.throws(() => createFlight(starter(), { ...engineering, budget: 42 }), /credits/);
  const f = createFlight(bp);
  stepFlight(f, { throttle: 1 });
  assert.ok(inspectFlight(f).warnings.length && !f.velocity[2]);
  assert.ok(f.batteryKWh < 8);
});

test('full tug burn agrees with the rocket equation and fuel exhaustion shuts the engine down', () => {
  const f = createFlight(starter());
  const r = inspectFlight(f);
  const ve = 368 * 9.80665;
  near(r.deltaV, ve * Math.log(r.massKg / (r.massKg - 2600)));
  near(r.burnS, 2600 * ve / 220000);
  fly(f, 0.5, { throttle: 1 });
  const lighter = inspectFlight(f);
  near(lighter.massKg, r.massKg - 110000 / ve);
  near(-f.velocity[2], r.deltaV - lighter.deltaV, 0.002);
  near(Math.hypot(...f.omega), 0);
  assert.notEqual(lighter.com[2], r.com[2]);
  assert.equal(lighter.propellant.mono, r.propellant.mono);
  f.fuelKg[idOf(f, 'tank')] = 0.001;
  stepFlight(f, { throttle: 1 });
  assert.ok(f.readings.thrustN < 500);
  stepFlight(f, { throttle: 1 });
  assert.equal(f.readings.thrustN, 0);
});

test('translation, control wheels, drift braking and port frame use metres and body axes', () => {
  const f = createFlight(starter(), { position: [0,0,23] });
  assert.deepEqual(worldPoint(f, [0,0,-3]), [0,0,20]);
  fly(f, 0.5, { right: 1, up: 1, forward: 1 });
  assert.ok(f.velocity[0] > 0 && f.velocity[1] > 0 && f.velocity[2] < 0);
  near(Math.hypot(...f.omega), 0);
  assert.ok(inspectFlight(f).propellant.mono < 31.25);
  fly(f, 0.6, { brake: true });
  assert.deepEqual(f.velocity, [0,0,0]);
  fly(f, 0.5, { yaw: 1 });
  assert.ok(worldPoint(f, [0,0,-3])[0] > f.position[0]);
  assert.ok(pointVelocity(f, [0,0,-3])[0] > 0);
  fly(f, 2, { align: [0,0,0,1] });
  near(f.quaternion[3], 1, 0.0002);
});

test('shifted payload creates torque, rotated engine changes force and supports mixed fuels', () => {
  const f = createFlight(starter());
  const r = inspectFlight(f);
  setLoads(f, [{ id: f.blueprint.root, massKg: 2000, at: [4,0,0] }]);
  const loaded = inspectFlight(f);
  assert.ok(loaded.acceleration < r.acceleration && loaded.inertia[1] > r.inertia[1]);
  assert.ok(loaded.com[0] > 0 && loaded.torqueNm[1] < 0);
  stepFlight(f, { throttle: 1 });
  assert.ok(f.omega[1] < 0);
  const g = createFlight(add(add(starter(), 'hydrogen', [0,1,0]), 'nuclear', [0,2,0], { rotation: [0,90,0] }));
  stepFlight(g, { throttle: 1 });
  assert.ok(g.velocity[0] < 0 && g.velocity[2] < 0);
  const fuel = inspectFlight(g).propellant;
  assert.ok(fuel.hydrogen < 210 && fuel.methalox < 2600);
});

test('power priority changes real thrust and cooling, excess heat and joint overload cause damage', () => {
  let bp = add(add(newBlueprint(), 'solar', [1,0,0]), 'cooler', [-1,0,0]);
  bp = add(add(bp, 'xenon', [0,0,1]), 'ion', [0,0,2]);
  const drive = createFlight(bp, { priority: 'drive' }), cooling = createFlight(bp, { priority: 'cooling' });
  for (const f of [drive,cooling]) {
    f.batteryKWh = 0;
    f.heat = 1.1;
    stepFlight(f, { throttle: 1 });
    assert.ok(Object.values(f.health).some(h => h < 1));
  }
  assert.ok(drive.readings.thrustN > cooling.readings.thrustN);
  assert.ok(drive.readings.coolingKW < cooling.readings.coolingKW);
  const weak = add(add(add(newBlueprint(), 'tank', [0,0,1]), 'solar', [0,0,2]), 'booster', [0,0,3]);
  assert.throws(() => createFlight(weak, engineering), /Reinforce/);
  const f = createFlight(weak);
  stepFlight(f, { throttle: 1 });
  assert.ok(f.health[idOf(f, 'solar')] < 1);
});

test('staging drops dependent parts, preserves the source, and protects mounted loads', () => {
  const bp = starter('carrier');
  const f = createFlight(bp);
  const mount = idOf(f,'decoupler');
  setLoads(f, [{ id: mount, massKg: 50, at: [4,0,10] }]);
  assert.throws(() => stage(f), /Undock/);
  setLoads(f, []);
  const before = inspectFlight(f);
  const dropped = stage(f);
  const after = inspectFlight(f);
  assert.equal(dropped.length, 6);
  assert.equal(after.stage, 0);
  assert.ok(bp.parts.length > f.blueprint.parts.length);
  assert.ok(after.massKg < before.massKg && after.thrustN < before.thrustN);
  assert.throws(() => stage(f), /No detachable/);
  const tug = starter();
  const g = createFlight(edit(tug, { op: 'stage', stage: 2, id: tug.parts.find(p => p.type === 'tank').id }));
  assert.ok(stage(g).some(p => p.type === 'chemical'));
});

test('damage affects the selected system, EVA must reach it, a winch brings the pilot home', () => {
  const f = createFlight(starter());
  const engine = idOf(f, 'chemical');
  impact(f, engine, 6);
  assert.ok(inspectFlight(f).thrustN < 220000);
  impact(f, engine, 12);
  assert.equal(inspectFlight(f).thrustN, 0);
  startEVA(f);
  assert.throws(() => stage(f), /Board/);
  assert.throws(() => repair(f, engine), /Move/);
  fly(f, 1.15, { forward: -1, throttle: 1 });
  assert.ok(evaDistance(f, engine) < 2);
  assert.throws(() => board(f), /closer/);
  assert.equal(repair(f, engine), 'Replaced');
  assert.equal(inspectFlight(f).thrustN, 220000);
  fly(f, 4, { right: 1 });
  near(evaDistance(f), f.eva.tetherM);
  impact(f, f.blueprint.root, 15);
  fly(f, 2, { reel: true });
  assert.equal(f.eva, null);
  startEVA(f);
  assert.equal(repair(f, f.blueprint.root), 'Replaced');
  board(f);
});

test('losing a full tank shifts the mass centre without kicking a spinning hull', () => {
  const f = createFlight(starter(), { omega: [0,1,0], velocity: [2,0,0] });
  const before = pointVelocity(f, [0,0,-3]);
  const tank = idOf(f, 'tank');
  impact(f, tank, 20);
  assert.equal(f.fuelKg[tank], 0);
  near(pointVelocity(f, [0,0,-3])[0], before[0]);
  assert.equal(restoreFlight(f).fuelKg[tank], 0);
});

test('a snapshot resumes deterministically including an EVA and rejects invalid masses', () => {
  const f = createFlight(starter(), engineering);
  fly(f, 0.3, { pitch: 1, throttle: 0.1 });
  startEVA(f);
  fly(f, 0.3, { up: 1 });
  const raw = JSON.parse(JSON.stringify(f));
  const copy = restoreFlight(raw);
  for (const state of [f,copy]) fly(state, 0.3, { reel: true });
  assert.deepEqual(copy, f);
  assert.throws(() => restoreFlight({ ...raw, result: 'Landed' }), /Invalid/);
  assert.throws(() => restoreFlight({ ...raw, velocity: null }), /Incomplete/);
  const health = { ...raw.health, [idOf(f,'tank')]: 0 };
  assert.throws(() => restoreFlight({ ...raw, health }), /Invalid/);
  raw.fuelKg[idOf(f,'tank')] = -1;
  assert.throws(() => restoreFlight(raw), /Invalid/);
});

test('opening a large parachute slows a light probe without reversing its course', () => {
  const bp = add(newBlueprint('Probe', 'computer'), 'parachute', [0,1,0], { scale: 1.25 });
  const f = createFlight(bp, { environment: 'air', velocity: [0,-160,0] });
  f.chute = true;
  stepFlight(f);
  assert.ok(f.velocity[1] < 0 && f.velocity[1] > -100);
  assert.ok(f.health[idOf(f, 'parachute')] < 1);
});

test('air trial produces wing lift and drag, burns jet fuel only in air and resolves touchdown', () => {
  const bp = starter('explorer');
  const air = createFlight(bp, { environment: 'air' });
  const orbit = createFlight(bp);
  for (const f of [air,orbit]) fly(f, 2, { throttle: 0.07 });
  assert.ok(air.readings.liftN > 50000 && air.readings.dragN > 10000);
  assert.equal(orbit.readings.liftN, 0);
  assert.ok(inspectFlight(air).propellant.kerosene < inspectFlight(orbit).propellant.kerosene);
  near(air.position[1], 1200, 15);
  assert.throws(() => startEVA(air), /orbit/);
  for (const sink of [1,20]) {
    const f = createFlight(bp, { environment: 'air', position: [0,1.46,0], velocity: [0,-sink,-96] });
    fly(f, 0.05);
    assert.equal(f.result, sink === 1 ? 'Landed' : 'Crashed');
    assert.equal(Object.values(f.health).some(h => h < 1), sink === 20);
  }
});
