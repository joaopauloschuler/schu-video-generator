import test from 'node:test';
import assert from 'node:assert/strict';
import { PerspectiveCamera, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { createGenesis, performGenesis, restoreGenesis, GREEN } from './universe-genesis.mjs';
import { createVoyage, performVoyage } from './universe-voyage.mjs';
import { CONCOURSE, doorway, streetLife } from './universe-city-life.mjs';
import { aimCity, cityCamera, cityPlan, daylight, deckLens, DUSK_LENGTH, walkCity } from './universe-city-plan.mjs';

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

test('observation deck frames the whole gate, landing pad and both suns through the glass',()=>{
  const camera=new PerspectiveCamera();
  const pose=cityCamera('deck',{x:-80,z:-80});
  for (const aspect of [360/812,390/752,1024/768,1200/730,844/390]) {
    aimCity(pose,camera,aspect);
    const {width,height}=deckLens(aspect);
    const through=(x,y)=>new Vector3(x*width,y*height,-2.55).applyAxisAngle(new Vector3(0,1,0),pose.yaw)
      .add(camera.position).project(camera);
    const top=through(0,.84),base=through(0,-1.04),left=through(-1.87,0),right=through(1.87,0);
    assert.ok(left.x> -1 && right.x<1 && base.y> -1 && top.y<1);
    for (const [x,y,z] of [[-20,48,-4],[-7,61,-4],[7,0,6]]) {
      const pt=new Vector3(x,y,z).project(camera);
      assert.ok(left.x<pt.x && pt.x<right.x && base.y<pt.y && pt.y<top.y);
    }
    for (const t of [0,4,8,12]) {
      const {primary,companion}=daylight('proxima','sunset',t);
      const sky=d=>new Vector3(...d).multiplyScalar(1900).add(camera.position).project(camera);
      const a=sky(primary),b=sky(companion);
      const unit=1/Math.tan(camera.fov*Math.PI/360);
      assert.ok(a.x>0 && a.x<b.x && b.x+.037*unit/aspect<right.x);
      assert.ok(a.y+.09*unit<top.y && b.y+.037*unit<top.y);
    }
  }
});

test('turning and zooming inside the deck keep the same eye point',()=>{
  const camera=new PerspectiveCamera(),pose=cityCamera('deck');
  aimCity(pose,camera,1.6);
  const eye=camera.position.clone(),fov=camera.fov,forward=camera.getWorldDirection(new Vector3());
  pose.yaw+=Math.PI;
  pose.zoom=.5;
  aimCity(pose,camera,1.6);
  assert.deepEqual(camera.position,eye);
  assert.ok(camera.fov<fov);
  assert.ok(camera.getWorldDirection(new Vector3()).dot(forward)<-.98);
});

test('walk through the three doors on the original hub plot and back out to the crossing',()=>{
  const {g}=settle();
  const plan=cityPlan(g,'mars');
  for (const room of CONCOURSE) {
    const c={...cityCamera('street'),yaw:0,z:22.97,x:room.x};
    assert.equal(doorway(c),room);
    assert.equal(doorway({...c,lift:1}),undefined);
    for (let i=0;i<250;i++) walkCity(c,plan,1,0,1/60);
    assert.equal(c.room,room.id);
    assert.ok(c.z<=12.2 && c.z>=9.8);
    assert.equal(doorway(c),undefined);
    for (let i=0;i<150;i++) walkCity(c,plan,-1,0,1/60);
    assert.equal(c.room,undefined);
    assert.ok(c.z>17);
    assert.equal(doorway(c),room);
  }
});

test('the local shuttle stops short of a walker, then continues along its own lane',()=>{
  const {g}=settle();
  const plan=cityPlan(g,'mars');
  const life=streetLife(plan);
  assert.equal(life.people.length,7);
  const shuttle=life.cars[1];
  const player={view:'street',x:shuttle.x-6,z:shuttle.z};
  for (let i=0;i<90;i++) life.step(.025,player);
  assert.ok(shuttle.braking && shuttle.speed<.1);
  assert.ok(Math.abs(shuttle.x-player.x-2.6)<.1);
  for (let i=0;i<1200;i++) life.step(.025);
  assert.ok(shuttle.stride>40);
  assert.ok(life.people.every(p=>p.stride>15 && p.x>=plan.west-3.1 && p.z<=plan.south+3.1));
});

test('the field lab accepts a contrasting pair from an away crew member',()=>{
  const v=createVoyage();
  v.here='mars';
  v.genesis=settle().g;
  const lineage='wild',kind='Cliff finch';
  performVoyage(v,{op:'leave'});
  v.player.room=v.flight.blueprint.parts.find(p=>p.type==='cargo').id;
  for (const stage of ['chick','adult']) performVoyage(v,{op:'sighting',lineage,kind,
    photo:{location:'Mesa',range:4,pressure:.3,stage,behavior:'Resting',thumb:'data:image/jpeg;base64,/9j/AA=='}});
  const action={op:'study',lineage,a:0,b:1};
  assert.throws(()=>performVoyage(v,action));
  assert.throws(()=>performVoyage(v,{...action,settlement:'proxima'}));
  performVoyage(v,{...action,settlement:'mars'});
  assert.equal(v.journal[0].studied,true);
});

test('the glass lift descends into the same street view and shuttles yield at the crossing',()=>{
  const plan=cityPlan(settle().g,'mars');
  const camera=new PerspectiveCamera(),c=cityCamera('street');
  c.lift=2.7;
  aimCity(c,camera,1.4);
  assert.equal(camera.position.y,34);
  c.lift=0;
  aimCity(c,camera,1.4);
  assert.ok(camera.position.y<2.1);
  const life=streetLife(plan);
  let yielding=false;
  for (let i=0;i<480;i++) {
    life.step(.04);
    for (const car of life.cars) {
      if (Math.abs(car.z-20)>1.35) continue;
      for (const p of life.people) {
        if (Math.abs(p.z-car.z)>1.12) continue;
        assert.ok(Math.abs(car.x-p.x)>1.91);
        if (car.braking && Math.abs(car.x-p.x)<4) yielding=true;
      }
    }
  }
  assert.ok(yielding);
});
