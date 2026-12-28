import test from 'node:test';
import assert from 'node:assert/strict';
import { PerspectiveCamera,Scene } from '../../src/vidgen/data/three/three.core.js';
import { createVoyage,performVoyage,restoreVoyage,STEP } from './universe-voyage.mjs';
import { STOPS } from './universe-surface.mjs';
import { canDive,divePose,guideDive,inReach,seaHabitat,sendLight,steerDive,stepDive } from './universe-sea.mjs';
import { seaCity } from './universe-sea-city.mjs';
import { aimDive,seaLife } from './universe-sea-life.mjs';
import { scan } from './universe-survey.mjs';

const plan={world:'mars',month:0,growth:0,report:{}};
const sea=seaHabitat(plan,{frozen:true},2);
const shore={...STOPS.lake,stop:'lake',speed:0,route:[]};
function guide(c) {
  for (let i=0;i<8/STEP && c.guide;i++) stepDive(c,{right:0,forward:0},STEP);
  assert.ok(inReach(c));
}

test('launch from shore, override the dive, recover the court and try the lamp puzzle again',()=>{
  assert.ok(canDive(shore));
  assert.ok(!canDive({...shore,speed:1}));
  assert.ok(!canDive({...shore,...STOPS.grove}));
  const c=divePose(shore,sea);
  assert.equal(sendLight(c,2),undefined);
  steerDive(c,2.6,-2);
  for (let i=0;i<6/STEP;i++) stepDive(c,{right:0,forward:1},STEP);
  assert.equal(c.guide,false);
  assert.ok(c.z<=46 && c.y>=-35 && Math.abs(c.x)<=11);
  guideDive(c);
  guide(c);
  assert.equal(sendLight(c,3),'miss');
  assert.equal(sendLight(c,2),'match');
  assert.equal(sendLight(c,5),'greet');
  assert.equal(c.shore,shore);
});

test('an old voyage can visit a new colony, keep its greeting across millennia and leave the radio untouched',()=>{
  const v=createVoyage();
  delete v.greetings;
  const resumed=restoreVoyage(v);
  assert.deepEqual(resumed.greetings,{});
  const act=(op,fields)=>performVoyage(resumed,{op,...fields});
  const order=(op,cmd)=>act('genesis',{command:{op,...cmd}});
  order('scan',{rock:'cinder'});
  order('mine',{rock:'cinder',seam:0});
  act('depart',{to:'mars'});
  act('skip');
  order('found');
  const month=resumed.genesis.month;
  const dive=divePose(shore,{...sea,month});
  const greet=pulses=>act('greeting',{dive,pulses});
  assert.throws(()=>greet(1));
  guide(dive);
  assert.throws(()=>greet(1));
  sendLight(dive,2);
  assert.throws(()=>greet(6));
  greet(4);
  assert.throws(()=>greet(3));
  for (let i=0;i<2;i++) order('advance',{months:6000});
  const copy=restoreVoyage(JSON.parse(JSON.stringify(resumed)));
  assert.deepEqual(copy.greetings.mars,{month,pulses:4,pressure:sea.pressure});
  assert.deepEqual(copy.contact,v.contact);
  const warm=seaHabitat({...plan,month:copy.genesis.month,report:{stellar:{target:'lake',warming:0,shade:0}}},{reservoir:true},5);
  assert.ok(warm.districtCount>sea.districtCount);
  assert.notDeepEqual(warm.traits,sea.traits);
  const returning=divePose(shore,warm,copy.greetings.mars);
  guide(returning);
  assert.equal(sendLight(returning,1),'echo');
  for (const broken of [{pulses:0},{month:month-1},{pressure:2}]) {
    const mars={...copy.greetings.mars,...broken};
    assert.throws(()=>restoreVoyage({...copy,greetings:{mars}}));
  }
});

test('the court opens and both generations and the swimming ray are in focus from the survey sub',()=>{
  const scene=new Scene(),camera=new PerspectiveCamera();
  const city=seaCity(scene,sea,null),subjects=seaLife(scene,sea);
  const c=divePose(shore,sea);
  guide(c);
  assert.equal(city(c,null,1),sea.response);
  c.litAt=c.seconds;
  c.seconds+=3;
  const count=city(c,{pulses:4,month:0,pressure:sea.pressure},c.seconds);
  assert.equal(count,4);
  const shots=[0,0,0];
  for (let i=0;i<10;i++) {
    for (const s of subjects) s.update(c,i,count);
    scene.updateMatrixWorld();
    for (let j=0;j<shots.length;j++) {
      c.watch=subjects[j];
      aimDive(c,camera,i%2?.46:1.74);
      if (!scan({camera,subjects,target:c.watch}).reason) shots[j]++;
    }
  }
  assert.deepEqual(shots.slice(0,2),[10,10]);
  assert.ok(shots[2]>=5);
  scene.traverse(o=>{
    if (!o.isInstancedMesh) return;
    assert.ok(o.count<=o.instanceMatrix.count);
    assert.ok(o.instanceMatrix.array.every(Number.isFinite));
  });
});
