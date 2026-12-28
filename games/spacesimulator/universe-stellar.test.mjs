import test from 'node:test';
import assert from 'node:assert/strict';
import {
  AXLE,GREEN,MAX_MONTH,advanceGenesis,colonyReport,createGenesis,forecastGenesis,performGenesis,
  previewGenesis,restoreGenesis,stellarHeat,
} from './universe-genesis.mjs';
import { snapshot,elapsed } from './universe-colony-plans.mjs';
import { engineeringModel } from './universe-stellar-art.mjs';
import { INLET,STOPS } from './universe-surface.mjs';

const act=(g,command)=>performGenesis(g,'mars',command);
const report=g=>colonyReport(g,'mars');
const build=(g,type,settings)=>act(g,{op:'stellar',type,...settings});
const beams=['industry','climate','launches'];

function settle(port=false) {
  const g=createGenesis();
  performGenesis(g,'saturn',{op:'scan',rock:'cinder'});
  performGenesis(g,'saturn',{op:'mine',rock:'cinder',seam:0});
  act(g,{op:'found'});
  if (port) {
    act(g,{op:'port',type:'core',slot:AXLE});
    advanceGenesis(g,320);
  }
  return g;
}

test('redirect a comet from a new hub and harvest the second from orbit on its arrival month',()=>{
  const g=settle(),before=structuredClone(g);
  const comet={op:'stellar',world:'mars',type:'reservoir',course:'coast'};
  assert.equal(previewGenesis(g,'saturn',{...comet,course:'burn'}).ok,false);
  assert.equal(previewGenesis(g,'saturn',comet).end,g.month+36);
  assert.deepEqual(g,before);
  performGenesis(g,'saturn',comet);
  advanceGenesis(g,35);
  assert.equal(report(g).output.food,3);
  assert.equal(report(g).rates.food,6);
  advanceGenesis(g,1);
  assert.equal(report(g).output.food,8);
  assert.equal(report(g).output.oxygen,7);
  const {end,cost}=build(g,'ring',{course:'burn'});
  assert.equal(end,g.month+24);
  assert.equal(cost.fuel,70);
  const checkpoint=restoreGenesis(g);
  assert.throws(()=>build(g,'ring',{course:'coast'}));
  assert.throws(()=>act(g,{op:'retune',type:'ring',course:'coast'}));
  assert.deepEqual(g,checkpoint);
  advanceGenesis(g,23);
  assert.equal(report(g).stellar.shade,0);
  assert.equal(report(g).rates.fuel,8);
  advanceGenesis(g,1);
  assert.equal(stellarHeat(report(g).stellar,0,0),-3);
  assert.equal(report(g).stellar.output.oxygen,6);
  assert.deepEqual(g,forecastGenesis(checkpoint,24));
});

test('mirror focus changes local heat, production and terraforming without an array',()=>{
  const g=settle(true);
  build(g,'mirror',{target:'lake'});
  advanceGenesis(g,59);
  assert.equal(report(g).stellar.target,null);
  assert.equal(report(g).climate,2);
  advanceGenesis(g,1);
  assert.equal(report(g).progress,2);
  const heat=(p)=>stellarHeat(report(g).stellar,p.x,p.z);
  assert.equal(heat(INLET),30);
  assert.equal(heat(STOPS.grove),0);
  act(g,{op:'retune',type:'mirror',target:'grove'});
  assert.equal(heat(INLET),0);
  assert.equal(heat(STOPS.grove),30);
  assert.equal(report(g).stellar.output.food,4);
  advanceGenesis(g,1);
  assert.equal(report(g).progress,3);
  act(g,{op:'retune',type:'mirror',target:'city'});
  assert.equal(report(g).stellar.output.fuel,3);
  assert.equal(report(g).stellar.output.food,0);
  assert.deepEqual(restoreGenesis(g),g);
});

test('three independently routed bands commission in parallel with port works and mirrors',()=>{
  const g=settle(true);
  act(g,{op:'port',type:'dock',slot:3});
  build(g,'mirror',{target:'lake'});
  build(g,'swarm',{beams});
  const forecast=forecastGenesis(g,181);
  assert.equal(report(g).nextProject,g.month+24);
  advanceGenesis(g,24);
  assert.equal(report(g).nextProject,g.month+36);
  const first=snapshot(g);
  advanceGenesis(g,36);
  assert.match(elapsed(first,g),/1 \/ 3 Dyson bands online/);
  assert.equal(report(g).stellar.output.parts,3);
  assert.equal(report(g).stellar.power,4);
  assert.equal(report(g).climate,2);
  advanceGenesis(g,60);
  assert.equal(report(g).stellar.bands,2);
  assert.equal(report(g).climate,3);
  assert.equal(stellarHeat(report(g).stellar,0,0),2);
  advanceGenesis(g,61);
  assert.deepEqual(forecast,g);
  assert.equal(report(g).stellar.power,12);
  assert.equal(report(g).stellar.output.fuel,6);
  act(g,{op:'retune',type:'swarm',beams:Array(3).fill('climate')});
  assert.deepEqual([report(g).climate,report(g).stellar.output.fuel],[5,0]);
  advanceGenesis(g,6000);
  assert.equal(report(g).progress,GREEN);
  assert.equal(report(g).climate,0);
  assert.deepEqual(restoreGenesis(g),g);
});

test('save bounds allow accelerated terraforming only after physical commissioning',()=>{
  const g=settle(true);
  build(g,'swarm',{beams:Array(3).fill('climate')});
  build(g,'mirror',{target:'lake'});
  advanceGenesis(g,805);
  assert.ok(report(g).progress>3*(g.month-g.colonies.mars.founded));
  act(g,{op:'retune',type:'swarm',beams});
  assert.deepEqual(restoreGenesis(g),g);
  const early=settle(true);
  build(early,'mirror',{target:'lake'});
  advanceGenesis(early,60);
  early.colonies.mars.progress=3*(early.month-early.colonies.mars.founded)+3;
  assert.throws(()=>restoreGenesis(early));
});

test('isolated legacy saves and strict projects reject malformed or unpaid operations',()=>{
  const g=settle(),legacy=structuredClone(g);
  delete legacy.colonies.mars.stellar;
  assert.deepEqual(restoreGenesis(legacy),g);
  assert.throws(()=>build(g,'swarm',{beams}),/spin ring/);
  act(g,{op:'port',type:'core',slot:AXLE});
  advanceGenesis(g,330);
  build(g,'swarm',{beams});
  build(g,'mirror',{target:'lake'});
  const saved=restoreGenesis(g);
  assert.throws(()=>act(g,{op:'retune',type:'swarm',beams:['industry']}));
  assert.throws(()=>act(g,{op:'retune',type:'mirror',target:'constructor'}));
  assert.deepEqual(saved,g);
  for (const corrupt of [
    jobs=>jobs[0].beams[0]='warm',jobs=>jobs[0].beams.pop(),jobs=>jobs[0].start=2,
    jobs=>jobs[1].target='toString',jobs=>jobs[1].start++,jobs=>jobs[1].start--,
    jobs=>jobs.push(jobs[1]),jobs=>jobs[1].type='__proto__',jobs=>jobs[1].progress=1,
  ]) {
    const raw=structuredClone(g);
    corrupt(raw.colonies.mars.stellar);
    assert.throws(()=>restoreGenesis(raw));
  }
  g.month=MAX_MONTH;
  assert.throws(()=>build(g,'reservoir',{course:'coast'}),/calendar/);
});

test('orbital models have finite trajectories, separated mirror aims and staged collector arcs',()=>{
  const g=settle(true);
  const shapes=plan=>{
    const model=engineeringModel(report(g),plan,null);
    model.turn(1.3);
    model.object.updateMatrixWorld();
    const pieces=[];
    model.object.traverse(o=>{
      assert.ok(o.matrixWorld.elements.every(Number.isFinite));
      if (o.geometry) {
        o.geometry.computeBoundingSphere();
        assert.ok(Number.isFinite(o.geometry.boundingSphere.radius));
        pieces.push(o);
      }
    });
    model.dispose();
    return pieces;
  };
  const comet=shapes({type:'reservoir',course:'coast'});
  const ring=shapes({type:'ring',course:'burn',progress:.5});
  assert.ok(ring.length>comet.length);
  const spot=target=>shapes({type:'mirror',target})[0].position;
  assert.ok(spot('lake').distanceTo(spot('grove'))>25);
  const count=progress=>shapes({type:'swarm',beams,progress}).filter(o=>o.isInstancedMesh).length;
  assert.ok(count(0)<count(.5) && count(.5)<count(1));
});
