import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, starter } from './yard-blueprint.mjs';
import { STEP, inspectFlight, impact, stage, startEVA, worldPoint } from './yard-flight.mjs';
import { createFleet, CAPTURE } from './yard-fleet.mjs';

const near = (actual,expected) => assert.ok(Math.abs(actual-expected) < 1e-7, actual + ' != ' + expected);
const mass = ship => inspectFlight(ship.flight).massKg;
const block = (ship,type) => ship.flight.blueprint.parts.find(p => p.type === type);
function memory() {
  const map = new Map();
  return () => ({ getItem:key => map.get(key) ?? null, setItem:(key,value) => map.set(key,value) });
}
function encounter(rangeM, model = 'tug', storage = memory()) {
  const fleet = createFleet(storage);
  const station = fleet.launch(starter('station'), { location:'Lunar orbit' });
  const ship = fleet.launch(starter(model),{ location:station.location });
  fleet.rendezvous(ship.id,station.id,{ rangeM });
  return { fleet, station, ship, storage };
}

test('independent instances keep names, pose, time, fuel, health and EVA between sessions', () => {
  const storage = memory(), fleet = createFleet(storage), bp = starter();
  const a = fleet.launch(bp), b = fleet.launch(bp);
  assert.notEqual(a.id,b.id);
  assert.notEqual(a.name,b.name);
  fleet.rename(a.id,'  Faraday ');
  assert.throws(() => fleet.rename(a.id,'<invalid>'));
  fleet.step(a.id,{ throttle:1, yaw:1 });
  impact(a.flight,bp.root,4);
  startEVA(a.flight);
  fleet.step(a.id,{ right:1 });
  assert.ok(fleet.save());
  const copy = createFleet(storage);
  assert.equal(copy.get(a.id).name,'Faraday');
  assert.deepEqual(copy.get(a.id).flight,{ ...a.flight, readings:null });
  assert.ok(mass(copy.get(a.id)) < mass(b));
  assert.equal(copy.get(b.id).flight.elapsed,0);
  assert.equal(copy.get(b.id).flight.health[bp.root],1);
  const air = copy.launch(starter('explorer'),{ environment:'air' });
  assert.throws(() => copy.rendezvous(b.id,air.id), /orbital/);
  assert.equal(createFleet(storage).get(air.id).location,'Earth airspace');
});

test('unavailable storage, quota, stale tabs and malformed saves never overwrite a fleet', () => {
  const storage = memory();
  const stale = createFleet(storage), current = createFleet(storage);
  const ship = current.launch(starter());
  stale.launch(starter('station'));
  assert.equal(stale.saved,false);
  assert.equal(createFleet(storage).get(ship.id).name,ship.name);
  const quota = createFleet(() => ({ getItem:() => null, setItem(){ throw new Error('full'); } }));
  quota.launch(starter());
  assert.equal(quota.saved,false);
  assert.equal(quota.list.length,1);
  const offline = createFleet(() => { throw new Error('blocked'); });
  offline.launch(starter());
  assert.equal(offline.save(),false);
  let raw = 'broken';
  const damaged = createFleet(() => ({ getItem:() => raw, setItem:(key,value) => { raw = value; } }));
  damaged.launch(starter());
  assert.equal(raw,'broken');
});

test('refit expands a deployed station, preserving service records and rejecting another design', () => {
  const storage = memory(), fleet = createFleet(storage);
  const bp = edit(starter('station'),{ op:'add', type:'tank', at:[1,0,0] });
  const station = fleet.launch(bp,{ velocity:[1,2,3] });
  const tank = block(station,'tank').id;
  station.flight.fuelKg[tank] = 141;
  station.flight.batteryKWh = 3;
  impact(station.flight,bp.root,8);
  fleet.step(station.id);
  const before = structuredClone(station.flight);
  const expanded = edit(bp,{ op:'add', type:'solar', at:[-1,0,0] });
  assert.throws(() => fleet.refit(station.id,starter()),/editor/);
  fleet.refit(station.id,expanded);
  const f = createFleet(storage).get(station.id).flight;
  assert.deepEqual(f,{ ...before, blueprint:expanded, health:{ ...before.health, [expanded.parts.at(-1).id]:1 }, readings:null });
});

test('RCS assistance docks from the default range, spends fuel, services and undocks with recoil', () => {
  const { fleet, station, ship, storage } = encounter();
  const initial = mass(ship);
  ship.flight.position[0] += 0.9;
  let event;
  for (let i=0; !event && i<20/STEP; i++) event = fleet.step(ship.id,{ autoDock:true });
  assert.equal(event?.type,'docked');
  assert.ok(mass(ship) < initial);
  assert.equal(ship.location,'Lunar orbit');
  assert.deepEqual(worldPoint(ship.flight,[0,0,-3]).map(Math.round), [0,0,-3]);
  assert.equal(fleet.ports(station.id).length,1);
  near(inspectFlight(station.flight).loadKg,mass(ship));
  assert.throws(() => fleet.step(ship.id),/Release/);
  assert.throws(() => fleet.retire(station.id),/Release/);
  const loaded = createFleet(storage);
  const docked = loaded.get(ship.id), host = loaded.get(station.id);
  impact(docked.flight,ship.flight.blueprint.root,7);
  loaded.service(ship.id);
  assert.equal(docked.flight.health[ship.flight.blueprint.root],1);
  near(mass(docked),initial);
  near(inspectFlight(host.flight).loadKg,initial);
  const momentum = mass(host) * host.flight.velocity[2];
  loaded.release(ship.id);
  assert.equal(docked.mount,null);
  assert.equal(host.flight.loads.length,0);
  near(mass(host)*host.flight.velocity[2] + mass(docked)*docked.flight.velocity[2],momentum);
  assert.equal(loaded.step(ship.id),null);
  assert.ok(loaded.guidance(ship.id).closingMps < -CAPTURE.speedMps);
});

test('capture checks lateral and angular error, relative speed and an operational collar', () => {
  const { fleet, station, ship, storage } = encounter(0.1);
  assert.equal(createFleet(storage).guidance(ship.id).canCapture,true);
  const f = ship.flight;
  f.position[0] += .25;
  assert.equal(fleet.guidance(ship.id).canCapture,false);
  f.position[0] -= .25;
  const q = f.quaternion;
  f.quaternion = [0,0,0,1];
  assert.equal(fleet.guidance(ship.id).canCapture,false);
  f.quaternion = q;
  f.velocity = [1,0,0];
  assert.equal(fleet.guidance(ship.id).canCapture,false);
  station.flight.velocity = [1,0,0];
  assert.equal(fleet.guidance(ship.id).canCapture,true);
  impact(f,ship.target.portId,14);
  assert.equal(fleet.guidance(ship.id).canCapture,false);
  assert.throws(() => fleet.rendezvous(ship.id,station.id),/working/);
});

test('swept contact damages both hulls, rebounds and survives a reload', () => {
  const { fleet, station, ship, storage } = encounter(1);
  ship.flight.velocity = [0,0,1400];
  const event = fleet.step(ship.id);
  assert.equal(event.type,'impact');
  near(event.speedMps,1400);
  assert.equal(ship.flight.health[event.partId],0);
  assert.equal(station.flight.health[event.targetPartId],0);
  assert.ok(fleet.guidance(ship.id).closingMps < 0);
  assert.ok(fleet.guidance(ship.id).axialM > 0);
  fleet.save();
  assert.equal(createFleet(storage).guidance(ship.id).working,false);
});

test('commissioned sailplanes keep their selected environment and stowed ones stay in orbit', () => {
  const storage = memory(), fleet = createFleet(storage), bp = starter('albatross');
  const air = fleet.launch(bp,{ environment:'air' });
  const orbit = fleet.launch(bp,{ environment:'orbit' });
  const carrier = fleet.launch(starter('carrier'));
  const cargo = fleet.stow(carrier.id,bp);
  const copy = createFleet(storage);
  assert.equal(copy.get(air.id).flight.environment,'air');
  assert.equal(copy.get(orbit.id).flight.environment,'orbit');
  assert.equal(copy.get(cargo.id).mount.hostId,carrier.id);
  assert.equal(copy.release(cargo.id).flight.environment,'orbit');
});

test('an orbital refit checks sailplane power in vacuum', () => {
  const fleet = createFleet(memory()), bp = starter('albatross');
  const thruster = edit(bp,{ op:'add', type:'rcs', at:[0,1,0] });
  const powered = edit(thruster,{ op:'add', type:'solar', at:[0,2,0] });
  const ship = fleet.launch(powered,{ mode:'engineering', environment:'orbit' });
  assert.throws(() => fleet.refit(ship.id,bp),/idle power/);
});

test('stowed tug adds wet mass once through staging, docking and launch, with no cycles', () => {
  const { fleet, station, ship, storage } = encounter(.1,'carrier');
  const empty = mass(ship), base = mass(station);
  assert.throws(() => fleet.stow(ship.id,starter('carrier')),/cargo bay/);
  const tug = fleet.stow(ship.id,starter());
  near(mass(ship),empty+mass(tug));
  assert.throws(() => fleet.stow(ship.id,starter()),/cargo bay/);
  assert.throws(() => fleet.rendezvous(tug.id,ship.id),/Release/);
  assert.throws(() => fleet.rendezvous(ship.id,ship.id),/another/);
  stage(ship.flight);
  const loaded = mass(ship);
  assert.equal(fleet.step(ship.id).type,'docked');
  near(mass(station),base+loaded);
  const copy = createFleet(storage);
  near(mass(copy.get(station.id)),base+loaded);
  assert.throws(() => copy.release(tug.id),/Release/);
  const welding = createFleet(storage);
  welding.join(ship.id);
  const merged = createFleet(storage);
  assert.equal(merged.get(tug.id).mount.hostId,station.id);
  near(mass(merged.get(station.id)),base+loaded);
  merged.release(tug.id);
  near(mass(merged.get(station.id)),base+loaded-mass(tug));
  copy.release(ship.id);
  const carrier = copy.get(ship.id);
  const momentum = mass(carrier)*carrier.flight.velocity[1];
  const released = copy.release(tug.id);
  near(mass(carrier),loaded-mass(released));
  near(mass(carrier)*carrier.flight.velocity[1]+mass(released)*released.flight.velocity[1],momentum);
  assert.ok(released.flight.position[1] > carrier.flight.position[1] + 1);
  copy.step(tug.id,{ throttle:.2 });
  assert.ok(released.flight.readings.thrustN > 0);
});

test('welding a delivered module keeps its rotated engines, depleted tank, damage and wet mass', () => {
  const { fleet, station, ship, storage } = encounter(.15);
  const count = station.flight.blueprint.parts.length + ship.flight.blueprint.parts.length;
  ship.flight.fuelKg[block(ship,'tank').id] = 50;
  const health = impact(ship.flight,block(ship,'chemical').id,5);
  assert.equal(fleet.step(ship.id).type,'docked');
  const combined = mass(station);
  fleet.join(ship.id);
  const restored = createFleet(storage);
  assert.equal(restored.list.length,1);
  const joined = restored.get(station.id);
  near(mass(joined),combined);
  assert.equal(joined.flight.blueprint.parts.length,count);
  assert.equal(joined.flight.loads.length,0);
  assert.equal(joined.flight.fuelKg[block(joined,'tank').id],50);
  assert.equal(joined.flight.health[block(joined,'chemical').id],health);
  assert.ok(inspectFlight(joined.flight).thrust[2] > 0);
});

test('a visitor stows in the carrier and launches again under the same identity', () => {
  const storage = memory(), fleet = createFleet(storage);
  const carrier = fleet.launch(starter('carrier')), tug = fleet.launch(starter());
  const tank = block(tug,'tank').id;
  tug.flight.fuelKg[tank] = 650;
  const total = mass(carrier)+mass(tug);
  assert.throws(() => fleet.stow(carrier.id,tug.id), /Dock/);
  fleet.rendezvous(tug.id,carrier.id,{ rangeM:.1 });
  fleet.step(tug.id);
  fleet.stow(carrier.id,tug.id);
  assert.equal(fleet.ports(carrier.id).length,1);
  assert.equal(tug.mount.kind,'cargo');
  near(mass(carrier),total);
  const copy = createFleet(storage);
  assert.equal(copy.release(tug.id).flight.fuelKg[tank],650);
  near(mass(copy.get(carrier.id))+mass(copy.get(tug.id)),total);
});

test('fleet restore rejects cyclic mounts and derives loads even with unusual part names', () => {
  let text;
  const storage = () => ({ getItem:() => text ?? null, setItem:(key,value) => { text = value; } });
  const fleet = createFleet(storage);
  const bp = starter('carrier'), carrier = fleet.launch({ ...bp,
    parts:bp.parts.map(p => p.type === 'cargo' ? { ...p, id:'loads' } : p) });
  fleet.stow(carrier.id,starter());
  const data = JSON.parse(text);
  data.ships[0].flight.loads = [{ id:'loads', massKg:1234, at:[0,0,0] }];
  text = JSON.stringify(data);
  near(mass(createFleet(storage).get(carrier.id)),mass(carrier));
  data.ships[0].mount = data.ships[1].mount;
  text = JSON.stringify(data);
  const invalid = createFleet(storage);
  assert.equal(invalid.list.length,0);
  assert.equal(invalid.save(),false);
});

test('a collision with an already docked ship transfers the impulse to the whole station', () => {
  const { fleet, station, ship } = encounter(.1);
  fleet.step(ship.id);
  const intruder = fleet.launch(starter(),{ location:station.location });
  fleet.rendezvous(intruder.id,station.id);
  // Approach the occupied side of the station, striking the visitor's engine.
  intruder.flight.position = worldPoint(ship.flight,[0,0,7.81]);
  intruder.flight.quaternion = [0,1,0,0];
  intruder.flight.velocity = [0,0,6];
  const incoming = mass(intruder)*6;
  const hit = fleet.step(intruder.id);
  assert.equal(hit?.targetId,ship.id);
  assert.equal(hit.targetPartId,block(ship,'chemical').id);
  assert.ok(ship.flight.health[hit.targetPartId] < 1);
  near(mass(intruder)*intruder.flight.velocity[2] + mass(station)*station.flight.velocity[2],incoming);
  near(station.flight.velocity[2],ship.flight.velocity[2]);
});
