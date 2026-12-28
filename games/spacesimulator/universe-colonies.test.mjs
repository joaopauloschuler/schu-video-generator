import test from 'node:test';
import assert from 'node:assert/strict';
import { createVoyage, objective, performVoyage, previewOrder } from './universe-voyage.mjs';
import { BERTHS, colonyReport, GREEN, HOLD_LIMIT, KIT, performGenesis, plotOutput, SETTLERS } from './universe-genesis.mjs';
import { elapsed, forecast, freePlot, position, project, snapshot, tenderTarget } from './universe-colony-plans.mjs';

function prepareMars() {
  const v=createVoyage();
  const order=command=>performVoyage(v,{op:'genesis',command});
  order({op:'scan',rock:'cinder'});
  order({op:'mine',rock:'cinder',seam:0});
  performVoyage(v,{op:'depart',to:'mars'});
  performVoyage(v,{op:'skip'});
  order({op:'found',site:'borealis',name:'Lantern'});
  return {v,order,g:v.genesis};
}

test('recommended Mars factory stocks a landing kit with one year advance',()=>{
  const {v,g,order}=prepareMars();
  assert.deepEqual(project(g,'mars'),{type:'factory',plot:25});
  order({op:'build',...project(g,'mars')});
  assert.ok(!previewOrder(v,{op:'embark'}).ok);
  const before=snapshot(g);
  order({op:'advance',months:12});
  assert.match(elapsed(before,g),/Mars · \+12 residents/);
  order({op:'embark'});
  assert.equal(g.colonists,12);
  assert.equal(g.colonies.mars.population,12);
});

test('Proxima construction objectives target its Genesis tab from Mars orbit',()=>{
  const {v,g,order}=prepareMars();
  order({op:'advance',months:36});
  order({op:'embark'});
  performGenesis(g,'proxima',{op:'found'});
  for (const type of ['observatory','climate']) {
    const next=objective(v);
    assert.equal(next.panel,'genesis');
    assert.equal(next.world,'proxima');
    assert.ok(next.title.includes(type));
    if (type==='observatory') order({op:'build',world:next.world,type,plot:0});
  }
});

test('bridge and Genesis stop recommending a climate array once mirrors complete terraforming',()=>{
  const {v,g,order}=prepareMars();
  order({op:'advance',months:36});
  order({op:'embark'});
  const act=command=>performGenesis(g,'proxima',command);
  act({op:'found'});
  act({op:'build',type:'factory',plot:25});
  act({op:'advance',months:24});
  act({op:'build',type:'observatory',plot:0});
  act({op:'stellar',type:'mirror',target:'lake'});
  act({op:'advance',months:1858});
  assert.equal(g.colonies.proxima.progress,GREEN-2);
  assert.match(objective(v).title,/climate array/);
  assert.equal(project(g,'proxima').type,'reactor');
  act({op:'advance',months:1});
  assert.equal(g.colonies.proxima.progress,GREEN);
  assert.equal(objective(v).panel,'radio');
  assert.equal(project(g,'proxima').type,'farm');
});

test('Proxima suggestions use terrain, preserve power, and reach forests',()=>{
  const {g,order}=prepareMars();
  order({op:'build',...project(g,'mars')});
  order({op:'advance',months:12});
  order({op:'embark'});
  const act=command=>performGenesis(g,'proxima',command);
  assert.equal(tenderTarget(g,'people'),SETTLERS);
  assert.equal(tenderTarget(g,'fuel'),KIT.fuel);
  act({op:'found',site:'dawn'});
  assert.equal(tenderTarget(g,'people'),BERTHS);
  assert.equal(tenderTarget(g,'fuel'),HOLD_LIMIT);
  act({op:'build',...project(g,'proxima')});
  act({op:'advance',months:36});
  for (const type of ['observatory','reactor','climate']) {
    const next=project(g,'proxima');
    assert.equal(next.type,type);
    act({op:'build',...next});
  }
  assert.equal(freePlot(g.colonies.proxima,'mine'),1);
  const before=snapshot(g);
  act({op:'advance',months:1200});
  assert.equal(colonyReport(g,'proxima').progress,GREEN);
  assert.match(elapsed(before,g),/Breathable forests/);
  const next=project(g,'proxima');
  assert.deepEqual(next,{type:'farm',plot:18});
  assert.deepEqual(plotOutput(next.type,next.plot),{food:14});
  act({op:'build',...next});
  assert.equal(freePlot(g.colonies.proxima,'farm'),24);
});

test('route map and forecast reflect reservations, actual return legs and delivered totals',()=>{
  const {g,order}=prepareMars();
  order({op:'build',...project(g,'mars')});
  order({op:'advance',months:24});
  order({op:'embark'});
  performGenesis(g,'proxima',{op:'found'});
  order({op:'advance',months:24});
  const {id}=order({op:'ship'});
  order({op:'order',id,to:'proxima',resource:'parts',amount:32});
  const ship=g.freighters[0];
  assert.deepEqual(forecast(g,ship),{months:24,units:32,status:'return'});
  assert.equal(position(g,ship).x,0);
  assert.equal(ship.delivered,0);
  const before=snapshot(g);
  order({op:'advance',months:12});
  assert.equal(position(g,ship).x,.5);
  order({op:'stop',id});
  order({op:'advance',months:12});
  assert.equal(position(g,ship).x,1);
  assert.match(elapsed(before,g),/32 units delivered/);
  assert.deepEqual(forecast(g,ship),{months:24,units:0,status:'idle'});
  order({op:'advance',months:24});
  assert.equal(position(g,ship).x,0);
});
