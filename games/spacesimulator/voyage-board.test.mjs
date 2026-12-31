import assert from 'node:assert/strict';
import test from 'node:test';
import { starter } from './yard-blueprint.mjs';
import { createFlight, impact, stepFlight } from './yard-flight.mjs';
import { COURSES } from './yard-course.mjs';
import { pilotLog } from './missions.mjs';
import { voyageBoard } from './voyage-board.mjs';
import {
  createVoyage, createVoyageStore, earthFlight, glassLakeVoyage, performVoyage, voyageCourse, voyageFromEarth,
} from './universe-voyage.mjs';

const key='schu-space-simulator/universe';
function device(initial) {
  const files=new Map(initial ? [[key,JSON.stringify(initial)]] : []);
  return {
    files,getItem:id=>files.get(id) ?? null,setItem:(id,value)=>files.set(id,value),
    open() { return createVoyageStore(()=>this); },
  };
}

test('all six approaches accept the saved ship and start with its actual stores',()=>{
  const v=createVoyage(starter('flagship'),'earth');
  for (const id in v.flight.fuelKg) v.flight.fuelKg[id]/=2;
  for (const {id} of COURSES) {
    const store=device(v).open();
    const {course}=voyageCourse(store,id);
    assert.equal(course.mission.id,id);
    assert.equal(course.flight.blueprint,store.voyage.flight.blueprint);
    assert.deepEqual(course.flight.fuelKg,v.flight.fuelKg);
    assert.ok(course.info.accel>0);
  }
});

test('checkpoint, docking and retry preserve Earth pose, elapsed time, crew and colony',()=>{
  const campaign=glassLakeVoyage();
  performVoyage(campaign,{op:'depart',to:'earth'});
  performVoyage(campaign,{op:'skip'});
  const ship=createFlight(starter(),{site:'orbit',mode:'engineering',orbitSpeed:113});
  stepFlight(ship,{yaw:1,throttle:1});
  impact(ship,ship.blueprint.root,3);
  ship.heat=.3;
  ship.batteryKWh/=2;
  const v=voyageFromEarth(ship,campaign);
  performVoyage(v,{op:'assign',crew:'ana',job:'repair',id:ship.blueprint.root});
  v.flight.position=[12,1,2];
  const disk=device(v), store=disk.open();
  const {course,save}=voyageCourse(store,'final');
  const {flight}=course;
  assert.equal(flight.elapsed,0);
  for (const field of ['mode','heat','health','batteryKWh','fuelKg']) assert.deepEqual(flight[field],ship[field]);
  course.step({},true);
  save();
  const first=disk.open().voyage;
  assert.deepEqual(first.flight.fuelKg,flight.fuelKg);
  assert.notDeepEqual(first.flight.fuelKg,v.flight.fuelKg);
  while (!flight.result && flight.elapsed<15) course.step({},true);
  assert.equal(flight.result,'Docked');
  save();
  save();
  const end=disk.open().voyage;
  const resumed=earthFlight(end);
  for (const field of ['position','velocity','omega','quaternion']) {
    assert.deepEqual(end.flight[field],v.flight[field]);
    assert.deepEqual(resumed[field],ship[field]);
  }
  assert.equal(resumed.result,null);
  assert.equal(resumed.elapsed,ship.elapsed+flight.elapsed);
  for (const field of ['health','batteryKWh','fuelKg','heat']) assert.deepEqual(resumed[field],flight[field]);
  for (const field of ['genesis','player','crew','earthPose']) assert.deepEqual(end[field],v[field]);
  assert.ok(end.kestrel.final>0);
  const retry=voyageCourse(store,'final');
  assert.deepEqual(retry.course.flight.fuelKg,flight.fuelKg);
  assert.equal(disk.files.size,1);
  retry.save();
  assert.throws(save,/changed/);
});

test('hard contact damages the real collar. A stale or read-only tab cannot undo it',()=>{
  const disk=device(createVoyage(starter(),'earth'));
  const stale=voyageCourse(disk.open(),'final');
  const {course,save}=voyageCourse(disk.open(),'final');
  const {flight,port}=course;
  flight.velocity=[0,0,-4];
  while (!flight.result && flight.elapsed<2) course.step();
  assert.equal(flight.result,'Hard contact');
  save();
  const saved=disk.getItem(key);
  assert.ok(disk.open().voyage.flight.health[port.id]<1);
  assert.equal(disk.open().voyage.kestrel,undefined);
  assert.throws(stale.save,/tab/);
  const again=voyageCourse(disk.open(),'final');
  assert.equal(again.course.flight.health[port.id],flight.health[port.id]);
  disk.setItem=()=>{ throw new Error('quota'); };
  again.course.step({},true);
  assert.throws(again.save,/save/);
  assert.equal(disk.getItem(key),saved);
});

test('unavailable voyages and unsafe hardware leave the save unchanged',()=>{
  const tug=starter();
  const check=(v,pattern,id='final')=>{
    const disk=device(v), prior=disk.getItem(key);
    assert.throws(()=>voyageCourse(disk.open(),id),pattern);
    assert.equal(disk.getItem(key),prior);
  };
  check(null,/Start/);
  check({version:17},/read/);
  check(createVoyage(),/Earth/);
  const earth=()=>createVoyage(tug,'earth');
  check(earth(),/trial/,'runway');
  check({...earth(),kestrel:{fake:6}},/read/);
  check({...earth(),kestrel:{halo:-1}},/read/);
  for (const cmd of [{op:'depart',to:'moon'},{op:'leave'},{op:'drill',kind:'breach'}]) {
    const v=earth();
    performVoyage(v,cmd);
    check(v,/crossing|helm|alarm/);
  }
  check(createVoyage(starter('station'),'earth'),/RCS/);
  const remote={...tug,parts:tug.parts.map(part=>part.id===tug.root?{...part,type:'computer'}:part)};
  check(createVoyage(remote,'earth'),/crewed/);
  const dry=earth();
  for (const id in dry.flight.fuelKg) dry.flight.fuelKg[id]=0;
  check(dry,/RCS/);
  const damaged=earth();
  damaged.flight.health.p1=0;
  check(damaged,/docking port/);
});

test('board reads the live location, offers the local loan mission and guards stale launches',t=>{
  const disk=device(), links=[];
  const board={
    replaceChildren(...nodes) { links.length=0; links.push(...nodes); },
    append(...nodes) { links.push(...nodes); },
  };
  globalThis.localStorage=disk;
  const elements={boardVoyage:board,universeLabel:{},marsExplorerLink:{}};
  globalThis.document={getElementById:id=>elements[id],createElement:()=>({
    children:[],append(...nodes) { this.children.push(...nodes); },
  })};
  t.after(()=>{delete globalThis.localStorage; delete globalThis.document;});
  let selected;
  const open=()=>voyageBoard('singleMissions',{log:pilotLog(),fly:m=>selected=m.id,
    decks:{mars:{title:'Mars Sample Return',trip:{status:'active'}}},select:id=>selected=id});
  open();
  assert.equal(disk.files.size,0);
  assert.ok(links[0].children.some(n=>n.href?.endsWith('motorway=world')));
  disk.setItem(key,'{');
  open();
  assert.match(links[0].children[0].textContent,/read/);
  assert.equal(disk.getItem(key),'{');
  disk.files.clear();
  const store=disk.open();
  const v=createVoyage(starter(),'earth');
  assert.ok(store.save(v));
  open();
  assert.match(links[0].children[0].textContent,/Kite.*Earth/);
  assert.equal(elements.universeLabel.textContent,'Continue voyage');
  assert.match(elements.marsExplorerLink.href,/world=earth/);
  const routes=links.find(n=>n.className==='voyage-courses').children;
  assert.deepEqual(routes.map(n=>n.href),COURSES.map(m=>'shipyard.html#kestrel='+m.id));
  performVoyage(v,{op:'depart',to:'saturn'});
  assert.ok(store.save(v));
  let blocked=false;
  routes[0].onclick({preventDefault:()=>blocked=true});
  assert.ok(blocked);
  open();
  assert.match(links[0].children[0].textContent,/En route to Saturn/);
  assert.equal(elements.marsExplorerLink.href,'mars-explorer.html');
  performVoyage(v,{op:'skip'});
  assert.ok(store.save(v));
  disk.setItem('schu-space-simulator/v1/saturn','8000');
  open();
  const loan=links.at(-1).children.at(-1);
  assert.match(loan.textContent,/Saturn Stormrider.*Gold/);
  loan.onclick();
  assert.equal(selected,'saturn');
  assert.equal(disk.open().voyage.here,'saturn');
  performVoyage(v,{op:'depart',to:'mars'});
  performVoyage(v,{op:'skip'});
  assert.ok(store.save(v));
  open();
  const campaign=links.at(-1).children.at(-1);
  assert.match(campaign.textContent,/Mars Sample Return.*active/);
  campaign.onclick();
  assert.equal(selected,'mars');
});
