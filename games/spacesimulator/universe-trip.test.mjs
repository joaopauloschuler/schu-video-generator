import test from 'node:test';
import assert from 'node:assert/strict';
import { driver,park,reboard } from '../shared/vehicle-transfer.mjs';
import { createVoyage,createVoyageSession,performVoyage,STEP } from './universe-voyage.mjs';
import { travelTo } from './universe-travel.mjs';
import { planLake } from './universe-lake.mjs';
import { glassLakeVoyage } from './universe-voyage.test-helper.mjs';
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
  let writes=0;
  const storage=()=>({getItem:key=>files.get(key)??null,setItem(key,value){writes++;files.set(key,value);}});
  return {files,open:initial=>createVoyageSession(storage,{initial}),get writes(){return writes;}};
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

test('a Mars trip resumes guidance and a hike, dives, reloads and boards at the same spot',()=>{
  const {files,open}=memory();
  const session=open(glassLakeVoyage), {store}=session;
  const v=planLake(session).launch();
  assert.equal(v.here,'mars');
  assert.ok(v.genesis.colonies.mars);
  let c=resumeTrip(v.trip,plan,field,2);
  assert.equal(range(c,garage(plan)),0);
  assert.equal(c.stop,'lake');
  assert.equal(c.yaw,0);
  const reload=()=>{
    assert.ok(store.save({...v,trip:tripCheckpoint(c)}));
    return resumeTrip(open().voyage.trip,plan,field,2);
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
  const stale=open();
  session.update(next=>{travelTo(next,'moon',{confirmed:true});});
  assert.equal(open().voyage.here,'moon');
  assert.equal(open().voyage.operations.active,null);
  assert.throws(()=>stale.update(next=>{next.trip=null;}),/tab/);
  const back=planLake(open()).launch(true);
  assert.deepEqual(back.trip,midDive);
  assert.deepEqual(back.operations.active,{kind:'glass-lake',id:'glass-lake',here:'mars'});
  assert.deepEqual([...files.keys()],['schu-space-simulator/universe']);
});

test('Glass Lake quotes a real crossing, mines Flint and pays for one settlement on the existing ship',()=>{
  const device=memory(), {files,open}=device;
  const session=open(), original=session.voyage, before=structuredClone(original);
  const offer=planLake(session);
  assert.deepEqual(original,before);
  assert.equal(original.here,'earth');
  assert.match(offer.plan.label,/Earth → Mars.*months.*kg fuel/);
  assert.deepEqual(offer.steps.slice(0,2),['Survey Flint','Mine ore on Flint · 2 months']);
  assert.match(offer.steps[2],/Borealis Shelf.*12 settlers/);
  assert.throws(()=>offer.launch(),/Confirm/);
  assert.equal(files.size,0);
  const v=offer.launch(true);
  assert.equal(device.writes,1);
  assert.deepEqual(open().voyage.trip,roverPose(cityPlan(v.genesis,'mars')));
  assert.equal(v.genesis.month,offer.plan.months+2);
  assert.equal(v.genesis.hold.ore,4);
  assert.equal(v.genesis.colonists,0);
  assert.equal(v.genesis.colonies.mars.population,12);
  const fuel=v=>Object.values(v.flight.fuelKg).reduce((sum,n)=>sum+n,0);
  assert.ok(offer.plan.burnKg>0 && Math.abs(fuel(original)-fuel(v)-offer.plan.burnKg)<1e-6);
  assert.deepEqual(original.flight.blueprint,v.flight.blueprint);
  assert.throws(()=>offer.launch(true),/changed/);
  const local=planLake(open());
  assert.equal(local.needsConfirmation,false);
  assert.deepEqual(local.launch(),v);
  assert.equal(device.writes,1);
});

test('landing with ore, parking another mission, quota and stale offers do not duplicate or lose resources',()=>{
  const {files,open}=memory(), session=open(()=>createVoyage());
  session.update(v=>{
    for (const command of [{op:'scan',rock:'cinder'},{op:'mine',rock:'cinder',seam:0}]) {
      performVoyage(v,{op:'genesis',command});
    }
    travelTo(v,'mars',{confirmed:true});
    v.operations.active={kind:'campaign',id:'mars',here:'mars'};
    v.operations.progress.mars={attempts:1,completed:0};
  });
  const stale=planLake(open());
  assert.equal(stale.steps.length,1);
  assert.ok(stale.plan.local && stale.plan.park);
  assert.throws(()=>stale.launch(),/Confirm/);
  const before=open().voyage;
  const write=files.set;
  files.set=()=>{throw Error('quota');};
  assert.throws(()=>planLake(session).launch(true),/save/);
  assert.deepEqual(open().voyage,before);
  files.set=write;
  const v=planLake(session).launch(true);
  assert.equal(v.genesis.month,before.genesis.month);
  assert.equal(v.genesis.hold.ore,8);
  assert.deepEqual(v.operations.progress,before.operations.progress);
  assert.throws(()=>stale.launch(true),/tab/);
});

test('Glass Lake refuses an empty seat, alarm and transit, and saves an arrival blackout before descent',()=>{
  for (const action of [{op:'leave'},{op:'drill',kind:'breach'},{op:'depart',to:'moon'}]) {
    const {open,files}=memory(), session=open();
    performVoyage(session.voyage,action);
    assert.throws(()=>planLake(session),/helm|alarm|arrival/);
    assert.equal(files.size,0);
  }
  const {open}=memory(), session=open(glassLakeVoyage);
  session.update(v=>{
    travelTo(v,'earth',{confirmed:true});
    v.events.breach=true;
  });
  const result=planLake(session).launch(true);
  assert.equal(result.here,'mars');
  assert.equal(result.operations.active,null);
  assert.equal(open().voyage.incident.kind,'blackout');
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
