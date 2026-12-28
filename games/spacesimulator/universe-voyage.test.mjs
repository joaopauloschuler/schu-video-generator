import test from 'node:test';
import assert from 'node:assert/strict';
import { newBlueprint } from './yard-blueprint.mjs';
import { inspectFlight, resolveHatch } from './yard-flight.mjs';
import { route } from './universe-hull.mjs';
import {
  STEP, createVoyage, stepVoyage, performVoyage, previewOrder, objective, course, unlockEmber, installMirror,
  canCross, crossDoor, hullOf, shipStatus, restoreVoyage, createVoyageStore,
} from './universe-voyage.mjs';

const raw = v => JSON.parse(JSON.stringify(v));
const reload = v => restoreVoyage(raw(v));
const act = (v,op,opts) => performVoyage(v,{ op,...opts });
const order = (v,op,opts) => act(v,'genesis',{ command:{ op,...opts } });
const sail = (v,to) => act(v,'depart',{ to });
const ticks = (v,n,controls) => { for (let i=0;i<n;i++) stepVoyage(v,controls); };
const arrive = (v,to) => { sail(v,to); act(v,'skip'); };

function walk(v, id) {
  const path = route(hullOf(v),v.player.room,id,{ closed:new Set(v.closed) });
  assert.ok(path.length);
  for (const room of path.slice(1)) crossDoor(v,room);
}

function settleMars(v) {
  for (let i=0;i<2;i++) act(v,'genesis',{ command:objective(v).command });
  assert.equal(objective(v).to,'mars');
  arrive(v,'mars');
  order(v,'found');
  assert.match(course(v,'proxima').reason,/Embark/);
  for (const op of ['build','advance','embark']) {
    const { command } = objective(v);
    assert.equal(command.op,op);
    act(v,'genesis',{ command });
  }
  assert.equal(objective(v).to,'proxima');
}

test('real pilot, departure burn, deck pose, autopilot and colony calendar resume mid-crossing', () => {
  const v = createVoyage(), f = v.flight, initial = inspectFlight(f).fuelKg;
  assert.equal(v.here,'saturn');
  assert.throws(() => sail(v,'proxima'),/Mars/);
  ticks(v,20,{ throttle:1 });
  const fuel = inspectFlight(f).fuelKg;
  assert.ok(fuel < initial && f.velocity[2] < 0);
  assert.equal(v.genesis.month,0);
  const preview = course(v,'mars');
  assert.equal(preview.drive,'main');
  assert.equal(inspectFlight(f).fuelKg,fuel);
  assert.deepEqual(sail(v,'mars'),preview);
  assert.ok(Math.abs(fuel-inspectFlight(f).fuelKg-preview.burnKg) < 1e-8);
  assert.throws(() => act(v,'autopilot'));
  assert.throws(() => order(v,'advance',{ months:6 }));
  assert.equal(previewOrder(v,{ op:'scan',rock:'cinder' }).ok,false);
  act(v,'leave');
  walk(v,hullOf(v).rooms.find(r => r.type === 'ring').id);
  Object.assign(v.player,{ ring:true,yaw:3.2,pitch:1,roll:0.1,offset:[2,3,5],velocity:[0,0.2,0] });
  ticks(v,preview.ticks/2,{ throttle:1 });
  assert.equal(v.genesis.month,Math.floor(preview.months/2));
  assert.equal(f.readings.thrustN,0);
  const copy = reload(v);
  assert.deepEqual(copy.player,v.player);
  assert.deepEqual(copy.flight.fuelKg,f.fuelKg);
  ticks(copy,preview.ticks/2);
  assert.equal(copy.genesis.month,preview.months);
  assert.equal(copy.here,'mars');
  assert.equal(copy.transit,null);
  assert.equal(copy.autopilot,true);
  assert.ok(Math.abs(copy.flight.elapsed-(preview.ticks+20)*STEP) < 1e-9);
  assert.equal(v.flight,f);
});

test('Proxima carries actual settlers, injures a real module and keeps the same vehicle to Ember and back', () => {
  const v = createVoyage(), f = v.flight;
  settleMars(v);
  const g = v.genesis;
  const settlers = g.colonists, month = g.month, elapsed = f.elapsed;
  const { months,drive } = sail(v,'proxima');
  assert.equal(drive,'sail');
  act(v,'skip');
  assert.equal(g.month,month+months);
  assert.equal(g.colonies.mars.population,24);
  assert.equal(f.elapsed,elapsed);
  assert.equal(v.incident.kind,'breach');
  assert.equal(f.health[v.incident.id],0.35);
  act(v,'leave');
  walk(v,v.incident.id);
  act(v,'repair',{ id:v.player.room });
  order(v,'found',{ name:'Harbor' });
  assert.equal(g.colonies.proxima.population,settlers);
  assert.equal(g.colonists,0);
  assert.throws(() => sail(v,'ember'),/radio/);
  unlockEmber(v);
  arrive(v,'ember');
  const before = course(v,'saturn').months;
  installMirror(v);
  const fuel = raw(f.fuelKg);
  assert.ok(course(v,'saturn').months < before);
  arrive(v,'saturn');
  assert.equal(v.incident.kind,'blackout');
  assert.deepEqual(f.fuelKg,fuel);
  assert.equal(v.flight,f);
  assert.deepEqual(reload(v).upgrades,{ ember:true,mirror:true });
});

test('one-block uncrewed flagship gets a slower tender, emergency response and a viable colony', () => {
  const v = createVoyage(newBlueprint('Relay','computer'));
  assert.equal(v.crew[0].remote,true);
  assert.equal(course(v,'mars').drive,'tender');
  settleMars(v);
  arrive(v,'proxima');
  act(v,'isolate');
  act(v,'assign',{ crew:'ana',job:'repair',id:v.incident.id });
  const copy = reload(v);
  ticks(copy,320);
  assert.equal(copy.incident,null);
  order(copy,'found');
  arrive(copy,'mars');
  assert.equal(shipStatus(copy).helm,false);
  assert.throws(() => act(copy,'autopilot'));
  act(copy,'leave');
  act(copy,'eva');
  act(copy,'repair',{ id:copy.incident.id });
  act(copy,'board');
  act(copy,'sit');
  act(copy,'autopilot');
  assert.ok(shipStatus(copy).helm);
  assert.equal(course(reload(copy),'proxima').ok,true);
});

test('guidance restarts an expedition when Mars consumes all local food and oxygen', () => {
  let v = createVoyage();
  order(v,'scan',{ rock:'cinder' });
  order(v,'mine',{ rock:'cinder',seam:0 });
  arrive(v,'mars');
  order(v,'found');
  order(v,'build',{ type:'habitat',plot:1 });
  order(v,'advance',{ months:1200 });
  assert.equal(v.genesis.colonies.mars.stock.food,0);
  for (let i=0;i<6 && !course(v,'proxima').ok;i++) {
    v = reload(v);
    const { command } = objective(v);
    assert.ok(previewOrder(v,command).ok);
    act(v,'genesis',{ command });
  }
  assert.equal(objective(v).to,'proxima');
  arrive(v,'proxima');
  assert.equal(reload(v).incident.kind,'breach');
});

test('pressure spreads through open doors, isolation contains it and crew patch across a sealed door', () => {
  const v = createVoyage(), hull = hullOf(v);
  const { id } = act(v,'drill',{ kind:'breach' });
  const door = hull.byId.get(id).doors[0];
  assert.equal(shipStatus(v).vacuum.size,1);
  ticks(v,120);
  assert.ok(shipStatus(v).vacuum.has(door.to));
  act(v,'isolate');
  assert.equal(shipStatus(v).vacuum.size,1);
  assert.equal(canCross(v,door.to,id),false);
  act(v,'open');
  ticks(v,120);
  assert.ok(shipStatus(v).vacuum.has(door.to));
  act(v,'isolate');
  act(v,'assign',{ crew:'ana',job:'repair',id });
  ticks(v,30);
  const copy = reload(v);
  assert.ok(copy.crew[0].work || copy.crew[0].progress);
  ticks(copy,550);
  assert.equal(copy.incident,null);
  assert.ok(canCross(copy,door.to,id));
  assert.equal(copy.flight.health[id],1);
  assert.equal(v.incident.id,id);
});

test('blackout reduces real generation, crew move through the hull, navigation and refueling have costs', () => {
  const v = createVoyage(), initial = course(v,'mars');
  act(v,'assign',{ crew:'sol',job:'station',id:hullOf(v).rooms[1].id });
  assert.ok(course(v,'mars').months > initial.months);
  ticks(v,100);
  assert.equal(v.crew[1].room,hullOf(v).rooms[1].id);
  const output = inspectFlight(v.flight).outputKW;
  const { id } = act(v,'drill',{ kind:'blackout' });
  assert.ok(inspectFlight(v.flight).outputKW < output);
  assert.throws(() => sail(v,'mars'));
  act(v,'assign',{ crew:'ana',job:'repair',id });
  ticks(v,320);
  assert.equal(inspectFlight(v.flight).outputKW,output);
  const full = raw(v.flight.fuelKg);
  act(v,'autopilot');
  ticks(v,20,{ throttle:1 });
  act(v,'refuel');
  assert.deepEqual(v.flight.fuelKg,full);
  assert.equal(v.genesis.month,1);
});

test('EVA needs a real hatch, preserves tether through restore and reels to the same room', () => {
  const v = createVoyage(), hatch = resolveHatch(v.flight);
  act(v,'leave');
  const other = hullOf(v).rooms.find(r => !r.hatch);
  walk(v,other.id);
  assert.throws(() => act(v,'eva'),/hatch/);
  walk(v,hatch.id);
  act(v,'eva');
  ticks(v,120,{ right:1 });
  const copy = reload(v);
  assert.deepEqual(copy.flight.eva,v.flight.eva);
  assert.throws(() => act(copy,'board'),/closer/);
  assert.throws(() => sail(copy,'mars'));
  ticks(copy,100,{ reel:true });
  assert.equal(copy.flight.eva,null);
  assert.equal(copy.player.room,hatch.id);
  assert.equal(copy.player.seated,false);
  act(copy,'eva');
  act(copy,'board');
  assert.equal(copy.player.room,hatch.id);
});

test('restores reject corrupted incident, transit, poses and flight stores', () => {
  const v = createVoyage();
  sail(v,'mars');
  for (const corrupt of [
    m => m.version++, m => m.here='unknown', m => m.transit.months++, m => m.transit.elapsed=-1,
    m => m.transit.to='ember',m => m.player.offset[2]=Infinity,m => m.crew[1].room='bad',
    m => m.flight.fuelKg[Object.keys(m.flight.fuelKg)[0]]=1e12,m => m.genesis.month++,
  ]) {
    const data = raw(v);
    corrupt(data);
    assert.throws(() => restoreVoyage(data));
  }
  act(v,'skip');
  act(v,'drill',{ kind:'blackout' });
  const data = raw(v);
  data.closed = ['bad'];
  assert.throws(() => restoreVoyage(data));
  v.flight.health[v.incident.id] = 1;
  assert.throws(() => reload(v));
});

test('local save is isolated, protects unreadable versions and resists stale writers', () => {
  const entries = new Map();
  const storage = () => ({ getItem:key => entries.get(key) ?? null,setItem:(key,value) => entries.set(key,value) });
  const a = createVoyageStore(storage), v = createVoyage();
  assert.equal(a.voyage,null);
  assert.equal(a.save(v),true);
  const b = createVoyageStore(storage);
  assert.deepEqual(b.voyage,v);
  sail(v,'mars');
  assert.ok(a.save(v));
  assert.equal(b.save(b.voyage,{ replace:true }),false);
  assert.match(b.reason,/tab/);
  assert.equal(entries.size,1);
  const key = [...entries.keys()][0];
  assert.match(key,/universe/);
  assert.deepEqual(createVoyageStore(storage).voyage.transit,v.transit);
  entries.set(key,'{"version":2}');
  const damaged = createVoyageStore(storage);
  assert.equal(damaged.invalid,true);
  assert.equal(damaged.save(v),false);
  assert.equal(damaged.save(v,{ replace:true }),true);
  const unavailable = createVoyageStore(() => { throw Error(); });
  assert.equal(unavailable.save(v),false);
});

test('loss of bridge pressure trips autopilot and reopening a bulkhead restores the walking path', () => {
  const v = createVoyage();
  const hull = hullOf(v);
  const { id } = act(v,'drill',{ kind:'breach' });
  act(v,'autopilot');
  assert.equal(v.autopilot,false);
  ticks(v,120*route(hull,id,hull.root).length);
  assert.equal(shipStatus(v).helm,false);
  assert.equal(v.autopilot,true);
  act(v,'leave');
  const door = hull.byId.get(id).doors[0];
  walk(v,door.to);
  act(v,'isolate');
  assert.ok(shipStatus(v).helm);
  assert.throws(() => crossDoor(v,id));
  const copy = reload(v);
  act(copy,'open');
  crossDoor(copy,id);
  act(copy,'repair',{ id });
  assert.equal(copy.incident,null);
});
