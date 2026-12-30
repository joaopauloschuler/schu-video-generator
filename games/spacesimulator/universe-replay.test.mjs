import test from 'node:test';
import assert from 'node:assert/strict';
import { journey, journeyRecorder } from '../../src/vidgen/data/web/modules/journey.js';
import { tripRecorder } from './universe-replay.mjs';
import { STOPS, garage } from './universe-surface.mjs';
import { changeVehicle, returnToGate, roverPose, stepRover, switchSeat } from './universe-rover.mjs';
import { divePose, sendLight, stepDive } from './universe-sea.mjs';

const plan={world:'mars',month:9,north:-60};
const field={height:(x,z)=>.02*x+.01*z,wet:()=>false,frozen:false};
const sea={response:2,districtCount:11};
function recording() {
  const city={pose:roverPose(plan),plan,view:{field}};
  const v={greetings:{},journal:[{name:'private'}]};
  return {city,v,tape:tripRecorder({city,v})};
}

test('a drive, walk, dive and greeting keep ground heights, the parked car and no personal data',()=>{
  const {city,v,tape}=recording(),c=city.pose;
  tape.cut(()=>changeVehicle(c,plan));
  Object.assign(c,STOPS.lake,{travel:204,speed:4,steer:.3});
  c.watch={target:c};
  tape.step(.1);
  tape.cut(()=>switchSeat(c,field,plan));
  stepRover(c,field,plan,{forward:1,right:0},.1);
  tape.step(.1);
  tape.cut(()=>city.pose=divePose(c,sea));
  const sub=city.pose;
  for (let i=0;i<720;i++) {
    stepDive(sub,{forward:0,right:0},1/120);
    tape.step(1/120);
  }
  assert.equal(sendLight(sub,2),'match');
  tape.sample();
  tape.step(.02);
  assert.equal(sendLight(sub,4),'greet');
  v.greetings.mars={pulses:4};
  sub.litAt=sub.seconds;
  tape.sample();
  tape.step(.1);
  tape.cut(()=>city.pose=sub.shore);
  tape.cut(()=>switchSeat(c,field,plan));
  const text=JSON.stringify(tape.snapshot());
  assert.doesNotMatch(text,/journal|private|watch|playerId|explorer|message/);
  const trip=journey(JSON.parse(text));
  assert.deepEqual(trip.frames.filter(f=>f.cut).map(f=>f.mode),['rover','racer','hike','sub','hike','racer']);
  const racer=trip.at(.05),walker=trip.at(.15),dive=trip.at(.25);
  assert.equal(racer.speed,2);
  assert.equal(racer.vz,-2);
  assert.equal(racer.steer,.15);
  assert.equal(walker.mode,'hike');
  assert.ok(walker.vz < -3 && walker.vy < 0);
  assert.deepEqual(walker.parked,{mode:'racer',x:STOPS.lake.x,z:STOPS.lake.z,
    yaw:0,y:field.height(STOPS.lake.x,STOPS.lake.z),travel:204});
  assert.deepEqual(dive.parked,walker.parked);
  assert.ok(dive.vy<0 && dive.vz<0 && Math.abs(dive.dive.seconds-.05)<1e-8);
  assert.equal(trip.at(6.21).dive.matched,2);
  assert.equal(trip.at(6.21).greeting,0);
  assert.equal(trip.at(6.22).greeting,4);
  assert.equal(trip.at(6.22).dive.sent,4);
  assert.equal(trip.at(6.22).dive.districtCount,11);
  assert.equal(trip.at(6.32).z,STOPS.lake.z);
  assert.deepEqual(trip.at(.25),dive);
});

test('Retry and multiple seat changes between samples keep both sides of each jump',()=>{
  const {city,tape}=recording(),c=city.pose;
  c.z-=12;
  tape.step(.037);
  const oldZ=c.z;
  tape.cut(()=>returnToGate(c,plan));
  for (let i=0;i<2;i++) tape.cut(()=>switchSeat(c,field,plan));
  tape.step(.02);
  const trip=journey(tape.snapshot());
  assert.deepEqual(trip.frames.map(f=>f.time),[0,.037,.037,.037,.037,.057]);
  assert.deepEqual(trip.frames.map(f=>f.mode),['rover','rover','rover','hike','rover','rover']);
  assert.ok(Math.abs(trip.at(.036999).z-oldZ)<.001);
  assert.equal(trip.at(.037).z,garage(plan).z);
  assert.equal(trip.at(.037).mode,'rover');
  assert.equal(trip.at(-1).time,0);
  assert.equal(trip.at(99).time,.057);
  assert.throws(()=>trip.at(NaN),/seek time/);
  tape.reset();
  assert.equal(tape.duration,0);
  assert.equal(tape.snapshot().frames.length,1);
});

test('other games can seek by simulation time with only movement data, across yaw wrap and cuts',()=>{
  const pose={mode:'orbiter',x:0,y:400000,z:-2000,vx:0,vy:0,vz:-7800,yaw:Math.PI-.1,pitch:0};
  const tape=journeyRecorder('flight',()=>pose);
  Object.assign(pose,{yaw:-Math.PI+.1,x:20,z:-2780});
  tape.step(.1);
  tape.cut(()=>pose.x=100);
  const data=JSON.parse(JSON.stringify(tape.snapshot()));
  const trip=journey(data,'flight');
  assert.equal(trip.at(.05).x,10);
  assert.equal(trip.at(.05).z,-2390);
  assert.equal(trip.at(.05).vz,-7800);
  assert.ok(Math.abs(trip.at(.05).yaw-Math.PI)<1e-8);
  assert.equal(trip.at(.1).x,100);
  data.frames.splice(1,1);
  assert.equal(journey(data,'flight').at(.05).x,0);
  assert.equal(trip.at(.05).x,10);
  assert.throws(()=>journey(data),/scene/);
});

test('a long run retains a bounded window at 10 Hz even with a burst of cuts',()=>{
  const {tape}=recording();
  for (let i=0;i<130*120;i++) tape.step(1/120);
  const data=tape.snapshot();
  assert.equal(data.frames.length,1201);
  assert.equal(data.frames[0].time,0);
  assert.equal(journey(data).duration,120);
  for (let i=0;i<2200;i++) tape.cut(()=>{});
  assert.equal(tape.snapshot().frames.length,2048);
  assert.equal(tape.duration,0);
});

test('invalid or unbounded recordings fail before sampling',()=>{
  const {tape,city}=recording();
  tape.step(.1);
  tape.cut(()=>city.pose=divePose(city.pose,sea));
  const data=tape.snapshot();
  for (const bad of [null,{}, {...data,version:99}, {...data,scene:'unknown'}, {...data,frames:[]},
    {...data,frames:Array(2049).fill(data.frames[0])}]) assert.throws(()=>journey(bad),/vidgen\/journey/);
  const [start,drive,sub]=data.frames;
  for (const bad of [{time:-1},{time:121},{time:NaN},{time:0},{cut:1},{x:Infinity},{pitch:null},{yaw:1e30},
    {x:1001},{vz:-1001},{vy:'2'},{mode:'sub'},{journal:[]},{steer:2},{greeting:6},{travel:1e20},{parked:sub.parked}]) {
    assert.throws(()=>journey({...data,frames:[start,{...drive,...bad}]}),/frame 1/);
  }
  for (const bad of [{cut:false},{time:.05},{parked:null},{parked:{...sub.parked,x:NaN}},
    {dive:{...sub.dive,litAt:100}},{dive:{...sub.dive,sent:9}}]) {
    assert.throws(()=>journey({...data,frames:[start,drive,{...sub,...bad}]}),/frame 2/);
  }
});
