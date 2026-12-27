import test from 'node:test';
import assert from 'node:assert/strict';
import { Group,PerspectiveCamera,Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { aimCity,cityCamera,daylight } from './universe-city-plan.mjs';
import { planetWorks,solarWorks } from './universe-heavens.mjs';
import { stellarReport } from './universe-stellar.mjs';
import { surfaceField,INLET,STOPS } from './universe-surface.mjs';
import { contraPerformance } from './yard-contra.mjs';

function projects(month,target='lake') {
  return stellarReport({stellar:[
    {type:'swarm',beams:['industry','climate','launches'],start:2},
    {type:'ring',course:'coast',start:2},
    {type:'reservoir',course:'coast',start:2},
    {type:'mirror',target,start:2},
  ]},month);
}

test('winter irrigation, targeted thaw, ring shade and climate power reach the same flight sample',()=>{
  const plan={world:'mars',site:'tharsis',north:-60,south:20,west:-20,east:20,growth:0};
  const field=(month,target)=>surfaceField({...plan,month,report:{phase:0,stellar:projects(month,target)}},
    ()=>[.5,.5,.5,.5]);
  const air=(f,p=INLET)=>f.air(p.x,0,p.z);
  const before=field(2),water=field(38),ice=field(50),warm=field(62),other=field(62,'grove');
  assert.equal(air(before).weather,'Clear');
  assert.equal(air(water).weather,'Snow');
  assert.equal(ice.temp,water.temp-3);
  assert.ok(ice.frozen && other.frozen && !warm.frozen);
  assert.equal(air(warm).weather,'Rain');
  assert.ok(!warm.frozenAt(INLET.x,INLET.z) && warm.frozenAt(STOPS.grove.x,STOPS.grove.z));
  assert.equal(warm.temp,ice.temp+30);
  assert.equal(field(122).temp,warm.temp+2);
  const power=f=>contraPerformance(air(f)).availableKW;
  assert.ok(power(warm)>power(other) && power(water)>power(ice));
  assert.ok(air(other,STOPS.grove).temperatureK>air(warm,STOPS.grove).temperatureK);
});

test('construction grows across the primary and completed comets leave both sky passes',()=>{
  const root=new Group(),camera=new PerspectiveCamera();
  aimCity(cityCamera('deck'),camera,1.6);
  const sun=new Vector3(...daylight('proxima','sunset').primary).normalize();
  for (const orbital of [true,false]) {
    let prior=-1;
    for (const month of [2,26,62,122,182]) {
      const report=projects(month);
      const solar=solarWorks(root,report.swarm,!orbital);
      solar.update(sun,orbital?.044:.087,13,orbital?null:camera.position);
      const works=planetWorks(root,report,null,orbital);
      works.turn(13);
      root.updateMatrixWorld();
      let comets=0,panels=0;
      root.traverse(o=>{
        assert.ok(o.matrixWorld.elements.every(Number.isFinite));
        if (o.isPoints) comets++;
      });
      solar.object.traverse(o=>{ if (o.isInstancedMesh) panels+=o.count; });
      assert.ok(panels>prior);
      prior=panels;
      assert.equal(comets,month<38?2:0);
      if (!orbital) {
        const pt=solar.object.position.clone().project(camera);
        assert.ok(pt.x>0 && pt.x<.36 && pt.y>0 && pt.y<.6);
      }
      works.dispose();
      solar.dispose();
      assert.equal(root.children.length,0);
    }
  }
});
