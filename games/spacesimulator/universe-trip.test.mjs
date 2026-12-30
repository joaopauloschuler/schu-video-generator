import test from 'node:test';
import assert from 'node:assert/strict';
import { driver,park,reboard } from '../shared/vehicle-transfer.mjs';
import { createVoyage,createVoyageStore,glassLakeVoyage,STEP } from './universe-voyage.mjs';
import { cityPlan } from './universe-city-plan.mjs';
import { garage,range,STOPS,surfaceField } from './universe-surface.mjs';
import {
  atGate,changeVehicle,guideRover,parkingPose,returnToGate,roverPose,sprintCue,stepRover,switchSeat,
} from './universe-rover.mjs';
import { canDive,divePose,seaHabitat,stepDive } from './universe-sea.mjs';
import { resumeTrip,tripCheckpoint } from './universe-trip.mjs';

const plan=cityPlan(glassLakeVoyage().genesis,'mars');
const field=surfaceField(plan,()=>[.5,.5,.5,.5]);
const sea=seaHabitat(plan,field,2);
const idle={forward:0,right:0};
function memory() {
  const files=new Map();
  const storage=()=>({getItem:key=>files.get(key)??null,setItem:(key,value)=>files.set(key,value)});
  return {files,regular:()=>createVoyageStore(storage),trip:()=>createVoyageStore(storage,{glassLake:true})};
}

test('parking keeps the same player and vehicle across a second seat and enforces boarding distance',()=>{
  const rider=driver('pilot','cart-7'),spot={tile:9,heading:14};
  const walker=park(rider,spot);
  const passenger=park(walker,{tile:44},'boat-1');
  assert.deepEqual(passenger.parked,{...spot,vehicleId:'cart-7'});
  assert.equal(passenger.playerId,rider.playerId);
  assert.equal(reboard(passenger,1,5),null);
  assert.equal(reboard(walker,5.1,5),null);
  assert.deepEqual(reboard(walker,5,5),{...rider,...spot});
});

test('a separately saved Mars trip resumes guidance and a hike, dives, reloads and boards at the same spot',()=>{
  const {files,regular,trip}=memory();
  const voyage=createVoyage();
  assert.ok(regular().save(voyage));
  const before=[...files.entries()][0];
  const store=trip(),v=glassLakeVoyage();
  assert.equal(v.here,'mars');
  assert.ok(v.genesis.colonies.mars);
  let c=resumeTrip(v.trip,plan,field,2);
  assert.equal(range(c,garage(plan)),0);
  assert.equal(c.stop,'lake');
  assert.equal(c.yaw,0);
  const reload=()=>{
    assert.ok(store.save({...v,trip:c}));
    return resumeTrip(trip().voyage.trip,plan,field,2);
  };
  guideRover(c);
  for (let i=0;i<60;i++) stepRover(c,field,plan,idle,STEP);
  c=reload();
  assert.equal(c.route.length,2);
  for (let i=0;i<30/STEP && c.route.length;i++) stepRover(c,field,plan,idle,STEP);
  assert.ok(canDive(c));
  c.yaw=.22;
  const spot=parkingPose(c);
  switchSeat(c,field,plan);
  stepRover(c,field,plan,{forward:1,right:0},STEP);
  const standing=parkingPose(c);
  c=reload();
  assert.equal(c.view,'hike');
  assert.ok(canDive(c));
  c=divePose(c,sea);
  for (let i=0;i<90;i++) stepDive(c,idle,STEP);
  c.watch={scene:c};
  const midDive=tripCheckpoint(c);
  c=reload();
  assert.deepEqual(tripCheckpoint(c),midDive);
  assert.equal(c.vehicleId,'sub');
  assert.equal(c.sea.response,2);
  assert.equal(c.watch,undefined);
  assert.deepEqual(parkingPose(c.shore),standing);
  c=c.shore;
  switchSeat(c,field,plan);
  assert.deepEqual(parkingPose(c),spot);
  assert.equal(c.vehicleId,'rover');
  const stale=trip();
  assert.ok(store.save(glassLakeVoyage(),{replace:true}));
  assert.equal(trip().voyage.trip,null);
  assert.equal(stale.save(stale.voyage),false);
  assert.equal(files.size,2);
  assert.equal(files.get(before[0]),before[1]);
  assert.deepEqual(regular().voyage,voyage);
});

test('a direct launch parks a rolling rover and returns the driver without drift',()=>{
  const c={...roverPose(plan),...STOPS.lake,speed:.15,slip:.75,steer:.5,yaw:-1.28};
  const spot=parkingPose(c);
  const dive=divePose(c,sea);
  assert.deepEqual(parkingPose(dive.parked),spot);
  const {shore}=resumeTrip(tripCheckpoint(dive),plan,field,2);
  assert.equal(shore.vehicleId,'rover');
  stepRover(shore,field,plan,idle,STEP);
  assert.deepEqual(parkingPose(shore),spot);
});

test('missing or damaged positions and blocked parking recover to the north gate',()=>{
  const c={...roverPose(plan),...STOPS.lake};
  switchSeat(c,field,plan);
  const dive=divePose(c,sea);
  for (const bad of [undefined,{...c,x:NaN},{...c,stop:'constructor'},{...c,playerId:'other'},
    {...c,parked:{...c.parked,z:-920}},{...dive,y:-100},{...dive,vz:Infinity},{...dive,matched:7}]) {
    assert.deepEqual(resumeTrip(bad,plan,field,2),roverPose(plan));
  }
  const obstructed={...field,blocked:(x,z)=>range({x,z},c.parked)<1};
  const recovered=resumeTrip(dive,plan,obstructed,2);
  assert.equal(range(recovered,garage(plan)),0);
  assert.equal(recovered.vehicleId,'rover');
  assert.equal(recovered.parked,null);
});

test('only a stationary driver at the gate can choose the car or swap back',()=>{
  const c=roverPose(plan);
  const {sprint,best,...legacy}=c;
  assert.deepEqual(tripCheckpoint(legacy),c);
  for (const changes of [{speed:.1},{slip:.02},{z:c.z-4},{route:[STOPS.lake]}]) {
    const moving={...c,...changes};
    changeVehicle(moving,plan);
    assert.equal(moving.vehicleId,'rover');
  }
  switchSeat(c,field,plan);
  changeVehicle(c,plan);
  assert.equal(c.vehicleId,null);
  switchSeat(c,field,plan);
  changeVehicle(c,plan);
  assert.equal(c.vehicleId,'racer');
  changeVehicle(c,plan);
  assert.deepEqual(c,roverPose(plan));
});

test('manual acceleration starts the sprint, braking in the box finishes it and retry keeps the best',()=>{
  let c=roverPose(plan,'racer');
  const rover=roverPose(plan);
  const tick=(pose,forward)=>stepRover(pose,field,plan,{forward,right:0},STEP);
  tick(c,0);
  assert.equal(c.sprint.seconds,0);
  for (let i=0;i<3.3/STEP;i++) { tick(c,1); tick(rover,1); }
  assert.ok(c.speed>rover.speed && c.speed>40);
  const checkpoint=tripCheckpoint(c);
  c=resumeTrip(checkpoint,plan,field,2);
  assert.deepEqual(tripCheckpoint(c),checkpoint);
  const cue=()=>sprintCue(c,false,field.air(c.x,field.height(c.x,c.z),c.z));
  for (let i=0;i<4/STEP && !cue().startsWith('Brake ·');i++) tick(c,1);
  assert.match(cue(),/^Brake ·/);
  for (let i=0;i<.2/STEP;i++) tick(c,1);
  for (let i=0;i<4/STEP;i++) tick(c,-1);
  assert.ok(c.sprint.finished && canDive(c));
  const time=c.sprint.seconds;
  assert.equal(c.best,time);
  assert.ok(time>5 && time<10);
  const spot=parkingPose(c);
  const dive=divePose(c,sea);
  assert.equal(dive.parked.vehicleId,'racer');
  c=resumeTrip(dive,plan,field,2).shore;
  tick(c,0);
  assert.equal(c.vehicleId,'racer');
  assert.deepEqual(parkingPose(c),spot);
  assert.equal(c.sprint.seconds,time);
  returnToGate(c,plan);
  assert.ok(atGate(c,plan));
  assert.equal(c.best,time);
  assert.equal(c.sprint.seconds,0);
  assert.equal(c.sprint.finished,false);
  tick(c,1);
  guideRover(c);
  tick(c,0);
  tick(c,1);
  assert.equal(c.sprint,null);
  assert.equal(c.best,time);
});

test('after an overshoot the driver can reverse into the box and hold the opposite brake to park',()=>{
  const c=roverPose(plan,'racer');
  c.z=STOPS.lake.z-2.5;
  c.speed=5;
  c.sprint.seconds=8;
  const tick=forward=>stepRover(c,field,plan,{forward,right:0},STEP);
  const cue=()=>sprintCue(c,false,field.air(c.x,field.height(c.x,c.z),c.z));
  for (let i=0;i<1/STEP;i++) tick(-1);
  assert.equal(c.speed,0);
  assert.equal(c.sprint.finished,false);
  assert.match(cue(),/Release S/);
  tick(0);
  assert.match(cue(),/Reverse/);
  for (let i=0;i<1/STEP && !cue().startsWith('Stop here');i++) tick(-1);
  assert.ok(c.speed<0);
  assert.match(cue(),/Stop here · W/);
  for (let i=0;i<2/STEP;i++) tick(1);
  assert.ok(c.sprint.finished && canDive(c));
  assert.equal(c.speed,0);
  tick(0);
  tick(1);
  assert.ok(c.speed>0);
  assert.equal(c.sprint,null);
});

test('a launch short of the finish cannot resume the sprint on shore',()=>{
  const c=roverPose(plan,'racer');
  c.z=STOPS.lake.z+13;
  c.sprint.seconds=8;
  const dive=divePose(c,sea);
  const {shore}=resumeTrip(dive,plan,field,2);
  assert.equal(shore.sprint,null);
  assert.equal(shore.best,null);
  assert.deepEqual(parkingPose(shore),parkingPose(c));
});

test('guide and getting out cancel timing, the parked car survives a hike and underwater reload',()=>{
  const c=roverPose(plan,'racer');
  stepRover(c,field,plan,{forward:1,right:0},STEP);
  switchSeat(c,field,plan);
  switchSeat(c,field,plan);
  assert.equal(c.sprint,null);
  returnToGate(c,plan);
  stepRover(c,field,plan,{forward:1,right:0},STEP);
  guideRover(c);
  for (let i=0;i<30/STEP && c.route.length;i++) stepRover(c,field,plan,idle,STEP);
  assert.ok(canDive(c));
  assert.equal(c.sprint,null);
  assert.equal(c.best,null);
  const spot=parkingPose(c);
  switchSeat(c,field,plan);
  const parked=tripCheckpoint(c);
  const dive=resumeTrip(divePose(parked,sea),plan,field,2);
  assert.equal(dive.parked.vehicleId,'racer');
  assert.equal(dive.vehicleId,'sub');
  assert.deepEqual(dive.shore,parked);
  const blocked={...field,blocked:(x,z)=>range({x,z},spot)<2};
  const recovered=resumeTrip(dive,plan,blocked,2);
  assert.ok(atGate(recovered,plan));
  assert.equal(recovered.vehicleId,'racer');
  switchSeat(dive.shore,field,plan);
  assert.equal(dive.shore.vehicleId,'racer');
  assert.deepEqual(parkingPose(dive.shore),spot);
  assert.equal(tripCheckpoint({...c,parked:{...c.parked,vehicleId:'sub'}}),null);
  assert.equal(tripCheckpoint({...c,sprint:{seconds:1,finished:false}}),null);
  const damaged={...dive.shore,sprint:{seconds:NaN,finished:false}};
  assert.equal(tripCheckpoint(damaged),null);
});
