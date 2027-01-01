import assert from 'node:assert/strict';
import test from 'node:test';
import { starter } from './yard-blueprint.mjs';
import { createFlight, impact, stepFlight } from './yard-flight.mjs';
import { COURSES } from './yard-course.mjs';
import { createCampaigns } from './voyage-campaigns.mjs';
import { boardCourse, continuation, voyageBoard } from './voyage-board.mjs';
import {
  createVoyage, createVoyageSession, createVoyageStore, SHIPYARD_FLIGHT, earthFlight, performVoyage, voyageCourse, voyageFromEarth,
} from './universe-voyage.mjs';
import { glassLakeVoyage } from './universe-voyage.test-helper.mjs';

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

function board(t) {
  const elements = new Map();
  function make() {
    return {
      children: [], dataset: {}, classList: { add() {} },
      append(...items) { this.children.push(...items); },
      replaceChildren(...items) { this.children = items; },
      get childElementCount() { return this.children.length; },
      setAttribute() {}, before() {},
    };
  }
  function get(id) {
    if (!elements.has(id)) elements.set(id, make());
    return elements.get(id);
  }
  globalThis.document = { getElementById: get, createElement: make };
  t.after(() => { delete globalThis.document; });
  get('shipPlan').getContext = () => new Proxy({}, { get: () => () => {} });
  get('missionCard').content = { firstElementChild: { cloneNode() {
    const fields = {};
    return { ...make(), querySelector: key => fields[key] ??= make() };
  } } };
  return get;
}

test('the board keeps navigation, ship status and a graphics warning when canvas is unavailable', t => {
  const get = board(t), disk = device();
  get('shipPlan').getContext = () => null;
  const session = createVoyageSession(() => disk);
  const actions = { session, game: createCampaigns(session), cameraError: 'Camera unavailable.' };
  for (const mode of ['singleMissions', 'titan', 'expedition']) {
    voyageBoard(mode, actions);
    assert.equal(get('issueMessage').textContent, actions.cameraError);
    assert.equal(get('boardIssue').hidden, false);
    assert.match(get('voyagePlace').textContent, /Earth orbit/);
    assert.match(get('marsExplorerLink').href, /world=earth/);
  }
  assert.equal(disk.files.size, 0);
});

test('opening the board is read-only, invalid saves survive and local missions follow the ship', t => {
  const get = board(t), disk = device();
  let launched;
  const open = () => {
    const session = createVoyageSession(() => disk);
    const game = createCampaigns(session);
    voyageBoard('singleMissions', { session, game, fly: run => launched = run });
    return session;
  };
  const cards = () => get('missionCards').children.filter(card => card.querySelector);
  const mission = card => card.querySelector('button');
  open();
  assert.equal(disk.files.size, 0);
  assert.equal(cards().length, 14);
  assert.equal(mission(cards()[0]).dataset.mission, 'runway');
  assert.match(get('voyagePlace').textContent, /Earth orbit/);
  disk.setItem(key, '{');
  open();
  assert.match(get('issueMessage').textContent, /read/);
  assert.equal(disk.getItem(key), '{');
  disk.files.clear();
  const v = createVoyage(starter(), 'earth');
  performVoyage(v, { op: 'depart', to: 'saturn' });
  disk.open().save(v);
  open();
  assert.match(get('shipName').textContent, /Kite/);
  assert.match(get('voyagePlace').textContent, /En route to Saturn/);
  assert.match(get('issueMessage').textContent, /crossing/);
  performVoyage(v, { op: 'skip' });
  disk.open().save(v);
  disk.setItem('schu-space-simulator/v1/saturn', '8000');
  const session = open(), local = cards()[0];
  assert.match(get('marsExplorerLink').href, /world=saturn/);
  assert.match(local.querySelector('.best').textContent, /Gold/);
  assert.match(local.querySelector('.number').textContent, /Local/);
  mission(local).onclick();
  assert.equal(launched.mission.id, 'saturn');
  assert.equal(session.voyage.operations.active.id, 'saturn');
  open();
  get('currentActivity').children.at(-1).onclick();
  assert.equal(disk.open().voyage.operations.progress.saturn.attempts, 1);
});

test('fitted courses require valid hardware, consent to park and a current store before handoff', () => {
  const disk = device();
  const session = createVoyageSession(() => disk);
  const game = createCampaigns(session);
  game.journey.start();
  const before = disk.getItem(key);
  assert.equal(boardCourse(session, 'halo', () => false), undefined);
  assert.equal(disk.getItem(key), before);
  const stale = createVoyageSession(() => disk);
  assert.equal(boardCourse(session, 'halo', () => true), 'shipyard.html#kestrel=halo');
  const current = disk.open().voyage;
  assert.deepEqual(current.flight.fuelKg, stale.voyage.flight.fuelKg);
  assert.equal(continuation(current).href, 'shipyard.html#kestrel=halo');
  assert.equal(createCampaigns(createVoyageSession(() => disk)).journey.run.chosen, 'runway');
  assert.throws(() => boardCourse(stale, 'drift', () => true), /tab/);
  const noRCS = device(createVoyage(starter('station'), 'earth'));
  assert.throws(() => boardCourse(createVoyageSession(() => noRCS), 'final'), /RCS/);
});

test('continuations use the saved activity and prioritize a ship awaiting check-in', () => {
  const v = createVoyageSession(() => device()).voyage;
  for (const [kind, id, href] of [
    ['glass-lake', 'glass-lake', 'universe.html?trip=glass-lake'],
    ['explorer', 'mars', 'mars-explorer.html?world=mars#resume'],
    ['shipyard', 'tug', 'shipyard.html#pilot'],
  ]) {
    v.operations.active = { kind, id };
    assert.equal(continuation(v).href, href);
  }
  v.operations.active = { kind: 'campaign', id: 'titanFree' };
  assert.match(continuation(v).title, /Titan/);
  v.operations.records[SHIPYARD_FLIGHT] = JSON.stringify(createFlight(starter(), { site: 'runway' }));
  assert.equal(continuation(v).href, 'shipyard.html#pilot');
});
