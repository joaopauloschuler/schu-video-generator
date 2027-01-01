import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, newBlueprint, starter } from './yard-blueprint.mjs';
import { canTestGravity } from './yard-controls.mjs';
import { board, impact, inspectFlight, restoreFlight, stage, startEVA, stepFlight } from './yard-flight.mjs';
import { ION_SPEED, startIonInsertion, stepIonFlight } from './yard-ion.mjs';
import { advanceRoundTrip } from './yard-roundtrip.mjs';
import { installVoyage } from './yard-voyage.mjs';
import { earthDeployments } from './yard-deployment.mjs';
import { createVoyageSession, earthFlight, helmIssue, performVoyage, SHIPYARD_FLIGHT, stepVoyage } from './universe-voyage.mjs';

function device() {
  const files=new Map();
  const disk={
    writes:0,getItem:key=>files.get(key)??null,
    setItem(key,value) { this.writes++; files.set(key,value); },
  };
  function open() {
    const session=createVoyageSession(()=>disk);
    return {session,...earthDeployments(session)};
  }
  return {open,disk,files};
}

test('runway launch reserves the built hull, saves a paid roll and recovers without repairing or refilling',()=>{
  const {open,disk}=device(), bay=open(), bp=starter();
  const plan=bay.prepare(bp,{site:'runway'});
  assert.equal(disk.writes,0);
  const run=plan.launch(), f=run.flight;
  assert.equal(disk.writes,1);
  assert.deepEqual(bay.session.voyage.flight.blueprint,bp);
  assert.match(helmIssue(bay.session.voyage,'earth'),/Shipyard/);
  assert.throws(()=>bay.prepare(starter()),/Shipyard/);
  const initial=inspectFlight(f).fuelKg;
  stepFlight(f,{throttle:1});
  impact(f,bp.root,3);
  assert.ok(inspectFlight(f).fuelKg<initial);
  run.checkpoint(run);
  run.checkpoint(run);
  assert.equal(disk.writes,2);
  const v=bay.session.voyage;
  assert.deepEqual(v.flight.fuelKg,f.fuelKg);
  stepVoyage(v,{throttle:1});
  assert.equal(v.flight.elapsed,f.elapsed);
  const next=open(), flight=next.resume();
  assert.deepEqual(flight.flight,restoreFlight(f));
  assert.throws(()=>flight.finish(),/tow/);
  flight.finish(true);
  assert.throws(()=>flight.finish(true),/changed/);
  assert.equal(next.session.voyage.genesis.month,v.genesis.month+1);
  assert.equal(next.reserved(),null);
  assert.equal(next.session.voyage.operations.active,null);
  const again=next.prepare(starter(),{site:'pad'});
  assert.throws(()=>again.launch(),/Confirm/);
  const pad=again.launch(true).flight;
  assert.equal(pad.site,'pad');
  for (const key of ['health','elapsed','heat','batteryKWh','fuelKg']) assert.deepEqual(pad[key],f[key]);
});

test('reentry, a crash and a landing each keep the exact Earth position until an explicit tow',()=>{
  for (const result of [null,'Crashed','Landed']) {
    const {open}=device(), bay=open();
    const run=bay.prepare(starter(),{site:'orbit',orbitSpeed:90}).launch();
    const f=run.flight;
    assert.equal(f.velocity[2],-ION_SPEED*.9);
    f.position=[11,result ? .8 : 500,302];
    f.velocity=result ? [0,0,0] : [6,-14,8];
    f.environment='air';
    f.result=result;
    f.heat=.65;
    if (result==='Crashed') impact(f,f.blueprint.root,40);
    run.checkpoint(run);
    const resumed=open().resume();
    assert.deepEqual(resumed.flight,restoreFlight(f));
    resumed.finish(true);
    const next=earthFlight(open().session.voyage);
    assert.deepEqual(next.health,f.health);
    assert.equal(next.heat,.65);
    assert.equal(next.result,null);
  }
});

test('staged ship, suit and steering survive reload and a single return to Universe',()=>{
  const {open}=device(), bay=open();
  bay.prepare(starter('carrier'),{site:'orbit',orbitSpeed:110}).launch().finish();
  bay.session.update(v=>performVoyage(v,{op:'assign',crew:'ana',job:'helm'}));
  const run=bay.prepare().launch();
  const f=run.flight;
  stepFlight(f,{throttle:.7,yaw:.6});
  stage(f);
  startEVA(f);
  stepFlight(f,{up:1});
  const controls={throttle:0,assist:false,translate:true,velocityHold:null};
  run.checkpoint({flight:f,controls});
  const peer=open(), next=peer.resume();
  assert.deepEqual(next.pilot,controls);
  assert.equal(peer.session.voyage.crew[0].job,'helm');
  assert.deepEqual(next.flight,restoreFlight(f));
  assert.throws(()=>next.finish(true),/Board/);
  board(next.flight);
  next.finish();
  assert.deepEqual(earthFlight(peer.session.voyage),restoreFlight(next.flight));
  assert.throws(()=>run.checkpoint(run),/changed/);
  const helm=open(), pilot=helm.prepare().launch();
  assert.deepEqual(pilot.flight,restoreFlight(next.flight));
  pilot.finish();
  assert.throws(()=>pilot.checkpoint(pilot),/changed/);
});

test('a pilot can clear a gravity preset after staging away the last lift device',()=>{
  const {open}=device();
  const bp=edit(newBlueprint(),{op:'add',type:'contra',at:[0,1,0],stage:1});
  const run=open().prepare(bp,{site:'orbit',gravity:0}).launch();
  stage(run.flight);
  run.checkpoint(run);
  const deployment=open().resume(), {flight}=deployment;
  const options={deployment,trial:true};
  assert.equal(flight.field,undefined);
  assert.equal(flight.gravity,0);
  assert.ok(canTestGravity({options,flight}));
  delete flight.gravity;
  assert.ok(!canTestGravity({options,flight}));
  deployment.finish();
  assert.ok(inspectFlight(earthFlight(open().session.voyage)).gravity>0);
});

test('losing the reserved flight cannot release its parked copy to the helm',()=>{
  const {open,files}=device(), bay=open();
  bay.prepare(starter(),{site:'runway'}).launch();
  const key='schu-space-simulator/universe', text=files.get(key);
  assert.throws(()=>bay.session.storage().removeItem(SHIPYARD_FLIGHT));
  assert.equal(files.get(key),text);
  const raw=JSON.parse(text);
  delete raw.operations.records[SHIPYARD_FLIGHT];
  files.set(key,JSON.stringify(raw));
  assert.equal(open().session.voyage,null);
});

test('actual Xenon, thermal stores and automatic guidance carry across both specialist launches',()=>{
  const {open}=device(), bp=starter('ionSwan');
  const trip=open().prepare(bp,{site:'runway',roundTrip:true}).launch();
  advanceRoundTrip(trip.flight,trip.trip,.1);
  trip.checkpoint(trip);
  const restored=open().resume();
  assert.equal(restored.trip.phase,'climb');
  advanceRoundTrip(restored.flight,restored.trip,.1);
  assert.ok(restored.flight.elapsed>trip.flight.elapsed);
  restored.finish(true);
  const high=open().prepare(bp,{site:'orbit',field:'hover'}).launch(true);
  assert.equal(high.flight.field,'hover');
  high.finish();
  const ion=open().prepare(bp,{ion:true}).launch(true);
  const fuel=inspectFlight(ion.flight).fuelKg;
  startIonInsertion(ion.flight);
  stepIonFlight(ion.flight,0,60);
  ion.checkpoint(ion);
  const next=open().resume();
  assert.equal(next.flight.ion.auto,true);
  assert.deepEqual(next.flight.thermalKWh,ion.flight.thermalKWh);
  assert.deepEqual(next.flight.fuelKg,ion.flight.fuelKg);
  assert.ok(inspectFlight(next.flight).fuelKg<fuel);
  stepIonFlight(next.flight,0,60);
  next.finish();
  const actual=earthFlight(open().session.voyage);
  assert.deepEqual(actual.fuelKg,next.flight.fuelKg);
  assert.deepEqual(actual.velocity,next.flight.velocity);
  assert.deepEqual(actual.position,next.flight.position);
});

test('consent binds to one voyage and never bypasses an absent helm, an active flight or an invalid save',()=>{
  const {open,files}=device(), bay=open();
  bay.session.update(v=>{
    v.operations.active={kind:'campaign',id:'mars',here:'earth'};
    v.operations.progress.mars={attempts:4,completed:1};
  });
  const quote=bay.prepare(starter());
  assert.match(quote.message,/Park mars/);
  assert.throws(()=>quote.launch(),/Confirm/);
  bay.session.update(v=>performVoyage(v,{op:'leave'}));
  assert.throws(()=>quote.launch(true),/changed/);
  assert.throws(()=>bay.prepare(starter()),/helm/);
  bay.session.update(v=>{
    performVoyage(v,{op:'sit'});
    performVoyage(v,{op:'depart',to:'mars'});
    performVoyage(v,{op:'skip'});
  });
  assert.throws(()=>bay.prepare(starter()),/Earth/);
  assert.throws(()=>bay.prepare(),/Earth/);
  const key='schu-space-simulator/universe';
  const data=JSON.parse(files.get(key));
  data.operations.records[SHIPYARD_FLIGHT]='{}';
  files.set(key,JSON.stringify(data));
  assert.equal(open().session.voyage,null);
});

test('the board pilot link, pause, Hangar, Continue and pagehide share a single live checkpoint',async t=>{
  const {open,disk}=device(), bay=open();
  const run=bay.prepare(starter(),{site:'orbit'}).launch();
  startEVA(run.flight);
  run.checkpoint(run);
  const elements={},urls=[];
  globalThis.document=Object.assign(new EventTarget(),{getElementById:id=>elements[id]??={}});
  globalThis.window=new EventTarget();
  globalThis.location={hash:'#pilot',pathname:'shipyard.html',search:'',assign:url=>urls.push(url)};
  globalThis.history={replaceState(){}};
  t.after(()=>{for (const name of ['document','window','location','history']) delete globalThis[name];});
  const deck=new EventTarget();
  const emit=name=>deck.dispatchEvent(Object.assign(new Event(name),{detail:deck.active}));
  deck.trial=(deployment,paused)=>{
    deck.active={flight:deployment.flight,options:{deployment},paused,notice(){},pause(){emit('pause');}};
    emit('start');
    return deck.active;
  };
  deck.exit=()=>{ emit('exit'); deck.active=null; };
  const {session}=open();
  installVoyage({session,bp:starter('station')},deck);
  assert.ok(deck.active.paused && deck.active.flight.eva && elements.flightUniverse.hidden);
  board(deck.active.flight);
  emit('action');
  assert.ok(!elements.flightUniverse.hidden);
  stepFlight(deck.active.flight,{throttle:.8});
  deck.active.pause();
  const writes=disk.writes;
  const snapshot=restoreFlight(deck.active.flight);
  deck.exit();
  assert.match(elements.yardContinue.textContent,/Continue.*Earth/);
  elements.yardContinue.onclick();
  assert.deepEqual(deck.active.flight,snapshot);
  assert.equal(disk.writes,writes);
  stepFlight(deck.active.flight,{throttle:1});
  window.dispatchEvent(new Event('pagehide'));
  assert.deepEqual(open().resume().flight,restoreFlight(deck.active.flight));
  await elements.flightUniverse.onclick();
  assert.deepEqual(urls,['universe.html']);
  window.dispatchEvent(new Event('pagehide'));
  assert.equal(open().reserved(),null);
  assert.equal(disk.writes,writes+2);
});
