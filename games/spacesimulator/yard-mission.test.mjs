import test from 'node:test';
import assert from 'node:assert/strict';
import { boardCourse, continuation } from './voyage-board.mjs';
import { createVoyage, createVoyageSession, objective, performVoyage } from './universe-voyage.mjs';
import { travelTo } from './universe-travel.mjs';
import { edit, starter, stats } from './yard-blueprint.mjs';
import { COURSES } from './yard-course.mjs';
import { earthDeployments } from './yard-deployment.mjs';
import { expeditionPilot } from './yard-expedition-guidance.mjs';
import { STEP, impact, inspectFlight } from './yard-flight.mjs';
import { prepareTrial } from './yard-mission.mjs';

function hangar(initial) {
  const files=new Map();
  const disk={getItem:key=>files.get(key) ?? null,setItem:(key,text)=>files.set(key,text)};
  const open=()=>createVoyageSession(()=>disk,{initial});
  return {files,open,s:open()};
}

function guided(run) {
  const {step,flight:f}=run.course;
  while (!f.result && f.elapsed<125) step(expeditionPilot(f));
  assert.ok(f.success,f.result);
  return run.save();
}

test('menu and board use the same fitted approaches, keep wear on retry and score separately',()=>{
  const {s,open,files}=hangar(()=>createVoyage(starter(),'earth'));
  for (const {id} of COURSES) {
    const previous=s.voyage.flight;
    const run=prepareTrial(s,id,{draft:starter('station')}).launch(true);
    assert.equal(run.course.flight.blueprint,previous.blueprint);
    assert.deepEqual(run.course.flight.fuelKg,previous.fuelKg);
    run.course.step({},true);
    run.save();
    assert.deepEqual(s.voyage.flight.fuelKg,run.course.flight.fuelKg);
    assert.equal(continuation(s.voyage).href,'shipyard.html#kestrel='+id);
  }
  const before=s.voyage;
  assert.throws(()=>prepareTrial(s,'final').launch(),/Confirm/);
  assert.equal(s.voyage,before);
  boardCourse(s,'final',()=>true);
  const resumed=open(), contact=prepareTrial(resumed,'final').launch();
  contact.course.flight.velocity=[0,0,-4];
  while (!contact.course.flight.result && contact.course.flight.elapsed<2) contact.course.step();
  assert.equal(contact.course.flight.result,'Hard contact');
  contact.save();
  assert.equal(resumed.voyage.operations.active,null);
  const retry=prepareTrial(resumed,'final').launch();
  const {flight,step,port}=retry.course;
  assert.ok(flight.health[port.id]<1);
  while (!flight.result && flight.elapsed<15) step({},true);
  retry.save();
  retry.save();
  const end=open().voyage;
  assert.ok(end.kestrel.final>0);
  assert.deepEqual(end.operations.progress['yard-final'],{attempts:3,completed:1});
  assert.equal(end.operations.progress.final,undefined);
  assert.equal(end.operations.active,null);
  assert.equal(files.size,1);
});

test('Silent Flight uses matching hardware and borrowed flights charge once without replacing it',()=>{
  const {s,open}=hangar(()=>createVoyage(starter('albatross'),'earth'));
  s.update(v=>{v.flight.batteryKWh/=2;v.flight.heat=.2;});
  const run=prepareTrial(s,'silent-flight',{draft:starter('albatross')}).launch();
  const {flight}=run.course;
  assert.equal(run.label,'Voyage');
  assert.equal(flight.batteryKWh,s.voyage.flight.batteryKWh);
  assert.equal(flight.heat,.2);
  run.course.step({},true);
  impact(flight,flight.blueprint.root,3);
  run.save();
  const before=s.voyage.flight;
  assert.deepEqual(before.health,flight.health);
  assert.equal(before.environment,'orbit');
  const loan=prepareTrial(s,'silent-flight',{loaner:'dragonfly'}).launch();
  assert.match(loan.notice,/Loaner.*deployed/);
  for (let i=0;i<5;i++) loan.course.step({},true);
  loan.save();
  loan.save();
  const restored=open().voyage;
  assert.deepEqual(restored.flight.blueprint,before.blueprint);
  assert.deepEqual(restored.flight.health,before.health);
  assert.equal(restored.flight.batteryKWh,before.batteryKWh-4*loan.course.flight.elapsed/3600);
  assert.equal(continuation(restored).href,'shipyard.html#trials');
  loan.course.flight.result='Hover missed';
  loan.save();
  assert.equal(s.voyage.operations.active,null);
});

test('a matching sailplane cannot replace lost wings with fresh hardware from the editor',()=>{
  const {s}=hangar(()=>createVoyage(starter('condor'),'earth'));
  s.update(v=>{
    for (const part of v.flight.blueprint.parts) {
      if (stats(part).liftM2) impact(v.flight,part.id,100);
    }
  });
  const plan=prepareTrial(s,'silent-flight',{draft:starter('condor')});
  assert.throws(()=>plan.launch(),/wings/);
  assert.equal(s.voyage.operations.active,null);
});

test('Titan transfer, flight and retried departure consume actual fuel without touching story progress',()=>{
  const {s,open}=hangar(()=>createVoyage(starter('explorer'),'earth'));
  const before=s.voyage;
  const plan=prepareTrial(s,'titan');
  assert.match(plan.message,/Earth → Titan.*kg fuel/);
  assert.throws(()=>plan.launch(),/Confirm/);
  assert.equal(s.voyage,before);
  const run=plan.launch(true), arrival=s.voyage;
  assert.equal(arrival.here,'titan');
  assert.ok(arrival.genesis.month>0);
  assert.ok(inspectFlight(arrival.flight).fuelKg<inspectFlight(before.flight).fuelKg);
  assert.deepEqual(run.course.flight.fuelKg,arrival.flight.fuelKg);
  guided(run);
  const after=open(),end=after.voyage;
  assert.ok(inspectFlight(end.flight).fuelKg<inspectFlight(arrival.flight).fuelKg);
  assert.deepEqual(end.operations.progress['yard-titan'],{attempts:1,completed:1});
  assert.equal(end.operations.progress.titan,undefined);
  const retry=prepareTrial(after,'titan').launch();
  assert.deepEqual(retry.course.flight.fuelKg,end.flight.fuelKg);
  assert.equal(after.voyage.genesis.month,end.genesis.month);
});

test('Europa returns the bay ROV, and a separate draft costs ship support at the moon',()=>{
  const {s}=hangar(()=>createVoyage(starter('carrier'),'europa'));
  const run=prepareTrial(s,'europa').launch();
  assert.equal(run.course.flight.loads[0].massKg,950);
  guided(run);
  const end=s.voyage.flight;
  assert.deepEqual(end.loads,[]);
  assert.deepEqual(end.fuelKg,run.course.flight.fuelKg);
  const draft=prepareTrial(s,'titan',{draft:starter('explorer')}).launch(true);
  const arrival=s.voyage.flight;
  assert.equal(draft.label,'Draft');
  guided(draft);
  assert.equal(s.voyage.flight.blueprint,end.blueprint);
  assert.deepEqual(s.voyage.flight.fuelKg,arrival.fuelKg);
  assert.ok(s.voyage.flight.batteryKWh<arrival.batteryKWh);
});

test('an installed Europa sub spends actual battery charge and damaged hardware cannot fly',()=>{
  const bp=edit(starter('carrier'),{op:'add',type:'submarine',at:[0,1,2]});
  const {s}=hangar(()=>createVoyage(bp,'europa'));
  const run=prepareTrial(s,'europa').launch();
  const before=s.voyage.flight.batteryKWh;
  guided(run);
  assert.ok(s.voyage.flight.batteryKWh<before-1);
  assert.equal(s.voyage.flight.batteryKWh,run.course.flight.batteryKWh);
  s.update(v=>{
    for (const part of v.flight.blueprint.parts) {
      if (['cargo','submarine'].includes(part.type)) impact(v.flight,part.id,100);
    }
  });
  assert.throws(()=>prepareTrial(s,'europa').launch(),/sub or a cargo bay/);
});

test('Proxima needs the landing kit, charges failed attempts and moves only on verified arrival',()=>{
  const {s,open}=hangar(()=>createVoyage());
  assert.throws(()=>prepareTrial(s,'proxima',{loaner:'carrier'}),/Mars/);
  s.update(v=>{
    for (let step=0;step<7;step++) {
      const {command,to}=objective(v);
      if (command) performVoyage(v,{op:'genesis',command});
      else travelTo(v,to,{confirmed:true});
    }
  });
  const plan=prepareTrial(s,'proxima',{loaner:'carrier'});
  assert.match(plan.message,/Mars → Earth.*\n.*\nEarth → Proxima/);
  const run=plan.launch(true), previous=s.voyage;
  assert.equal(previous.here,'earth');
  for (let i=0;i<9/STEP && !run.course.flight.result;i++) run.course.step({brake:true,right:1});
  assert.equal(run.course.flight.result,'Laser lock lost');
  run.save();
  assert.equal(s.voyage.here,'earth');
  assert.ok(s.voyage.flight.batteryKWh<previous.flight.batteryKWh);
  const own=prepareTrial(s,'proxima').launch(true);
  assert.match(guided(own),/breach/);
  const end=open().voyage;
  assert.equal(end.here,'proxima');
  assert.ok(end.genesis.month>previous.genesis.month);
  assert.ok(inspectFlight(end.flight).fuelKg<inspectFlight(previous.flight).fuelKg);
  assert.deepEqual(end.operations.progress['yard-proxima'],{attempts:2,completed:1});
  assert.throws(()=>prepareTrial(s,'kestrel'),/alarm/);
});

test('unsafe, stale and unfit launches leave the current activity and stores untouched',()=>{
  const {s,open,files}=hangar();
  assert.throws(()=>prepareTrial(s,'titan',{draft:starter()}).launch(true),/wings/);
  assert.equal(files.size,0);
  const quote=prepareTrial(s,'europa',{loaner:'carrier'});
  s.update(v=>{v.operations.active={kind:'explorer',id:'earth',here:'earth'};});
  assert.throws(()=>quote.launch(true),/changed/);
  assert.match(prepareTrial(s,'final').message,/Park earth/);
  const run=prepareTrial(s,'final').launch(true);
  const peer=open();
  earthDeployments(peer).prepare(starter(),{site:'runway'}).launch(true);
  assert.throws(run.save,/another tab/);
  for (const id of ['final','titan','silent-flight']) assert.throws(()=>prepareTrial(peer,id),/Shipyard/);
  const trip=hangar().s;
  trip.update(v=>performVoyage(v,{op:'depart',to:'mars'}));
  assert.throws(()=>prepareTrial(trip,'titan'),/crossing/);
});
