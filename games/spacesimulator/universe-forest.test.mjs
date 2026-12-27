import test from 'node:test';
import assert from 'node:assert/strict';
import { PerspectiveCamera,Scene } from '../../src/vidgen/data/three/three.core.js';
import { footfall,forestStudy,habitat,lanternPath,meadow,reply,walkerMotion } from './universe-forest.mjs';
import { forestView,watchSubject } from './universe-forest-view.mjs';
import { STOPS,surfaceField } from './universe-surface.mjs';
import { aimRover,checkGround,guideRover,roverPose,stepRover,switchSeat } from './universe-rover.mjs';
import { catalog,comparison,restoreJournal,study } from './universe-journal.mjs';
import { scan } from './universe-survey.mjs';

const plan={world:'mars',site:'borealis',month:0,north:-60,south:20,west:-20,east:20,growth:0,report:{phase:0}};
const field=surfaceField(plan,()=>[.5,.5,.5,.5]);
const grove=habitat(plan,field);

test('water and focused heat shift the herd and the response from the inlet over millennia',()=>{
  const irrigated={...field,reservoir:true};
  const evolved=habitat({...plan,month:12000},irrigated);
  const warm=target=>habitat({...plan,report:{stellar:{warming:2,shade:0,target}}},irrigated);
  assert.equal(grove.migration,false);
  assert.equal(warm('lake').migration,true);
  assert.equal(warm('grove').migration,false);
  assert.ok(warm('grove').population>grove.population);
  assert.ok(warm('grove').plants>grove.plants);
  assert.notDeepEqual(warm('grove').subjects[0].traits,grove.subjects[0].traits);
  assert.notDeepEqual(evolved.subjects[0].traits,grove.subjects[0].traits);
  assert.ok(evolved.response>grove.response);
  for (let i=0;i<8;i++) assert.equal(reply(i+.5,evolved.response),Number(i<evolved.response));
  for (let i=0;i<=100;i++) {
    const p=lanternPath(i/100);
    assert.ok(meadow(p) && !field.wet(p.x,p.z));
  }
});

test('tripod gait alternates support, pauses to browse and changes pace in a storm',()=>{
  const foot=footfall(.2,-1,0);
  assert.equal(foot.lift,0);
  assert.ok(footfall(.2,1,0).lift>.1);
  assert.ok(Math.abs(footfall(.3,-1,0).travel+.1-foot.travel)<1e-8);
  const s=grove.subjects[0];
  assert.equal(walkerMotion(s,0).feed,1);
  assert.equal(walkerMotion(s,7).feed,0);
  assert.ok(walkerMotion({...s,weather:'Storm'},1).distance>walkerMotion(s,1).distance);
});

test('a thaw releases the wildlife camera when the rover recovers to the gate',()=>{
  const watch=grove.subjects.find(s=>s.site==='lake');
  const c={...roverPose(plan),x:watch.x,z:watch.z-20,watch};
  assert.ok(field.wet(c.x,c.z) && field.frozenAt(c.x,c.z));
  checkGround(c,field,plan);
  assert.equal(c.watch,watch);
  checkGround(c,{...field,frozenAt:()=>false},plan);
  assert.equal(c.watch,undefined);
  assert.equal(c.message,'Recovered to north gate');
});

test('the guide parks with adult and calf in shutter range from the roof and trail',()=>{
  const scene=new Scene(),camera=new PerspectiveCamera();
  const forest=forestView(scene,plan,field,{glow:null});
  const c={...roverPose(plan),stop:'grove'};
  guideRover(c);
  for (let i=0;i<3600 && c.route.length;i++) stepRover(c,field,plan,{forward:0,right:0},1/60);
  assert.equal(c.message,STOPS.grove.name);
  const {subjects,obstructed}=forest;
  const v={here:'mars',journal:[],genesis:{month:0},player:{room:1},flight:{blueprint:{root:1}}};
  for (const aspect of [1.7,.46]) {
    for (const target of subjects.slice(0,4)) {
      let shots=0;
      c.watch=target;
      for (let t=0;t<16;t+=2) {
        forest.update(c,t);
        scene.updateMatrixWorld();
        aimRover(c,camera,aspect,field);
        watchSubject(c,camera,field);
        const {reason,range}=scan({camera,subjects,target,obstructed});
        if (!reason) {
          if (!shots && !c.parked) catalog(v,{...target,photo:{...target,range,thumb:'data:image/jpeg;base64,/9j/AA=='}});
          shots++;
        }
      }
      assert.ok(shots>=5,target.kind+' '+target.stage+' '+c.view+' '+shots);
      for (const batch of target.object.children) {
        assert.ok(batch.count<=batch.instanceMatrix.count);
        assert.ok(batch.instanceMatrix.array.every(Number.isFinite));
      }
    }
    switchSeat(c,field,plan);
    assert.equal(c.watch,undefined);
  }
  assert.equal(v.journal.length,3);
  const [a,b]=v.journal.at(-1).photos;
  assert.ok(comparison(v.journal.at(-1),a,b).distinct);
  study(v,{lineage:'mars-walker',a:0,b:1});
  assert.equal(forestStudy({journal:restoreJournal(v.journal,0)},'mars'),true);
  assert.equal(forestStudy(v,'proxima'),false);
  const flower=subjects[2];
  forest.update({...c,x:flower.x,z:flower.z},1);
  assert.equal(flower.behavior,'Signalling');
  forest.update({},1);
  assert.ok(subjects.every(s=>!s.object.visible));
});
