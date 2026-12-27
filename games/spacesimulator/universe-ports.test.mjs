import test from 'node:test';
import assert from 'node:assert/strict';
import {
  AXLE, ANCHOR, MAX_MONTH, advanceGenesis, colonyReport, createGenesis, forecastGenesis,
  freighterReport, performGenesis, previewGenesis, restoreGenesis,
} from './universe-genesis.mjs';
import { elapsed,snapshot } from './universe-colony-plans.mjs';

const act=(g,op,fields)=>performGenesis(g,'mars',{op,...fields});
const build=(g,type,slot)=>act(g,'port',{type,slot});
const report=g=>colonyReport(g,'mars');
const clone=value=>JSON.parse(JSON.stringify(value));

function settle() {
  const g=createGenesis();
  performGenesis(g,'saturn',{op:'scan',rock:'cinder'});
  performGenesis(g,'saturn',{op:'mine',rock:'cinder',seam:0});
  act(g,'found');
  return g;
}

test('a first outpost can build a ring and elevator and resume mid-construction',()=>{
  const g=settle(),before=clone(g);
  const cmd={op:'port',type:'core',slot:AXLE,world:'mars'};
  assert.deepEqual(previewGenesis(g,'saturn',cmd),{ok:true,months:0,end:g.month+36,cost:{ore:28,parts:16}});
  assert.deepEqual(g,before);
  performGenesis(g,'saturn',cmd);
  const {stock}=g.colonies.mars;
  assert.deepEqual([stock.ore,stock.parts],[4,4]);
  advanceGenesis(g,35);
  assert.throws(()=>build(g,'dock',1),/ring/);
  assert.equal(report(g).power,10);
  const start=snapshot(g);
  advanceGenesis(g,1);
  assert.match(elapsed(start,g),/1 station module online/);
  assert.equal(report(g).power,14);
  build(g,'elevator',ANCHOR+3);
  advanceGenesis(g,72);
  assert.equal(report(g).port.elevator.progress,.5);
  assert.equal(report(g).port.fuel,0);
  const saved=restoreGenesis(clone(g));
  advanceGenesis(saved,72);
  assert.equal(report(saved).port.fuel,2);
  assert.equal(report(saved).port.next,null);
  assert.deepEqual(saved,forecastGenesis(g,72));
});

test('parallel construction, exact opening month, population and protected removal across long jumps',()=>{
  const g=settle();
  build(g,'core',AXLE);
  advanceGenesis(g,240);
  for (const [type,slot] of [['habitat',2],['solar',3],['dock',7]]) build(g,type,slot);
  const future=forecastGenesis(g,132);
  assert.equal(report(g).port.next,g.month+18);
  const initial=report(g);
  advanceGenesis(g,23);
  assert.equal(report(g).power,26);
  assert.equal(report(g).output.parts,initial.output.parts);
  assert.equal(report(g).rates.parts,2);
  const stock=report(g).stock.parts;
  advanceGenesis(g,1);
  assert.equal(report(g).stock.parts,stock+2);
  advanceGenesis(g,23);
  assert.equal(report(g).beds,24);
  assert.equal(report(g).change,1);
  advanceGenesis(g,1);
  assert.equal(report(g).beds,144);
  assert.equal(report(g).population,25);
  advanceGenesis(g,84);
  assert.deepEqual(g,future);
  assert.deepEqual(restoreGenesis(clone(g)),g);
  assert.throws(()=>act(g,'removeSpoke',{slot:2}),/housing/);
  for (let plot=0;plot<8;plot++) act(g,'build',{plot,type:'farm'});
  assert.throws(()=>act(g,'removeSpoke',{slot:3}),/power/);
  act(g,'removeSpoke',{slot:7});
  build(g,'solar',7);
  assert.equal(report(g).port.next,g.month+18);
});

test('future home-port discounts can release a queued shipment on the completion month',()=>{
  const g=settle();
  act(g,'build',{type:'factory',plot:25});
  advanceGenesis(g,36);
  act(g,'embark');
  performGenesis(g,'proxima',{op:'found'});
  build(g,'core',AXLE);
  advanceGenesis(g,60);
  build(g,'elevator',ANCHOR+1);
  build(g,'dock',6);
  const {id}=act(g,'ship');
  advanceGenesis(g,143);
  const stock=g.colonies.mars.stock;
  assert.equal(freighterReport(g,id).fuel,7);
  stock.fuel=1;
  act(g,'order',{id,to:'proxima',resource:'parts',amount:10});
  assert.equal(freighterReport(g,id).status,'queued');
  const forecast=forecastGenesis(g,1);
  advanceGenesis(g,1);
  assert.equal(freighterReport(g,id).fuel,5);
  assert.equal(freighterReport(g,id).status,'outbound');
  assert.equal(g.colonies.mars.stock.fuel,0);
  assert.deepEqual(restoreGenesis(clone(g)),forecast);
});

test('bounded, isolated contracts reject impossible starts, overlaps and invalid modules without charging',()=>{
  const g=settle(),legacy=clone(g);
  delete legacy.colonies.mars.port;
  assert.deepEqual(restoreGenesis(legacy),g);
  build(g,'core',AXLE);
  advanceGenesis(g,36);
  build(g,'elevator',ANCHOR);
  const before=clone(g);
  for (const [type,slot] of [['dock',0],['habitat',AXLE],['dock',-1],['elevator',ANCHOR+1],['core',AXLE],['toString',3]]) {
    assert.throws(()=>build(g,type,slot));
  }
  assert.deepEqual(g,before);
  const saved=restoreGenesis(g);
  saved.colonies.mars.port[0].slot=0;
  assert.deepEqual(g,before);
  for (const corrupt of [
    jobs=>jobs[1].start--, jobs=>jobs[1].start++, jobs=>jobs[0].start--, jobs=>jobs[1].slot=ANCHOR+4,
    jobs=>jobs[0].type='__proto__', jobs=>jobs.push({...jobs[1],slot:ANCHOR+1}), jobs=>jobs.shift(),
    jobs=>jobs.push({type:'dock',start:g.month,slot:1},{type:'solar',start:g.month,slot:1}),
  ]) {
    const data=clone(g);
    corrupt(data.colonies.mars.port);
    assert.throws(()=>restoreGenesis(data));
  }
  g.month=MAX_MONTH;
  assert.throws(()=>build(g,'dock',1),/calendar/);
});

test('adjacent solar wings double production across the ring seam without stacking',()=>{
  const g=settle();
  build(g,'core',AXLE);
  advanceGenesis(g,200);
  build(g,'dock',0);
  build(g,'solar',7);
  advanceGenesis(g,24);
  assert.equal(report(g).output.parts,3);
  build(g,'solar',1);
  advanceGenesis(g,18);
  assert.equal(report(g).output.parts,3);
  act(g,'removeSpoke',{slot:1});
  act(g,'removeSpoke',{slot:7});
  assert.equal(report(g).output.parts,2);
});
