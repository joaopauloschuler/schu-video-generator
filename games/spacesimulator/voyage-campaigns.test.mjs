import test from 'node:test';
import assert from 'node:assert/strict';
import { MISSIONS } from './missions.mjs';
import { fly,launch,dock,reentry,touchdown } from './journey-controls.test-helper.mjs';
import { crossToProxima } from './proxima-transfer.test-helper.mjs';
import { analyseProxima,buildProxima,landProxima,surveyProxima } from './proxima-surface.test-helper.mjs';
import { createFlight,inspectFlight,startEVA } from './yard-flight.mjs';
import { starter } from './yard-blueprint.mjs';
import {
  createVoyage,createVoyageSession,course,helmIssue,objective,performVoyage,stepVoyage,SHIPYARD_FLIGHT,
} from './universe-voyage.mjs';
import { travelPlan,travelTo } from './universe-travel.mjs';
import { createCampaigns } from './voyage-campaigns.mjs';

function board(initial) {
  const data=new Map(),offers=[];
  const disk={
    writes:0,allow:true,
    getItem:key=>data.get(key) ?? null,
    setItem(key,text) {
      if (disk.full) throw new Error('Quota');
      disk.writes++;
      data.set(key,text);
    },
  };
  const confirm=plan=>{offers.push(plan);return disk.allow;};
  function open() {
    const s=createVoyageSession(()=>disk,{initial});
    return {s,game:createCampaigns(s,{confirm})};
  }
  return {disk,offers,open,...open()};
}

function service(flight) {
  const hold=fly(flight);
  launch(hold);
  dock(hold);
  hold(4200,'E');
  hold(0,' ');
  return hold;
}

function moonTransfer(hold) {
  hold(0,'D');
  hold(0,'D');
  hold(0,' ');
  hold(18000);
  hold(0,' ');
}

test('Odyssey pays only on safe handoffs, restores on the Moon and returns once to Earth',()=>{
  const {s,game,offers,open,disk}=board();
  const initial=s.voyage,quote=course(initial,'moon');
  const flight=game.trips.odyssey.start();
  assert.deepEqual(offers[0].crossings.map(q=>q.to),['moon','earth']);
  assert.equal(s.voyage.genesis.month,0);
  const hold=service(flight);
  moonTransfer(hold);
  assert.equal(game.trips.odyssey.checkpoint.stage,'moonSite');
  assert.equal(s.voyage.here,'moon');
  assert.equal(s.voyage.genesis.month,quote.months);
  assert.deepEqual(s.voyage.crew,initial.crew);
  assert.deepEqual(s.voyage.flight.blueprint,initial.flight.blueprint);
  assert.ok(inspectFlight(initial.flight).fuelKg>inspectFlight(s.voyage.flight).fuelKg);
  const reload=open(),trip=reload.game.trips.odyssey;
  const writes=disk.writes;
  const session=reload.game.resumeActive(),pilot=fly(session);
  assert.equal(disk.writes,writes);
  assert.equal(session.flight.stage,'moonSite');
  pilot(0,' ');
  pilot(600,'QW');
  pilot(10900,'Q');
  pilot(1000,'E ');
  pilot(750);
  pilot(0,' ');
  pilot(2000);
  pilot(656,'A');
  pilot(8550,'W');
  pilot(2000,' ');
  pilot(2361,'A');
  pilot(8150,'W');
  pilot(2000,' ');
  pilot(3600,'E');
  pilot(0,' ');
  pilot(10400);
  pilot(0,' ');
  assert.equal(trip.checkpoint.stage,'earthNode');
  const home=course(reload.s.voyage,'earth');
  moonTransfer(pilot);
  assert.equal(reload.s.voyage.here,'earth');
  assert.equal(trip.checkpoint.stage,'entry');
  reentry(pilot);
  touchdown(pilot);
  assert.equal(trip.checkpoint.stage,'entry');
  pilot(12000,' ');
  const end=reload.s.voyage;
  assert.equal(trip.status,'complete');
  assert.equal(end.operations.active,null);
  assert.deepEqual(end.operations.progress.odyssey,{attempts:1,completed:1});
  assert.ok(Math.abs(end.flight.elapsed-session.flight.elapsed)<1e-7);
  assert.equal(end.genesis.month,quote.months+home.months);
  const paid=disk.writes;
  assert.equal(trip.resume(),null);
  assert.ok(reload.game.takeOver(0));
  pilot(0,' ');
  assert.equal(disk.writes,paid);
  assert.deepEqual(open().s.voyage.operations,end.operations);
});

test('all single missions deploy at their own site, with one confirmed handoff and no launch on inspection',()=>{
  const {game,s,disk,offers,open}=board();
  assert.equal(disk.writes,0);
  for (const m of MISSIONS) {
    const previous=s.voyage;
    const expected={lunar:'moon',jupiter:'jupiter',saturn:'saturn',signal:previous.here}[m.id] ?? 'earth';
    const session=game.mission(m);
    assert.equal(session.mission,m);
    assert.equal(s.voyage.here,expected);
    assert.equal(s.voyage.operations.active.id,m.id);
    if (previous.here!==expected) {
      assert.equal(s.voyage.genesis.month,previous.genesis.month+offers.at(-1).months);
      assert.match(offers.at(-1).message,/kg fuel/);
    }
  }
  const before=disk.writes;
  const copy=open();
  assert.equal(copy.game.resumeActive().mission.id,'slalom');
  assert.equal(disk.writes,before);
  disk.allow=false;
  assert.equal(copy.game.mission('lunar'),null);
  assert.equal(disk.writes,before);
});

test('mission results include actual stores, medals and elapsed time once, even with recorder takeover',()=>{
  const {game,s,open,disk}=board();
  const before=s.voyage.flight,run=game.mission('final');
  const hold=fly(run);
  hold(1000,'E');
  hold(800,'Q');
  hold(1400);
  assert.equal(run.flight.result,'Docked');
  assert.equal(game.score.medal,'Gold');
  assert.equal(open().game.log.best(run.mission),game.score.time);
  assert.equal(s.voyage.flight.elapsed,run.flight.elapsed);
  assert.ok(s.voyage.flight.batteryKWh<before.batteryKWh);
  const writes=disk.writes;
  game.pause(3500);
  assert.ok(game.takeOver(0));
  assert.equal(game.score,null);
  hold(1000,'E');
  hold(800,'Q');
  hold(1400);
  assert.equal(disk.writes,writes);
  assert.deepEqual(s.voyage.operations.progress.final,{attempts:1,completed:1});
});

test('Expedition locks official legs, accounts for failed retries and a Halo spare, and returns home',()=>{
  const {game,s,open,disk,offers}=board();
  const {journey}=game;
  const first=journey.start();
  fly(first)(15000,'E');
  assert.equal(journey.run.spares,1);
  assert.ok(game.retry());
  assert.ok(first.input.retried);
  const official=game.resumeActive();
  const start=fly(official);
  launch(start);
  dock(start);
  assert.equal(journey.run.step,1);
  assert.equal(open().game.resumeActive().board,'expedition');
  const writes=disk.writes;
  disk.allow=false;
  assert.equal(journey.launch('lunar'),null);
  assert.equal(offers.at(-1).park,null);
  assert.equal(offers.at(-1).to,'moon');
  assert.equal(disk.writes,writes);
  disk.allow=true;
  const moon=fly(journey.launch('lunar'));
  assert.equal(journey.launch('rescue'),null);
  moon(600,'WQ');
  moon(10900,'Q');
  moon(1000,' E');
  moon(750);
  assert.equal(s.voyage.here,'moon');
  const skip=open();
  const halo=fly(journey.launch('halo'));
  halo(2000,'E');
  halo(3900);
  halo(1800,'Q');
  halo(1200);
  assert.equal(journey.run.spares,2);
  assert.equal(skip.game.journey.skipHalo(),null);
  assert.match(skip.game.reason,/another tab/);
  const giant=fly(journey.launch('jupiter'));
  giant(6900,'S');
  giant(2300,'E');
  giant(2600,'DW');
  giant(6000,'WQ');
  giant(4500,'AQ');
  giant(4000,'Q ');
  disk.allow=false;
  assert.equal(game.mission('signal'),null);
  assert.equal(offers.at(-1).park.kind,'expedition');
  const count=offers.length;
  const relay=fly(journey.launch('signal'));
  assert.equal(offers.length,count);
  disk.allow=true;
  assert.equal(s.voyage.here,'jupiter');
  relay(700,'WA');
  relay(780,'A');
  relay(100,' ');
  relay(1400,'DS');
  relay(1560,'D');
  relay(100,' ');
  relay(1400,'W');
  relay(1000,' ');
  relay(7500,'E');
  relay(5500,' ');
  relay(8000,'Q');
  const home=fly(journey.launch('return'));
  home(4200,'Q');
  home(3000,'E');
  reentry(home);
  touchdown(home);
  home(12000,' ');
  assert.equal(s.voyage.here,'earth');
  assert.equal(open().game.journey.run.status,'complete');
  assert.deepEqual(s.voyage.operations.progress.expedition,{attempts:1,completed:1});
});

test('a denied course, unsafe launch, quota or stale result never replaces paid progress',()=>{
  const {s,game,open,disk}=board();
  for (const id of ['mars','europa','titan']) {
    const run=game.trips[id].start();
    launch(fly(run));
    assert.equal(game.trips[id].checkpoint.stage,'orbit');
  }
  const run=game.trips.mars.resume(),before=s.voyage;
  disk.full=true;
  dock(fly(run));
  assert.ok(run.input.halted);
  assert.equal(game.trips.mars.checkpoint.stage,'orbit');
  assert.equal(s.voyage,before);
  disk.full=false;
  assert.equal(game.trips.proxima.start(),null);
  assert.match(game.reason,/Mars/);
  const official=game.mission('final'),hold=fly(official);
  const other=open();
  other.game.mission('saturn');
  hold(1000,'E');
  hold(800,'Q');
  hold(1400);
  assert.ok(official.input.halted);
  assert.match(game.reason,/another tab/);
  assert.equal(game.log.best(official.mission),null);
  assert.equal(open().s.voyage.here,'saturn');
});

test('skip an unchosen Halo at the current helm, without travel or an extra spare',()=>{
  const {s,game,open,disk}=board();
  const start=fly(game.journey.start());
  launch(start);
  dock(start);
  const moon=fly(game.journey.launch('lunar'));
  moon(600,'WQ');
  moon(10900,'Q');
  moon(1000,' E');
  moon(750);
  const {flight,genesis}=s.voyage;
  const before=disk.writes;
  assert.ok(game.journey.skipHalo());
  assert.equal(game.journey.skipHalo(),null);
  assert.equal(disk.writes,before+1);
  const saved=open().game.journey.run;
  assert.equal(saved.log.at(-1).result,'Skipped');
  assert.equal(saved.spares,2);
  assert.equal(s.voyage.here,'moon');
  assert.deepEqual(s.voyage.flight,flight);
  assert.deepEqual(s.voyage.genesis,genesis);
});

test('a change of activity or a transfer requires consent even when the destination has a checkpoint',()=>{
  const {s,game,disk}=board();
  game.mission('final');
  const before=s.voyage;
  const activity={kind:'explorer',id:'earth'};
  assert.throws(()=>s.update(v=>travelTo(v,'earth',{activity})),/Confirm/);
  assert.throws(()=>s.update(v=>travelTo(v,'mars')),/Confirm/);
  assert.equal(s.voyage,before);
  assert.equal(disk.writes,1);
  s.update(v=>travelTo(v,'earth',{activity,confirmed:true}));
  assert.equal(s.voyage.operations.active,null);
  assert.equal(game.resume(0),null);
});

test('a pending Shipyard flight, EVA, transit, alarm or empty seat blocks transfers and every new launch',()=>{
  for (const lock of ['runway','eva','transit','alarm','unseated']) {
    const {s,game,disk}=board();
    s.update((v,r)=>{
      if (lock==='runway' || lock==='eva') {
        const f=createFlight(starter(),{site:lock==='eva'?'orbit':'runway'});
        if (lock==='eva') startEVA(f);
        r.setItem(SHIPYARD_FLIGHT,JSON.stringify(f));
      } else if (lock==='transit') performVoyage(v,{op:'depart',to:'moon'});
      else if (lock==='alarm') performVoyage(v,{op:'drill',kind:'breach'});
      else performVoyage(v,{op:'leave'});
    });
    const v=s.voyage;
    assert.ok(helmIssue(v,'earth'));
    assert.equal(travelPlan(v,'saturn').ok,false);
    assert.equal(game.mission('final'),null);
    assert.equal(game.journey.start(),null);
    assert.equal(game.trips.titanFree.start(),null);
    assert.equal(disk.writes,1);
    if (lock==='runway' || lock==='eva') {
      assert.equal(course(v,'moon').ok,false);
      assert.throws(()=>performVoyage(v,{op:'depart',to:'moon'}),/Shipyard/);
      stepVoyage(v);
      assert.equal(v.flight.elapsed,0);
    }
  }
});

test('Titan exploration, targeting and the atlas commit together, and a remote resume requires travel',()=>{
  const {game,s,disk,open}=board();
  const run=game.trips.titanFree.start();
  assert.equal(s.voyage.here,'titan');
  assert.equal(disk.writes,1);
  assert.ok(game.target('sky'));
  const hold=fly(run);
  hold(5800,'W');
  const writes=disk.writes;
  hold(0,' ');
  assert.equal(disk.writes,writes+1);
  assert.ok(game.atlas.survey.titanFinds);
  assert.deepEqual(open().game.atlas.survey,game.atlas.survey);
  game.mission('runway');
  const atEarth=s.voyage;
  disk.allow=false;
  assert.equal(game.trips.titanFree.resume(),null);
  assert.equal(s.voyage,atEarth);
  disk.allow=true;
  const restored=game.trips.titanFree.resume();
  assert.equal(restored.flight.titanFinds,run.flight.titanFinds);
  assert.equal(s.voyage.here,'titan');
  assert.equal(s.voyage.flight.elapsed,atEarth.flight.elapsed);
});

function prepared() {
  const v=createVoyage();
  for (let step=0;step<7;step++) {
    const {command,to}=objective(v);
    if (command) performVoyage(v,{op:'genesis',command});
    else travelTo(v,to,{confirmed:true});
  }
  return v;
}

test('the first interstellar crossing stops at the breach and a return blackout precedes any new launch',()=>{
  const {s,game,open}=board(prepared);
  const run=game.trips.proxima.start();
  const hold=service(run);
  crossToProxima(hold);
  assert.ok(run.input.halted);
  assert.equal(s.voyage.here,'proxima');
  assert.equal(s.voyage.incident.kind,'breach');
  assert.equal(game.trips.proxima.checkpoint.stage,'proximaDescent');
  assert.equal(game.resumeActive(),null);
  assert.equal(run.input.press(null,'Space',0),false);
  const recovered=open();
  recovered.s.update(v=>{
    performVoyage(v,{op:'assign',crew:'ana',job:'repair',id:v.incident.id});
    for (let i=0;i<2000 && v.incident;i++) stepVoyage(v);
    assert.equal(v.incident,null);
  });
  const resume=fly(recovered.game.resumeActive());
  landProxima(resume);
  buildProxima(resume);
  surveyProxima(resume);
  analyseProxima(resume);
  assert.equal(recovered.game.trips.proxima.checkpoint.stage,'proximaRover');
  assert.equal(recovered.game.resumeActive().flight.reports,1);
  assert.deepEqual(recovered.s.voyage.operations.progress.proxima,{attempts:1,completed:1});
  assert.equal(recovered.game.trips.mars.start(),null);
  assert.equal(recovered.s.voyage.here,'earth');
  assert.equal(recovered.s.voyage.incident.kind,'blackout');
  assert.equal(recovered.game.trips.mars.status,'new');
  assert.equal(recovered.game.trips.proxima.checkpoint.stage,'proximaRover');
});
