import test from 'node:test';
import assert from 'node:assert/strict';
import { starter } from './yard-blueprint.mjs';
import { createLibrary } from './yard-library.mjs';
import {
  DEPOT_LIMIT, GREEN, KIT, MAX_ADVANCE, MAX_FREIGHTERS, PHASES, SETTLERS,
  createGenesis, restoreGenesis, advanceGenesis, forecastGenesis, performGenesis, previewGenesis,
  prospects, colonyReport, freighterReport, freighterStats, setAccord,
} from './universe-genesis.mjs';

const json = value => JSON.parse(JSON.stringify(value));
const reload = g => restoreGenesis(json(g));
const run = (g,here,op,args) => performGenesis(g,here,{ op,...args });
const build = (g,world,type,plot) => run(g,'saturn','build',{ world,type,plot });

function reject(g,here,cmd) {
  const before = json(g);
  const result = previewGenesis(g,here,cmd);
  assert.equal(result.ok,false);
  assert.throws(() => performGenesis(g,here,cmd),{ message:result.reason });
  assert.deepEqual(g,before);
}

function mars() {
  const g = createGenesis();
  run(g,'saturn','scan',{ rock:'cinder' });
  run(g,'saturn','mine',{ rock:'cinder',seam:0 });
  run(g,'mars','found',{ site:'borealis',name:'Hearth' });
  build(g,'mars','factory',25);
  advanceGenesis(g,12);
  return g;
}

function pair() {
  const g = mars();
  run(g,'mars','embark');
  run(g,'proxima','found',{ site:'dawn' });
  advanceGenesis(g,36);
  return g;
}

test('asteroid surveys reveal local, finite seams with different yields and elapsed months', () => {
  const g = createGenesis();
  const scan = { op:'scan',rock:'cinder' }, mine = { ...scan,op:'mine',seam:1 };
  assert.equal(prospects(g,'saturn')[0].seams,null);
  reject(g,'mars',{ op:'found' });
  reject(g,'saturn',mine);
  reject(g,'proxima',scan);
  performGenesis(g,'saturn',scan);
  assert.equal(prospects(g,'saturn')[0].seams[1].remaining,2);
  reject(g,'saturn',scan);
  reject(g,'saturn',{ ...mine,seam:-1 });
  assert.deepEqual(previewGenesis(g,'saturn',mine),{ ok:true,months:3,yield:{ ore:88,parts:16 } });
  assert.equal(g.month,0);
  performGenesis(g,'saturn',mine);
  const copy = reload(g);
  performGenesis(copy,'saturn',mine);
  assert.equal(copy.month,6);
  assert.equal(copy.hold.ore,176);
  assert.equal(copy.hold.parts,KIT.parts+32);
  reject(copy,'saturn',mine);
  assert.equal(prospects(g,'saturn')[0].seams[1].remaining,1);
});

test('one mining trip and a year of Martian production put a second landing kit and settlers aboard', () => {
  const g = mars(), colony = g.colonies.mars;
  assert.equal(colony.name,'Hearth');
  assert.equal(colony.founded,1);
  assert.equal(colony.population,24);
  assert.deepEqual([colony.stock.ore,colony.stock.parts],[60,48]);
  reject(g,'proxima',{ op:'found' });
  reject(g,'saturn',{ op:'embark',world:'mars' });
  reject(g,'mars',{ op:'load',colonists:19 });
  reject(g,'mars',{ op:'load',cargo:{ food:1,parts:49 } });
  reject(g,'mars',{ op:'load',cargo:{ food:-4 } });
  const cargo = run(g,'mars','embark');
  assert.equal(cargo.cargo.ore,48);
  assert.equal(g.colonists,SETTLERS);
  assert.equal(colony.population,12);
  assert.deepEqual(g.hold,KIT);
  reject(g,'mars',{ op:'embark' });
  const copy = reload(g);
  advanceGenesis(copy,48);
  run(copy,'proxima','found',{ site:'dusk',name:'Penumbra' });
  assert.equal(copy.colonies.proxima.population,SETTLERS);
  assert.equal(copy.colonists,0);
  assert.deepEqual(Object.values(copy.hold),[0,0,0,0,0]);
  reject(copy,'proxima',{ op:'found' });
  assert.deepEqual(reload(copy),copy);
});

test('stable plots, grid capacity, construction costs and terrain bonuses govern districts', () => {
  const g = mars();
  const cmd = { op:'build',plot:18,type:'farm',name:'Glass Garden' };
  reject(g,'mars',{ ...cmd,plot:26 });
  reject(g,'mars',{ ...cmd,type:'factory' });
  reject(g,'mars',{ ...cmd,type:'climate' });
  reject(g,'mars',{ ...cmd,name:'<x>' });
  const before = colonyReport(g,'mars');
  performGenesis(g,'mars',cmd);
  assert.equal(g.colonies.mars.stock.parts,40);
  assert.equal(colonyReport(g,'mars').rates.food,before.rates.food+14);
  reject(g,'mars',cmd);
  build(g,'mars','life',4);
  build(g,'mars','habitat',0);
  assert.equal(colonyReport(g,'mars').freePower,0);
  reject(g,'mars',{ ...cmd,plot:1 });
  run(g,'mars','rename',{ plot:18,name:'Orchard' });
  assert.equal(reload(g).colonies.mars.buildings[2].name,'Orchard');
  reject(g,'mars',{ op:'dismantle',plot:12 });
  advanceGenesis(g,120);
  const city = colonyReport(g,'mars');
  assert.equal(city.population,city.beds);
  assert.equal(city.districts,6);
  reject(g,'mars',{ op:'dismantle',plot:0 });
  build(g,'mars','reactor',2);
  build(g,'mars','refinery',10);
  reject(g,'mars',{ op:'dismantle',plot:2 });
  run(g,'mars','dismantle',{ plot:10 });
  assert.equal(colonyReport(g,'mars').freePower,16);
});

test('food and oxygen shortages reduce population and new infrastructure recovers growth', () => {
  const g = pair();
  build(g,'proxima','habitat',0);
  run(g,'mars','load',{ colonists:18 });
  run(g,'proxima','unload',{ colonists:18 });
  const { food,oxygen } = g.colonies.proxima.stock;
  run(g,'proxima','load',{ cargo:{ food,oxygen } });
  assert.deepEqual(colonyReport(g,'proxima').shortages,['oxygen']);
  advanceGenesis(g,2);
  assert.equal(g.colonies.proxima.population,38);
  build(g,'proxima','life',4);
  build(g,'proxima','farm',18);
  advanceGenesis(g,12);
  assert.ok(g.colonies.proxima.population > 42);
  assert.deepEqual(colonyReport(g,'proxima').shortages,[]);
});

test('the calendar follows five climate phases at 150 years alone or 100 with an observatory', () => {
  const g = pair();
  advanceGenesis(g,72);
  for (const world of ['mars','proxima']) {
    if (world === 'proxima') build(g,world,'factory',25);
    build(g,world,'reactor',2);
    build(g,world,'climate',3);
  }
  build(g,'proxima','observatory',5);
  assert.equal(colonyReport(g,'mars').monthsToStage,180);
  assert.equal(colonyReport(g,'proxima').monthsToStage,120);
  const expected = forecastGenesis(g,1200);
  assert.equal(g.colonies.proxima.progress,0);
  for (const stage of PHASES.slice(1)) {
    advanceGenesis(g,(stage.at-g.colonies.proxima.progress)/3);
    assert.equal(colonyReport(g,'proxima').stage,stage.name);
  }
  assert.equal(g.colonies.mars.progress,2400);
  assert.deepEqual(reload(g),expected);
  advanceGenesis(g,600);
  assert.equal(g.colonies.mars.progress,GREEN);
  assert.equal(g.colonies.proxima.progress,GREEN);
  assert.equal(colonyReport(g,'mars').monthsToStage,null);
  assert.ok(g.colonies.mars.population > 100);
  reject(g,'ember',{ op:'advance',months:MAX_ADVANCE+1 });
});

test('automatic freight removes one load at dispatch and delivers once across a saved round trip', () => {
  const g = pair();
  const { id } = run(g,'mars','ship');
  const order = { op:'order',id,to:'proxima',resource:'parts',amount:32 };
  const baseline = forecastGenesis(g,24);
  const { stock } = g.colonies.mars;
  const before = { ...stock };
  reject(g,'mars',{ ...order,to:'mars' });
  reject(g,'mars',{ ...order,amount:65 });
  const receipt = performGenesis(g,'ember',order);
  assert.equal(receipt.months,0);
  assert.equal(stock.parts,before.parts-32);
  assert.equal(stock.fuel,before.fuel-8);
  assert.equal(freighterReport(g,id).eta,g.month+24);
  assert.equal(colonyReport(g,'proxima').incoming.parts,32);
  const expected = forecastGenesis(g,120);
  advanceGenesis(g,23);
  const copy = reload(g);
  advanceGenesis(copy,1);
  assert.equal(copy.colonies.proxima.stock.parts,baseline.colonies.proxima.stock.parts+32);
  assert.equal(copy.freighters[0].flight.amount,0);
  assert.equal(freighterReport(copy,id).status,'return');
  assert.equal(colonyReport(copy,'proxima').incoming.parts,0);
  const returned = reload(copy);
  advanceGenesis(returned,24);
  assert.equal(freighterReport(returned,id).status,'outbound');
  assert.equal(returned.freighters[0].delivered,32);
  advanceGenesis(returned,72);
  assert.deepEqual(returned,expected);
  assert.equal(returned.freighters[0].delivered,96);
  run(copy,'saturn','stop',{ id });
  reject(copy,'mars',{ op:'retire',id });
  advanceGenesis(copy,72);
  assert.equal(copy.freighters[0].delivered,32);
  run(copy,'mars','retire',{ id });
  assert.deepEqual(copy.freighters,[]);
});

test('standing orders wait for fuel and destination capacity, even with competing ships', () => {
  const g = pair();
  advanceGenesis(g,240);
  const orders = [];
  for (let i=0; i<MAX_FREIGHTERS; i++) {
    const { id } = run(g,'mars','ship');
    orders.push({ id,to:'proxima',resource:'fuel',amount:60 });
  }
  reject(g,'mars',{ op:'ship' });
  g.colonies.mars.stock.fuel = 64;
  g.colonies.proxima.stock.fuel = DEPOT_LIMIT-100;
  for (const order of orders) run(g,'mars','order',order);
  assert.equal(g.colonies.mars.stock.fuel,64);
  assert.match(freighterReport(g,1).reason,/fuel/);
  advanceGenesis(g,1);
  assert.equal(g.colonies.mars.stock.fuel,0);
  assert.match(freighterReport(g,2).reason,/storage/);
  assert.equal(colonyReport(g,'proxima').incoming.fuel,60);
  const copy = reload(g);
  advanceGenesis(copy,24);
  assert.equal(copy.colonies.proxima.stock.fuel,DEPOT_LIMIT);
  assert.equal(copy.freighters[0].delivered,60);
  assert.equal(copy.freighters[1].delivered,0);
});

test('saved and draft Shipyard designs affect freight and agreements persist without retiming active loads', () => {
  const library = createLibrary(() => ({ getItem:() => null,setItem:() => {} }));
  library.save(starter('tug'));
  library.saveDraft(starter('carrier'));
  const light = freighterStats(library.list[0]), heavy = freighterStats(library.draft);
  assert.ok(heavy.capacity > light.capacity);
  assert.notEqual(heavy.months,light.months);
  const g = pair();
  advanceGenesis(g,72);
  reject(g,'mars',{ op:'ship',blueprint:starter('station') });
  const { id } = run(g,'mars','ship',{ blueprint:library.draft });
  run(g,'mars','order',{ id,to:'proxima',resource:'parts',amount:80 });
  const eta = freighterReport(g,id).eta;
  setAccord(g,'exchange');
  assert.throws(() => setAccord(g,'autonomy'));
  const copy = reload(g);
  assert.equal(freighterReport(copy,id).eta,eta);
  advanceGenesis(copy,heavy.months*2);
  assert.equal(freighterReport(copy,id).eta,copy.month+Math.ceil(heavy.months/2));
  assert.deepEqual(copy.freighters[0].blueprint,library.draft);
});

test('reject corrupt stores, structure locations, calendars, flight manifests and forged arrivals', () => {
  const g = pair();
  const { id } = run(g,'mars','ship');
  run(g,'mars','order',{ id,to:'proxima',resource:'ore',amount:40 });
  for (const corrupt of [
    s => s.month = 0.5, s => s.accord = 'unknown', s => s.hold.parts = -1,
    s => s.surveys.cinder[0] = 10, s => s.colonies.mars.population = 9000,
    s => s.colonies.mars.progress = GREEN, s => s.colonies.mars.buildings[1].plot = 0,
    s => s.colonies.mars.buildings.push(s.colonies.mars.buildings[1]),
    s => s.freighters.push(s.freighters[0]), s => s.freighters[0].flight.amount = 0,
    s => s.freighters[0].flight.arrive++, s => s.freighters[0].flight.to = 'mars',
    s => s.colonies.proxima.stock.ore = DEPOT_LIMIT,
  ]) {
    const data = json(g);
    corrupt(data);
    assert.throws(() => restoreGenesis(data));
  }
});

test('the flagship cannot load remotely or restore impossible pre-landing stores', () => {
  const g = createGenesis();
  assert.deepEqual(reload(g),g);
  assert.throws(() => restoreGenesis({ ...g,hold:{ ...KIT } }));
  run(g,'saturn','scan',{ rock:'rime' });
  run(g,'saturn','mine',{ rock:'rime',seam:1 });
  assert.deepEqual(reload(g),g);
  assert.throws(() => restoreGenesis({ ...g,month:1 }));
  const colonies = pair();
  reject(colonies,'mars',{ op:'load',world:'proxima',colonists:1 });
});

test('a revised route preserves an airborne load, a stopped order finishes that load only', () => {
  const g = pair();
  const { id } = run(g,'mars','ship');
  run(g,'mars','order',{ id,to:'proxima',resource:'ore',amount:20 });
  run(g,'mars','order',{ id,to:'proxima',resource:'food',amount:10 });
  assert.equal(g.freighters[0].flight.resource,'ore');
  advanceGenesis(g,48);
  assert.equal(g.freighters[0].flight.resource,'food');
  run(g,'proxima','stop',{ id });
  const copy = reload(g);
  advanceGenesis(copy,96);
  assert.equal(copy.freighters[0].delivered,30);
  assert.equal(freighterReport(copy,id).status,'idle');
});

test('stewardship supports settlers and autonomy supplies the climate program without a factory', () => {
  const g = pair();
  build(g,'mars','habitat',0);
  const rapid = reload(g);
  setAccord(rapid,'stewardship');
  assert.equal(colonyReport(rapid,'mars').change,colonyReport(g,'mars').change*2);
  build(g,'mars','reactor',3);
  build(g,'mars','climate',6);
  run(g,'mars','dismantle',{ plot:25 });
  run(g,'mars','load',{ cargo:{ parts:g.colonies.mars.stock.parts } });
  assert.deepEqual(colonyReport(g,'mars').blocked,['parts']);
  setAccord(g,'autonomy');
  assert.equal(colonyReport(reload(g),'mars').climate,2);
});
