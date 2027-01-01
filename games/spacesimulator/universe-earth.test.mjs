import assert from 'node:assert/strict';
import test from 'node:test';
import { edit, newBlueprint, starter } from './yard-blueprint.mjs';
import { canTestGravity } from './yard-controls.mjs';
import { board, createFlight, impact, inspectFlight, repair, restoreFlight, startEVA, stepFlight } from './yard-flight.mjs';
import { createLibrary } from './yard-library.mjs';
import { installVoyage } from './yard-voyage.mjs';
import { ION_ALTITUDE, ION_SPEED } from './yard-earth.mjs';
import {
  createVoyage, createVoyageStore, earthFlight, helmIssue, objective, performVoyage,
  previewOrder, restoreVoyage, stepVoyage, unlockEmber, voyageFromEarth,
} from './universe-voyage.mjs';
import { glassLakeVoyage } from './universe-voyage.test-helper.mjs';

const reload = v => restoreVoyage(JSON.parse(JSON.stringify(v)));
const depart = (v,to) => performVoyage(v,{op:'depart',to});
const travel = (v,to) => { depart(v,to); performVoyage(v,{op:'skip'}); };

test('an unsaved Earth ship keeps the exact orbital pose and ship systems across both cockpits',()=>{
  const bp=edit(starter(),{op:'add',type:'battery',at:[0,-1,0]});
  const f=createFlight(bp,{site:'orbit',mode:'engineering',gravity:2,orbitSpeed:110});
  stepFlight(f,{throttle:1,yaw:1});
  impact(f,bp.root,3);
  f.batteryKWh/=2;
  assert.ok(f.batteryKWh>0);
  f.heat=.51;
  const v=reload(voyageFromEarth(f));
  assert.equal(v.here,'earth');
  assert.equal(objective(v).to,'saturn');
  assert.equal(v.flight.site,undefined);
  assert.equal(v.flight.gravity,undefined);
  assert.deepEqual(earthFlight(v),restoreFlight(f));
  const initial=inspectFlight(v.flight).fuelKg;
  stepVoyage(v,{throttle:1,pitch:1});
  const next=earthFlight(reload(v));
  assert.ok(inspectFlight(next).fuelKg<initial);
  for (const key of ['position','velocity','omega','quaternion']) assert.deepEqual(next[key],f[key]);
  for (const key of ['fuelKg','batteryKWh','heat','health']) assert.deepEqual(next[key],v.flight[key]);
  stepFlight(next,{throttle:1});
  const resumed=reload(voyageFromEarth(next,v));
  assert.deepEqual(resumed.crew,v.crew);
  assert.deepEqual(earthFlight(resumed),restoreFlight(next));
});

test('a pilot can switch a transferred gravity preset back to local Earth gravity',()=>{
  const trial=createFlight(starter('blackSwan'),{site:'orbit',gravity:0});
  const flight=earthFlight(reload(voyageFromEarth(trial)));
  const options={voyage:true};
  assert.ok(canTestGravity({options,flight}));
  delete flight.gravity;
  assert.ok(!canTestGravity({options,flight}));
  assert.ok(inspectFlight(earthFlight(reload(voyageFromEarth(flight)))).gravity>0);
});

test('departure forgets the Earth frame, returning to a circular orbit without repairs or refills',()=>{
  const f=createFlight(starter(),{site:'orbit',orbitSpeed:142,gravity:0});
  impact(f,f.blueprint.root,3);
  const v=voyageFromEarth(f);
  depart(v,'saturn');
  assert.equal(v.earthPose,undefined);
  assert.throws(()=>earthFlight(v),/crossing/);
  performVoyage(v,{op:'skip'});
  stepVoyage(v);
  assert.deepEqual(v.flight.velocity,[0,0,0]);
  assert.throws(()=>voyageFromEarth(f,v),/Earth/);
  depart(v,'earth');
  const checkpoint=reload(v);
  performVoyage(checkpoint,{op:'skip'});
  const arrival=earthFlight(checkpoint);
  assert.deepEqual(arrival.velocity,[0,0,-ION_SPEED]);
  assert.equal(inspectFlight(arrival).altitude,ION_ALTITUDE);
  assert.equal(arrival.gravity,undefined);
  assert.deepEqual(arrival.health,f.health);
  assert.deepEqual(arrival.fuelKg,checkpoint.flight.fuelKg);
  assert.ok(inspectFlight(arrival).fuelKg<inspectFlight(f).fuelKg);
});

test('a ship change at Earth keeps the colony and remusters only on a different hull',()=>{
  const v=glassLakeVoyage();
  travel(v,'earth');
  const order={op:'advance',months:12};
  assert.equal(previewOrder(v,order).ok,true);
  performVoyage(v,{op:'genesis',command:order});
  const f=createFlight(newBlueprint('Remote','computer'),{site:'orbit'});
  const next=reload(voyageFromEarth(f,v));
  assert.deepEqual(next.genesis,v.genesis);
  assert.equal(next.crew.length,1);
  assert.equal(next.crew[0].remote,true);
  assert.equal(next.player.room,f.blueprint.root);
  assert.notEqual(next.flight.blueprint.id,v.flight.blueprint.id);
  assert.equal(createVoyage(starter('ionSwan')).flight.environment,'orbit');
});

test('a return via Earth cannot evade the blackout or leave the helm unattended',()=>{
  const v=glassLakeVoyage();
  for (const op of ['build','advance','embark']) {
    const {command}=objective(v);
    assert.equal(command.op,op);
    performVoyage(v,{op:'genesis',command});
  }
  function patch() {
    performVoyage(v,{op:'assign',crew:'ana',job:'repair',id:v.incident.id});
    for (let i=0;i<1000 && v.incident;i++) stepVoyage(v);
  }
  travel(v,'proxima');
  patch();
  performVoyage(v,{op:'genesis',command:{op:'found'}});
  unlockEmber(v);
  travel(v,'earth');
  assert.equal(v.incident.kind,'blackout');
  assert.match(helmIssue(v,'earth'),/alarm/);
  assert.throws(()=>earthFlight(v),/alarm/);
  assert.throws(()=>voyageFromEarth(createFlight(starter(),{site:'orbit'}),v),/alarm/);
  patch();
  const resumed=reload(voyageFromEarth(earthFlight(v),v));
  assert.deepEqual(resumed.upgrades,v.upgrades);
  assert.ok(resumed.upgrades.ember);
  assert.deepEqual(resumed.crew,v.crew);
  const safe=voyageFromEarth(createFlight(starter(),{site:'orbit'}));
  performVoyage(safe,{op:'leave'});
  assert.throws(()=>earthFlight(safe),/helm/);
  const f=createFlight(starter(),{site:'orbit'});
  startEVA(f);
  assert.throws(()=>voyageFromEarth(f),/board/);
  assert.throws(()=>voyageFromEarth(createFlight(starter(),{site:'runway'})),/orbit/);
});

test('corrupt poses, invalid crew and stale Shipyard tabs cannot replace saved voyages',()=>{
  let saved=null;
  const open=()=>createVoyageStore(()=>({getItem:()=>saved,setItem:(_,text)=>saved=text}));
  const a=open(),f=createFlight(starter(),{site:'orbit'});
  assert.ok(a.save(voyageFromEarth(f)));
  const stale=open();
  const before=saved;
  for (const corrupt of [
    v=>v.earthPose.velocity[0]=Infinity,v=>v.earthPose.site='invalid',v=>v.earthPose.position=[0,0,0],
    v=>v.earthPose.quaternion=[],v=>v.crew[0].room='missing',v=>v.here='mars',v=>v.flight=f,
  ]) {
    const data=JSON.parse(saved);
    corrupt(data);
    assert.equal(a.save(data),false);
    assert.equal(saved,before);
  }
  travel(a.voyage,'mars');
  assert.ok(a.save(a.voyage));
  assert.equal(stale.save(voyageFromEarth(f,stale.voyage),{replace:true}),false);
  assert.equal(open().voyage.here,'mars');
  saved='{';
  const broken=open();
  assert.equal(broken.save(voyageFromEarth(f)),false);
  assert.equal(saved,'{');
});

test('Shipyard launches the draft and guards the Drive link against unsaved or stale work', t=>{
  const files=new Map(), elements={}, urls=[];
  const storage={getItem:key=>files.get(key)??null,setItem:(key,value)=>files.set(key,value)};
  globalThis.document=Object.assign(new EventTarget(),{getElementById:id=>elements[id]??={}});
  globalThis.window=new EventTarget();
  globalThis.location={assign:url=>urls.push(url)};
  globalThis.localStorage=storage;
  t.after(()=>{for (const key of ['document','window','location','localStorage']) delete globalThis[key];});
  const bp=edit(starter(),{op:'rename',name:'Unnamed in library'});
  const yard={library:createLibrary(),bp,notice(message){this.message=message;}};
  installVoyage(yard,new EventTarget());
  elements.universeLink.onclick();
  assert.deepEqual(createVoyageStore().voyage.flight.blueprint,bp);
  elements.driveShipyard.onclick();
  assert.deepEqual(urls,['universe.html','mars-explorer.html?world=earth&motorway=shipyard']);
  assert.deepEqual(createLibrary().draft,bp);
  assert.equal(createLibrary().list.length,0);
  const newer=starter('explorer');
  createLibrary().saveDraft(newer);
  elements.driveShipyard.onclick();
  assert.equal(urls.length,2);
  assert.match(yard.message,/Export/);
  assert.deepEqual(createLibrary().draft,newer);
});

test('a Shipyard repair releases the officer assigned to the same damage',()=>{
  const f=createFlight(newBlueprint(),{site:'orbit'});
  impact(f,f.blueprint.root,4);
  const v=voyageFromEarth(f);
  performVoyage(v,{op:'assign',crew:'ana',job:'repair',id:f.blueprint.root});
  const flight=earthFlight(v);
  startEVA(flight);
  repair(flight,flight.blueprint.root);
  board(flight);
  const next=reload(voyageFromEarth(flight,v));
  assert.equal(next.crew[0].job,'station');
  assert.equal(next.flight.health[f.blueprint.root],1);
});
