import test from 'node:test';
import assert from 'node:assert/strict';
import { PerspectiveCamera, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { createGenesis, performGenesis, restoreGenesis, GREEN } from './universe-genesis.mjs';
import { aimCity, cityCamera, cityPlan, daylight, DUSK_LENGTH, walkCity } from './universe-city-plan.mjs';

function settle() {
  const g=createGenesis();
  const order=(op,extra={})=>performGenesis(g,'mars',{op,...extra});
  order('scan',{rock:'flint'});
  order('mine',{rock:'flint',seam:0});
  order('found',{site:'tharsis'});
  return {g,order};
}

test('districts fill empty lots around the saved sites and follow the shared clock',()=>{
  const {g,order}=settle();
  const initial=cityPlan(g,'mars');
  assert.equal(initial.homes.length,1);
  assert.equal(initial.homes[0].residents,12);
  order('build',{type:'factory',plot:25});
  order('advance',{months:48});
  for (const [type,plot] of [['reactor',7],['climate',2],['observatory',5]]) order('build',{type,plot});
  order('advance',{months:120});
  const cloud=cityPlan(g,'mars');
  assert.equal(cloud.report.phase,1);
  assert.deepEqual(cloud.sites.map(s=>[s.type,s.x,s.z]),[
    ['hub',0,0],['reactor',0,-40],['climate',0,-80],['observatory',-80,-40],
  ]);
  order('advance',{months:1080});
  const final=cityPlan(g,'mars');
  assert.equal(final.report.progress,GREEN);
  assert.equal(final.growth,1);
  assert.ok(final.homes.length>cloud.homes.length);
  assert.equal(final.homes.reduce((n,h)=>n+h.residents,0),final.report.population);
  for (const h of final.homes) {
    assert.ok(final.sites.every(s=>Math.abs(s.x-h.x)>20 || Math.abs(s.z-h.z)>20));
  }
  assert.deepEqual(cityPlan(restoreGenesis(g),'mars'),final);
});

test('two separate suns sink below the Proxima skyline on desktop and phone',()=>{
  const start=daylight('proxima','sunset'),end=daylight('proxima','sunset',DUSK_LENGTH);
  assert.equal(start.twin,true);
  assert.equal(daylight('mars','sunset').twin,false);
  assert.ok(end.day===0 && end.primary[1]<-.09 && end.companion[1]<-.04);
  const camera=new PerspectiveCamera();
  for (const aspect of [390/752,1200/730]) {
    aimCity(cityCamera(),camera,aspect);
    const project=dir=>new Vector3(...dir).multiplyScalar(1900).add(camera.position).project(camera);
    const primary=project(start.primary),companion=project(start.companion);
    assert.ok(primary.x>0 && primary.x<companion.x && companion.x<.96);
    assert.ok(primary.y>.15 && companion.y<.85);
    const hub=new Vector3(-7,18,-4).project(camera);
    assert.ok(hub.x<0 && hub.x>-.95 && hub.y>-.68);
  }
});

test('walking slides along a curb, crosses at a corner and stays on the road network',()=>{
  const {g}=settle();
  const plan=cityPlan(g,'mars'),c=cityCamera('street');
  c.yaw=0;
  function move(forward,right) {
    for (let i=0;i<210;i++) walkCity(c,plan,forward,right,1/120);
  }
  move(1,0);
  assert.ok(c.z>=16.9);
  move(0,1);
  assert.ok(Math.abs(c.x-20)<.1);
  move(1,0);
  assert.ok(c.z<5);
  for (let n=0;n<7;n++) move(1,0);
  assert.equal(c.z,plan.north-3);
});
