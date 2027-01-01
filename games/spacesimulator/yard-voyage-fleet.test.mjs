import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, newBlueprint, starter } from './yard-blueprint.mjs';
import { createFleet } from './yard-fleet.mjs';
import { board, impact, inspectFlight, restoreFlight, startEVA, stepFlight } from './yard-flight.mjs';
import { earthDeployments } from './yard-deployment.mjs';
import { createVoyageSession, earthFlight, performVoyage } from './universe-voyage.mjs';
import { voyageFleet } from './yard-voyage-fleet.mjs';

function device() {
  const files=new Map();
  const disk={
    writes:0,getItem:key=>files.get(key) ?? null,
    setItem(key,text) {
      if (this.full) throw new Error('Full');
      this.writes++;
      files.set(key,text);
    },
  };
  const storage=()=>disk;
  function open() {
    const session=createVoyageSession(storage);
    return {session,fleet:voyageFleet(session)};
  }
  return {open,storage,disk,files};
}

test('a legacy roster joins the voyage on first change and never writes the standalone key again',()=>{
  const {storage,disk,files,open}=device();
  const key='schu-space-simulator/shipyard-fleet';
  const tug=createFleet(storage).launch(starter()), previous=files.get(key);
  const {session,fleet}=open();
  assert.equal(disk.writes,1);
  assert.deepEqual(fleet.get(tug.id),tug);
  const carrier=fleet.start('carrier','engineering');
  assert.equal(disk.writes,2);
  assert.equal(session.voyage.genesis.month,1);
  const [cargo]=fleet.children(carrier.id);
  assert.equal(fleet.release(cargo.id).id,cargo.id);
  const initial=inspectFlight(cargo.flight).fuelKg;
  fleet.step(cargo.id,{throttle:1});
  fleet.save();
  assert.ok(inspectFlight(open().fleet.get(cargo.id).flight).fuelKg<initial);
  assert.equal(files.get(key),previous);
  assert.equal(session.voyage.genesis.month,1);
});

test('switching the helm moves two physical ships atomically with their stores, damage, trajectory and progress',()=>{
  const {open,disk}=device(), {session,fleet}=open();
  const bay=earthDeployments(session);
  const run=bay.prepare(starter('carrier'),{site:'orbit',orbitSpeed:110}).launch();
  stepFlight(run.flight,{throttle:.6});
  impact(run.flight,run.flight.blueprint.root,4);
  run.finish();
  session.update(v=>{
    v.operations.progress.mars={attempts:3,completed:1};
    v.kestrel={halo:12};
  });
  const source=earthFlight(session.voyage), original=session.voyage.flight;
  const bp=starter('tug'), tug=fleet.launch(bp);
  fleet.rename(tug.id,'Aurora');
  fleet.step(tug.id,{throttle:1,yaw:.2});
  impact(tug.flight,bp.root,3);
  tug.flight.batteryKWh=.75;
  const before=disk.writes;
  const parked=fleet.exchange(tug.id,session.voyage);
  assert.equal(disk.writes,before+1);
  assert.deepEqual(fleet.list,[parked]);
  assert.deepEqual(parked.flight,original);
  assert.equal(session.voyage.flight.blueprint.name,'Aurora');
  assert.notEqual(bp.name,'Aurora');
  const copy=open(), v=copy.session.voyage;
  assert.equal(v.fleetId,tug.id);
  assert.equal(v.earthPose,undefined);
  assert.deepEqual(v.flight,restoreFlight({...tug.flight,blueprint:{...bp,name:'Aurora'}}));
  assert.equal(v.crew.length,1);
  assert.deepEqual(v.operations.progress.mars,{attempts:3,completed:1});
  assert.deepEqual(v.kestrel,{halo:12});
  assert.equal(v.genesis.month,1);
  const pilot=earthDeployments(copy.session).prepare().launch();
  stepFlight(pilot.flight,{throttle:1});
  pilot.finish();
  const returned=copy.fleet.exchange(parked.id,copy.session.voyage);
  const again=open();
  assert.deepEqual(earthFlight(again.session.voyage),source);
  assert.deepEqual(again.fleet.list,[returned]);
  assert.equal(returned.id,tug.id);
  assert.deepEqual(returned.flight.fuelKg,pilot.flight.fuelKg);
  assert.equal(again.session.voyage.fleetId,parked.id);
  earthDeployments(again.session).prepare(starter()).launch(true,true);
  assert.equal(open().session.voyage.fleetId,undefined);
});

test('an approach, mounted craft, EVA, live formation, air or a destroyed command root bars transfer',()=>{
  const {open}=device(), {session,fleet}=open();
  const tug=fleet.start('station','creative'), host=fleet.get(tug.target.targetId);
  const swap=ship=>fleet.exchange(ship.id,session.voyage);
  for (const ship of [tug,host]) assert.throws(()=>swap(ship),/approach/);
  fleet.cancel(tug.id);
  fleet.rendezvous(tug.id,host.id,{rangeM:.1});
  assert.equal(fleet.step(tug.id).type,'docked');
  for (const ship of [tug,host]) assert.throws(()=>swap(ship),/attached/);
  impact(tug.flight,tug.flight.blueprint.root,4);
  fleet.service(tug.id);
  assert.equal(session.voyage.genesis.month,2);
  fleet.release(tug.id);
  assert.throws(()=>swap(tug),/approach/);
  fleet.cancel(tug.id);
  startEVA(tug.flight);
  assert.throws(()=>swap(tug),/Board/);
  board(tug.flight);
  const carrier=fleet.start('carrier','creative');
  const [cargo]=fleet.children(carrier.id);
  for (const ship of [cargo,carrier]) assert.throws(()=>swap(ship),/attached/);
  fleet.release(cargo.id);
  fleet.begin(fleet.save);
  assert.throws(()=>swap(cargo),/hangar/);
  fleet.end();
  assert.throws(()=>swap(fleet.launch(starter('explorer'),{environment:'air'})),/orbit/);
  impact(tug.flight,tug.flight.blueprint.root,50);
  assert.throws(()=>swap(tug),/command root/);
  const expanded=edit(tug.flight.blueprint,{op:'add',type:'solar',at:[0,1,0]});
  fleet.refit(tug.id,expanded);
  assert.equal(open().fleet.get(tug.id).flight.health[expanded.root],0);
  assert.equal(session.voyage.genesis.month,5);
});

test('parking needs a current offer and cannot displace an Earth site flight, alarm or crossing',()=>{
  const {open}=device(), {session,fleet}=open();
  const ship=fleet.launch(starter()), before=session.voyage;
  const change=()=>fleet.exchange(ship.id,session.voyage);
  session.update(v=>{v.operations.active={kind:'trial',id:'yard-silent-flight',here:'earth'};});
  assert.throws(()=>fleet.park(before),/changed/);
  assert.throws(change,/Park/);
  fleet.park(session.voyage);
  assert.equal(session.voyage.operations.active,null);
  const run=earthDeployments(session).prepare().launch();
  assert.throws(()=>fleet.park(session.voyage),/Shipyard/);
  assert.throws(()=>fleet.launch(starter()),/Shipyard/);
  assert.throws(()=>fleet.step(ship.id),/Shipyard/);
  assert.throws(change,/Shipyard/);
  run.finish();
  session.update(v=>performVoyage(v,{op:'depart',to:'moon'}));
  assert.throws(change,/arrival/);
  session.update(v=>performVoyage(v,{op:'skip'}));
  assert.throws(()=>fleet.retire(ship.id),/Earth/);
  session.update(v=>performVoyage(v,{op:'drill',kind:'breach'}));
  assert.throws(()=>fleet.service(ship.id),/alarm/);
});

test('a rejected swap cannot strand, duplicate or overwrite a vessel',()=>{
  const {disk,open}=device(), {session,fleet}=open();
  const ship=fleet.launch(starter()), owner=session.voyage, other=open();
  disk.full=true;
  assert.throws(()=>fleet.exchange(ship.id,owner),/Reload/);
  assert.equal(session.voyage,owner);
  assert.deepEqual(fleet.list,[ship]);
  disk.full=false;
  assert.throws(()=>fleet.save(),/Reload/);
  const stale=open();
  other.fleet.exchange(ship.id,other.session.voyage);
  assert.throws(()=>stale.fleet.step(ship.id),/another tab/);
  assert.throws(()=>stale.fleet.exchange(ship.id,stale.session.voyage),/another tab/);
  assert.deepEqual(open().fleet.list,other.fleet.list);
});

test('a remote command ship can return to the helm and a pending swap cannot change a newer voyage',()=>{
  const {open}=device(), {session,fleet}=open();
  const relay=fleet.launch(newBlueprint('Relay','computer'));
  const owner=session.voyage;
  fleet.rename(relay.id,'Beacon');
  assert.throws(()=>fleet.exchange(relay.id,owner),/changed/);
  fleet.exchange(relay.id,session.voyage);
  const next=open();
  assert.equal(next.session.voyage.crew[0].remote,true);
  assert.equal(next.session.voyage.flight.blueprint.name,'Beacon');
  assert.equal(next.fleet.list.length,1);
});
