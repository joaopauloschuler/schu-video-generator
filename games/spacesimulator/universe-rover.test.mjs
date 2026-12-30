import test from 'node:test';
import assert from 'node:assert/strict';
import { PerspectiveCamera,Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { surfaceField,garage,range,STOPS,VENT,INLET,WATER,nearTrail } from './universe-surface.mjs';
import { aimRover,checkGround,roverPose,stepRover,switchSeat,guideRover } from './universe-rover.mjs';

const plan={world:'mars',site:'tharsis',month:2,north:-60,south:20,west:-20,east:20,growth:0,report:{phase:0}};
const sample=(x,z)=>[.5+.25*Math.sin(14*x),.53,.5+.19*Math.cos(47*z),.39];
const winter=surfaceField(plan,sample),summer=surfaceField({...plan,month:7},sample);
const step=(c,field,forward=0,right=0)=>stepRover(c,field,plan,{forward,right},1/60);

test('rendered triangle, wheels and walking share a surface as the ice thaws',()=>{
  const {positions:v,n}=winter;
  const vertex=k=>new Vector3().fromArray(v,k*3);
  const k=39*(n+1)+63;
  const a=vertex(k),b=vertex(k+1),c=vertex(k+n+1),d=vertex(k+n+2);
  for (const p of [a,d]) {
    const at=p.clone().add(b).add(c).multiplyScalar(1/3);
    assert.ok(Math.abs(at.y-winter.bed(at.x,at.z))<1e-5);
  }
  assert.equal(winter.height(0,0),0);
  assert.equal(winter.height(INLET.x,INLET.z),WATER);
  assert.ok(winter.bed(INLET.x,INLET.z)<WATER);
  assert.ok(winter.frozen&&!summer.frozen);
  assert.ok(winter.height(STOPS.pass.x,STOPS.pass.z)>50);
  const rover=Object.assign(roverPose(plan),INLET);
  switchSeat(rover,winter,plan);
  checkGround(rover,summer,plan);
  assert.equal(rover.view,'rover');
  assert.equal(range(rover,garage(plan)),0);
});

for (const id of ['rover','racer']) test(id+' follows all four guided trails and waits for the driver',()=>{
  const c=roverPose(plan,id);
  for (const stop of Object.keys(STOPS)) {
    c.stop=stop;
    guideRover(c);
    for (let i=0;i<3600&&c.route.length;i++) {
      step(c,summer);
      assert.ok(nearTrail(c),stop);
    }
    assert.equal(c.message,STOPS[stop].name);
    assert.ok(range(c,STOPS[stop])<2);
    assert.equal(c.speed,0);
    const parked={...c};
    switchSeat(c,summer,plan);
    assert.equal(c.view,'hike');
    for (let i=0;i<5;i++) step(c,summer,1);
    switchSeat(c,summer,plan);
    assert.equal(c.view,'rover');
    assert.equal(c.vehicleId,id);
    assert.equal(range(parked,c),0);
  }
});

test('manual control cancels guidance, retains momentum on ice and stops before open water',()=>{
  const c=roverPose(plan);
  guideRover(c);
  step(c,winter,1);
  assert.deepEqual(c.route,[]);
  const ice=Object.assign(roverPose(plan),INLET,{speed:10}),dry={...c,speed:10};
  for (let i=0;i<32;i++) {
    step(ice,winter,0,1);
    step(dry,winter,0,1);
  }
  assert.ok(ice.speed>dry.speed && Math.abs(ice.slip)>Math.abs(dry.slip));
  for (let i=0;i<750;i++) step(c,summer,1);
  assert.ok(!summer.wet(c.x,c.z));
  assert.match(c.message,/Open water/);
  assert.equal(c.speed,0);
});

test('temperature, weather and available air respond to altitude, climate and the vent',()=>{
  const ambient=summer.air(0,0,0),high=summer.air(0,1901,0);
  assert.equal(high.weather,'Clear');
  assert.equal(ambient.weather,'Storm');
  assert.ok(ambient.densityKgM3>high.densityKgM3 && ambient.temperatureK>high.temperatureK);
  assert.ok(winter.air(VENT.x,2,VENT.z).temperatureK>ambient.temperatureK+40);
  assert.equal(winter.air(0,0,0).weather,'Clear');
  const green=surfaceField({...plan,world:'proxima',month:1,growth:1,report:{phase:4}},sample);
  assert.equal(green.air(0,0,0).weather,'Rain');
  assert.ok(green.air(0,0,0).densityKgM3>ambient.densityKgM3);
  assert.equal(green.air(0,521,0).weather,'Snow');
});

test('chase camera keeps the chassis in frame and the walker on the ground',()=>{
  const c=roverPose(plan),camera=new PerspectiveCamera();
  for (const aspect of [.47,1.6,2.17]) {
    aimRover(c,camera,aspect,winter);
    for (const x of [-1.69,1.69]) {
      const p=new Vector3(c.x+x,winter.height(c.x,c.z)+.4,c.z+2.2).project(camera);
      assert.ok(Math.abs(p.x)<.93 && Math.abs(p.y)<.88);
    }
  }
  switchSeat(c,winter,plan);
  aimRover(c,camera,1.6,winter);
  assert.equal(camera.position.y,winter.height(c.x,c.z)+1.77);
});
