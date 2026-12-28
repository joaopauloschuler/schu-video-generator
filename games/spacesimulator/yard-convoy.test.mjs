import assert from 'node:assert/strict';
import test from 'node:test';
import { starter } from './yard-blueprint.mjs';
import { createFleet } from './yard-fleet.mjs';
import { STEP, stage } from './yard-flight.mjs';
import { approachPilot, convoy, destinations, incoming, quickStart } from './yard-convoy.mjs';
import { portDirection } from './yard-approach.mjs';

function memory() {
  let data = null;
  return () => ({ getItem:() => data, setItem:(key,text) => { data=text; } });
}

function deck() {
  return {
    cut() { this.cutoff=true; }, pause() { this.paused=true; },
    notice(message) { this.message=message; }, setView() {}, showContext() { this.panel=true; },
    select(id) { this.partId=id; },
  };
}

test('station quick start renders the host during approach and once docked', () => {
  const storage = memory(), fleet = createFleet(storage), s = deck();
  const ship = quickStart(fleet,'station','engineering');
  const host = fleet.get(ship.target.targetId);
  const pair = convoy(fleet,ship);
  assert.deepEqual(pair.nearby(),[host]);
  assert.equal(incoming(fleet,host),ship);
  assert.equal(fleet.guidance(ship.id).rangeM,12);
  assert.deepEqual(fleet.ports(host.id).map(portDirection),['Fwd','Back']);
  pair.assist(true);
  for (let i=0; i<15/STEP && !s.paused; i++) pair.step(s,{});
  assert.ok(s.cutoff && s.paused && s.panel);
  assert.equal(ship.mount.kind,'dock');
  assert.equal(pair.assisted,false);
  assert.deepEqual(pair.nearby(),[host]);
  assert.deepEqual(convoy(fleet,host).nearby(),[ship]);
  const restored = createFleet(storage);
  assert.equal(restored.join(ship.id).flight.blueprint.parts.length,40);
});

test('manual input overrides guidance, and a missed capture saves damage and stops thrust', () => {
  const storage = memory(), fleet = createFleet(storage), s = deck();
  const ship = quickStart(fleet,'station','creative');
  const pair = convoy(fleet,ship);
  pair.assist(true);
  pair.step(s,{forward:1});
  assert.equal(pair.assisted,false);
  assert.ok(fleet.guidance(ship.id).closingMps>0);
  for (let i=0; i<4/STEP && !s.paused; i++) pair.step(s,{throttle:.12});
  assert.ok(s.cutoff && s.paused && s.panel);
  assert.match(s.message,/Impact/);
  assert.ok(createFleet(storage).get(ship.id).flight.health[s.partId]<1);
});

test('cargo stays hidden through staging and deploys alongside a moving carrier', () => {
  const storage = memory(), fleet = createFleet(storage), s = deck();
  const host = quickStart(fleet,'carrier','engineering');
  const group = convoy(fleet,host);
  const [tug] = fleet.children(host.id);
  assert.deepEqual(group.nearby(),[]);
  assert.equal(tug.flight.mode,'engineering');
  stage(host.flight);
  group.checkpoint();
  assert.deepEqual(createFleet(storage).get(host.id).flight.blueprint,host.flight.blueprint);
  const pair = convoy(fleet,fleet.release(tug.id),host);
  pair.step(s,{});
  assert.deepEqual(pair.nearby(),[host]);
  assert.equal(host.flight.elapsed,tug.flight.elapsed);
  assert.ok(tug.flight.position[1]>host.flight.position[1]);
});

test('the rendezvous picker protects active encounters and excludes atmospheric ships', () => {
  const fleet = createFleet(memory());
  const tug = quickStart(fleet,'station','creative');
  const host = fleet.get(tug.target.targetId);
  const extra = fleet.launch(starter('tug'));
  fleet.launch(starter('explorer'),{ environment:'air' });
  assert.deepEqual(destinations(fleet,extra),[]);
  fleet.cancel(tug.id);
  assert.deepEqual(destinations(fleet,extra),[host,tug]);
});

test('rendezvous stays local and a rejected target leaves the approach and cargo in place', () => {
  const storage = memory(), fleet = createFleet(storage);
  const carrier = quickStart(fleet,'carrier','creative');
  const station = fleet.launch(starter('station'));
  const distant = fleet.launch(starter('station'),{ location:'Lunar orbit' });
  assert.deepEqual(destinations(fleet,carrier),[station]);
  fleet.rendezvous(carrier.id,station.id);
  const before = structuredClone(fleet.list);
  assert.throws(() => fleet.rendezvous(carrier.id,distant.id), /same location/);
  assert.deepEqual(fleet.list,before);
  assert.deepEqual(createFleet(storage).list,before);
});

test('an active approach reserves both assemblies, including a docked carrier and its cargo', () => {
  const fleet = createFleet(memory());
  const carrier = quickStart(fleet,'carrier','creative');
  const [cargo] = fleet.children(carrier.id);
  const station = fleet.launch(starter('station'));
  fleet.rendezvous(carrier.id,station.id,{ rangeM:.1 });
  assert.equal(approachPilot(fleet,cargo),carrier);
  assert.equal(fleet.step(carrier.id).type,'docked');
  assert.equal(approachPilot(fleet,cargo),undefined);
  const visitor = fleet.launch(starter('tug'));
  fleet.rendezvous(visitor.id,station.id);
  for (const ship of [station,carrier,cargo,visitor]) assert.equal(approachPilot(fleet,ship),visitor);
  fleet.cancel(visitor.id);
  assert.equal(approachPilot(fleet,carrier),undefined);
});

test('quick start leaves no stray vessel if only one berth remains', () => {
  const fleet = createFleet(memory()), bp = starter('tug');
  for (let i=0; i<31; i++) fleet.launch(bp);
  const before = fleet.list;
  for (const kind of ['carrier','station']) {
    assert.throws(() => quickStart(fleet,kind,'creative'),/Retire/);
    assert.deepEqual(fleet.list,before);
  }
});
