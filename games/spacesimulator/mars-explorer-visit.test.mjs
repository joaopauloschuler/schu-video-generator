import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { planetImports } from '../../tests/planet-imports.mjs';
import { createVoyageSession, course, performVoyage } from './universe-voyage.mjs';
import { starter } from './yard-blueprint.mjs';
import { boarding } from './mars-explorer-voyage.mjs';
import { discoveries } from './mars-explorer-atlas.mjs';
import { continuation } from './voyage-board.mjs';

const hook = planetImports();
const { planVisit } = await import('./mars-explorer-visit.mjs');
const { createExpedition } = await import('./mars-explorer-expedition.mjs');
const { createSettlements } = await import('./mars-explorer-settlements.mjs');
const { giantFlight } = await import('./mars-explorer-glide.mjs');
const { flightEarth } = await import('./yard-airspace.mjs');
const { GIANTS } = await import('vidgen/planet-giants');
hook.deregister();

const request = (s,world) => planVisit(s,new URL('http://localhost/mars-explorer.html?world='+world));
function device() {
  const files = new Map();
  const disk = {getItem:k => files.get(k) ?? null,setItem:(k,text) => files.set(k,text),
    get length() { return files.size; }, key:i => [...files.keys()][i]};
  const open = () => createVoyageSession(() => disk);
  function resume() {
    const s = open();
    const {href} = continuation(s.voyage);
    return planVisit(s,new URL(href,'http://localhost/')).open();
  }
  return {files,open,resume};
}

test('the voyage dialog and settlement controls have unique DOM targets',() => {
  const html = readFileSync(new URL('./mars-explorer.html',import.meta.url),'utf8');
  const ids = Array.from(html.matchAll(/\sid="([^"]+)"/g),match => match[1]);
  assert.deepEqual(ids,[...new Set(ids)]);
});

test('an explicit first orbit, a shared pin and parking a campaign each use the real ship',() => {
  const d = device(), s = d.open();
  for (const id of ['proxima','ember','invalid','exo-012-b']) assert.throws(() => request(s,id));
  const start = request(s,'neptune&from=earth&ship=bogus');
  assert.throws(() => start.open(),/Confirm/);
  assert.equal(d.files.size,0);
  const design = starter('carrier');
  assert.equal(start.open(true,design).arrival,null);
  assert.equal(s.voyage.here,'neptune');
  assert.equal(s.voyage.genesis.month,0);
  s.update(v => { v.operations.active = {kind:'campaign',id:'mars',here:'neptune'}; });
  const to = request(s,'exo-813-b1&lat=20&lon=-9&from=earth&ship=bogus');
  const expected = course(s.voyage,'exo-813-b1');
  assert.equal(to.plan.park.kind,'campaign');
  assert.throws(() => to.open(),/Confirm/);
  assert.equal(d.open().voyage.here,'neptune');
  const {storage,base,shared,arrival} = to.open(true);
  assert.equal(arrival,null);
  assert.equal(shared.lat,20);
  assert.equal(s.voyage.genesis.month,expected.months);
  assert.deepEqual(s.voyage.flight.blueprint,design);
  const expedition = createExpedition(storage,base);
  expedition.site = shared;
  expedition.setHour(17);
  assert.ok(expedition.checkpoint());
  const saved = d.resume();
  const resumed = createExpedition(saved.storage,base,saved);
  assert.equal(resumed.site.lon,-9);
  assert.deepEqual(resumed.clock,expedition.clock);
  discoveries(storage).rename(base,'Pioneer');
  assert.equal(discoveries(d.resume().storage).name(base),'Pioneer');
  assert.equal(d.files.size,1);
  assert.throws(() => to.open(true),/changed/);
});

test('landing, weather, race and both road saves survive a London launch without stale writes',() => {
  const d = device(), s = d.open();
  const {base,storage} = request(s,'earth').open(true);
  const {world,starter} = createSettlements(base,storage);
  const game = createExpedition(storage,world);
  game.site = starter;
  game.descend();
  game.step(32);
  game.deploy();
  game.setHour(18);
  game.clock.rate = 1;
  game.startRace();
  game.step(55,{forward:1});
  assert.ok(game.race.best > 0);
  assert.throws(() => request(s,'mars&motorway=world'),/spaceport/);
  const best = game.race.best, clock = {...game.clock};
  game.startMotorway();
  game.step(1.2);
  assert.equal(request(d.open(),'earth&motorway=alpine').open().resume,'motorway');
  const regional = d.resume();
  const car = createExpedition(regional.storage,world,regional);
  assert.equal(car.motorway.s,game.motorway.s);
  car.leaveMotorway();
  assert.equal(car.race.best,best);
  assert.deepEqual(car.clock,clock);
  assert.equal(regional.session.voyage.operations.active.stage,'expedition');
  assert.ok(car.startJourney({from:'london',origin:'shipyard',to:'london',target:'spaceport',rate:5000}));
  car.step(5);
  assert.ok(car.journey.arrived);
  assert.equal(request(d.open(),'earth&motorway=world').open().resume,'journey');
  const local = d.resume();
  const drive = createExpedition(local.storage,world,local);
  assert.equal(drive.journey.target,'spaceport');
  const quote = request(local.session,'moon');
  assert.equal(quote.pad.town.site.id,'london');
  const port = boarding('earth',local.session.store);
  port.depart(null,'moon');
  assert.equal(drive.persist(),false);
  assert.equal(d.open().voyage.transit.to,'moon');
  port.arrive();
  const approach = request(d.open(),'moon&from=earth').open();
  assert.equal(approach.arrival.from.id,'earth');
  assert.equal(request(d.open(),'moon&from=earth').open().arrival,null);
  assert.equal(game.persist(),false);
  assert.equal(d.open().voyage.here,'moon');
  assert.equal(d.files.size,1);
});

test('Shipyard reads imported Earth settlements from the voyage even from Mars',() => {
  const d = device(), key = 'schu.earth-explorer.settlements.v1';
  d.files.set(key,JSON.stringify([{lat:24.99743,lon:8,heading:30,level:1,name:'Desert airfield'}]));
  const s = d.open();
  const {base,storage} = request(s,'earth').open(true);
  const book = createSettlements(base,storage);
  const town = book.towns.find(t => t.site.name === 'Desert airfield');
  assert.ok(book.grow(town).town);
  request(s,'mars').open(true);
  assert.equal(flightEarth(d.open().storage).settlements.find(t => t.site.name === 'Desert airfield').site.level,2);
  assert.equal(JSON.parse(d.files.get(key))[0].level,1);
});

test('each giant can resume mid-dive with its sampler, follow the lab and return to orbit',() => {
  for (const world of GIANTS) {
    const d = device(), s = d.open();
    const flight = giantFlight(world,request(s,world.id).open(true).storage);
    flight.descend();
    flight.step(15);
    flight.step(28,{sink:1});
    assert.throws(() => request(s,'earth'),/orbit/);
    assert.equal(request(d.open(),world.id).open().resume,'glide');
    const visit = d.resume();
    const restored = giantFlight(world,visit.storage);
    assert.equal(restored.mode,'glide');
    assert.deepEqual(restored.up,flight.up);
    assert.deepEqual(restored.platform,flight.platform);
    assert.equal(restored.sampleWh,flight.sampleWh);
    restored.dock();
    restored.step(140);
    assert.equal(restored.mode,'docked');
    restored.launch();
    restored.step(10);
    assert.equal(d.open().voyage.operations.active.stage,'orbit');
  }
});

test('a locked helm or a changed voyage cannot accept a pending route',() => {
  const d = device(), s = d.open();
  request(s,'earth').open(true);
  const quote = request(s,'mars');
  const newer = d.open();
  newer.update(v => performVoyage(v,{op:'drill',kind:'breach'}));
  assert.throws(() => quote.open(true),/tab/);
  assert.throws(() => request(newer,'mars'),/alarm/);
  assert.equal(d.open().voyage.here,'earth');
});
