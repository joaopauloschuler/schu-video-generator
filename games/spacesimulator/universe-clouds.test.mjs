import test from 'node:test';
import assert from 'node:assert/strict';
import { STEP } from './yard-flight.mjs';
import { BASIN, PLUMES, cloudFlight, followGrazer, grazerRange, stepClouds, OBSERVE_SECONDS } from './universe-cloud-flight.mjs';
import { grazerGeometry } from './universe-grazers.mjs';

function fly(s,seconds,input={}) {
  for (let i=0;i<Math.round(seconds/STEP);i++) stepClouds(s,input,STEP);
}

test('the Cirrus collectors climb faster in a spore column than in a cold hollow',()=>{
  const hot=Object.assign(cloudFlight(),PLUMES[0],{y:47});
  const cold=Object.assign(cloudFlight(),{x:-120,y:47,z:-55});
  for (const s of [hot,cold]) fly(s,.8,{up:1});
  assert.ok(hot.vy>cold.vy && cold.vy>0);
  assert.ok(hot.flight.readings.contra.availableKW>cold.flight.readings.contra.availableKW);
  assert.ok(hot.air.temperatureK>cold.air.temperatureK);
  assert.ok(hot.flight.readings.contra.outputKW>cold.flight.readings.contra.outputKW);
  assert.equal(hot.flight.readings.thrustN,0);
});

test('follow closes to feeding distance, then can move to a calf and watch it too',()=>{
  const s=cloudFlight();
  s.follow=true;
  fly(s,4);
  assert.ok(grazerRange(s).range<32);
  assert.equal(s.herd[0].behavior,'Feeding');
  fly(s,4);
  assert.equal(s.observed.adult,OBSERVE_SECONDS);
  s.target=1;
  fly(s,32);
  assert.equal(s.observed.calf,OBSERVE_SECONDS);
  assert.ok(grazerRange(s).range<25);
  assert.equal(s.flight.fuelKg[s.tank],cloudFlight().flight.fuelKg[s.tank]);
});

test('looking away during pursuit pauses observation and Follow recentres the camera',()=>{
  const s=cloudFlight();
  followGrazer(s);
  s.orbit=Math.PI;
  fly(s,8);
  assert.equal(s.observed.adult,0);
  assert.ok(Math.abs(grazerRange(s).turn)<.27);
  followGrazer(s,1);
  assert.equal(s.target,1);
  assert.equal(s.orbit,0);
});

test('jets scatter nearby grazers and consume the loaner tank, quiet flight lets the herd recover',()=>{
  const s=cloudFlight();
  s.jets=true;
  fly(s,.5);
  assert.equal(s.herd[0].behavior,'Scattering');
  assert.equal(s.herd.at(-1).fear,0);
  assert.ok(s.flight.readings.thrustN>0 && s.flight.readings.contra.liftN===0);
  assert.ok(s.flight.fuelKg[s.tank]<cloudFlight().flight.fuelKg[s.tank]);
  s.flight.fuelKg[s.tank]=.1;
  fly(s,5);
  assert.equal(s.jets,false);
  assert.equal(s.herd[0].fear,0);
  assert.ok(s.flight.readings.contra.outputKW>0);
});

test('manual flight overrides pursuit, respects the storm wall and can rejoin the herd',()=>{
  const s=cloudFlight();
  s.follow=true;
  fly(s,20,{right:-1});
  assert.equal(s.follow,false);
  assert.ok(s.edge && s.x<0);
  assert.ok(Math.hypot(s.x-BASIN.x,s.z-BASIN.z)<=BASIN.radius+.001);
  assert.equal(s.observed.adult,0);
  s.follow=true;
  fly(s,38);
  assert.ok(grazerRange(s).range<32);
});

test('the shared skin has a complete articulation map and over 35 m wingspan',()=>{
  const mesh=grazerGeometry();
  mesh.computeBoundingBox();
  const {position,normal,anatomy}=mesh.attributes;
  for (const a of [position,normal,anatomy]) {
    assert.equal(a.count,position.count);
    assert.ok(a.array.every(Number.isFinite));
  }
  assert.ok(mesh.boundingBox.max.x-mesh.boundingBox.min.x>35);
  assert.ok(mesh.index.array.every(i=>i<position.count));
});
