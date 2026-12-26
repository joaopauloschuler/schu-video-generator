import test from 'node:test';
import assert from 'node:assert/strict';
import { newBlueprint } from './yard-blueprint.mjs';
import { STEP, course, createVoyage, objective, performVoyage, restoreVoyage, stepVoyage } from './universe-voyage.mjs';
import { approach, steer } from './universe-approach.mjs';
import { MACHINES, createArchive, followGallery, galleryRoute, hintFor, nearby, walkGallery } from './universe-vault.mjs';
import { cityPlan } from './universe-city-plan.mjs';
import { colonyReport, freighterReport } from './universe-genesis.mjs';

const reload=v=>restoreVoyage(JSON.parse(JSON.stringify(v)));
const act=(v,op,data)=>performVoyage(v,{op,...data});
const order=(v,op,data)=>act(v,'genesis',{command:{op,...data}});
function arrive(v,to) {
  act(v,'depart',{to});
  act(v,'skip');
}

function dock(reply) {
  const v=createVoyage(newBlueprint('Listener','computer'));
  const follow=()=>act(v,'genesis',{command:objective(v).command});
  for (let i=0;i<2;i++) follow();
  arrive(v,'mars');
  for (let i=0;i<4;i++) follow();
  arrive(v,'proxima');
  act(v,'assign',{crew:'ana',job:'repair',id:v.incident.id});
  for (let i=0;i<310;i++) stepVoyage(v);
  order(v,'found');
  order(v,'advance',{months:24});
  order(v,'build',{type:'observatory',plot:5});
  act(v,'tune',{channel:54});
  act(v,'lock');
  for (const glyph of [2,3,1]) act(v,'echo',{glyph});
  act(v,'reply',{reply});
  arrive(v,'ember');
  assert.throws(()=>act(v,'archive'),/Dock/);
  act(v,'approach');
  const run={...approach(v.contact),guided:true,running:true};
  for (let i=0;i<20/STEP && run.running;i++) steer(v.contact,run,0);
  delete v.archive; // Before the inner gallery was available.
  return reload(v);
}

function follow(v) {
  const a=v.archive,route=galleryRoute(a);
  for (let i=0;i<8/STEP && route.length;i++) followGallery(a,route,STEP);
  assert.equal(route.length,0);
  assert.equal(nearby(a),MACHINES[Math.min(a.stage,2)]);
}

const patterns=[[2,3,1],[1,3,2],[3,2,1]];
function solve(v) {
  act(v,'archive');
  for (const [stage,pattern] of patterns.entries()) {
    follow(v);
    for (const [stroke,glyph] of pattern.entries()) {
      v=reload(v);
      assert.equal(v.archive.stage,stage);
      assert.equal(v.archive.stroke,stroke);
      assert.equal(act(v,'strike',{glyph}),true);
    }
    assert.equal(v.upgrades.mirror,stage>=1);
  }
  return reload(v);
}

test('manual walking slides along rails, guidance can take over, hints and partial seals resume',()=>{
  let v=dock('veil');
  assert.deepEqual(v.archive,createArchive());
  act(v,'archive');
  assert.throws(()=>act(v,'strike',{glyph:2}),/Approach/);
  assert.throws(()=>act(v,'mirrorPulse'),/Mirror/);
  assert.throws(()=>act(v,'accord',{accord:'exchange'}),/Crown/);
  const input={right:-1,forward:0,yaw:0,pitch:0};
  for (let i=0;i<1/STEP;i++) walkGallery(v.archive,input,STEP);
  assert.ok(v.archive.x<=-2.5 && v.archive.x>=-2.6);
  v=reload(v);
  follow(v);
  assert.throws(()=>act(v,'strike',{glyph:4}),/glyph/);
  assert.equal(act(v,'strike',{glyph:1}),false);
  assert.match(hintFor(v.archive),/left/);
  act(v,'archiveHint');
  assert.equal(hintFor(reload(v).archive),'Mirror → Crown → Seed');
  act(v,'strike',{glyph:2});
  assert.equal(act(v,'strike',{glyph:2}),false);
  act(v,'leave');
  act(v,'depart',{to:'proxima'});
  assert.throws(()=>act(v,'strike',{glyph:3}),/arrival/);
  act(v,'skip');
  assert.equal(objective(v).to,'ember');
  arrive(v,'ember');
  v=reload(v);
  act(v,'archive');
  assert.equal(v.player.seated,false);
  assert.equal(v.archive.stroke,1);
  act(v,'strike',{glyph:3});
  act(v,'strike',{glyph:1});
  assert.equal(v.archive.stage,1);
  assert.throws(()=>act(v,'strike',{glyph:1}),/Approach/);
  for (const bad of [{stage:4},{stage:2},{x:3,z:3},{stroke:-1},{hints:3},{visited:true},{pitch:2},{yaw:5}]) {
    assert.throws(()=>reload({...v,archive:{...v.archive,...bad}}),/archive/);
  }
  act(v,'drill',{kind:'blackout'});
  assert.throws(()=>act(v,'archive'),/alarm/);
});

test('the drive gives a fuel-free impulse in the actual hull frame and real shorter crossings',()=>{
  const v=solve(dock('open'));
  assert.throws(()=>act(v,'mirrorPulse'),/manual/);
  act(v,'autopilot');
  const f=v.flight, fuel={...f.fuelKg};
  f.quaternion=[0,1,0,0];
  act(v,'mirrorPulse');
  stepVoyage(v);
  assert.deepEqual(reload(v).flight.velocity,[0,0,60]);
  assert.ok(f.position[2]>0);
  assert.deepEqual(f.fuelKg,fuel);
  const leg=course(v,'proxima');
  assert.equal(leg.drive,'mirror');
  assert.equal(leg.burnKg,0);
  assert.ok(leg.months<=24);
  arrive(v,'proxima');
  assert.equal(objective(v).to,'ember');
  assert.throws(()=>act(v,'accord',{accord:'exchange'}),/Dock/);
});

for (const accord of ['exchange','stewardship','autonomy']) test(accord+' survives homecoming and changes future play',()=>{
  const reply=accord==='exchange'?'open':'veil';
  let v=solve(dock(reply));
  assert.equal(v.archive.stage,3);
  assert.throws(()=>act(v,'accord',{accord:'none'}));
  const {id}=order(v,'ship',{world:'mars'});
  const duration=freighterReport(v.genesis,id).months;
  order(v,'build',{world:'proxima',type:'habitat',plot:1});
  const before=colonyReport(v.genesis,'proxima');
  assert.equal(before.change,1);
  act(v,'accord',{accord});
  v=reload(v);
  assert.equal(v.contact.reply,reply);
  assert.equal(v.genesis.accord,accord);
  assert.throws(()=>act(v,'accord',{accord:'exchange'}),/already/);
  assert.throws(()=>act(v,'homecoming'));
  const after=colonyReport(v.genesis,'proxima');
  assert.equal(after.change,accord==='stewardship'?2:1);
  assert.equal(after.output.parts-before.output.parts,accord==='autonomy'?2:0);
  assert.equal(freighterReport(v.genesis,id).months,accord==='exchange'?Math.ceil(duration/2):duration);
  assert.equal(objective(v).to,'proxima');
  act(v,'depart',{to:'proxima'});
  v=reload(v);
  assert.throws(()=>act(v,'mirrorPulse'),/arrival/);
  act(v,'skip');
  assert.equal(objective(v).panel,'surface');
  assert.equal(cityPlan(v.genesis,'proxima').accord,accord);
  act(v,'homecoming');
  v=reload(v);
  assert.equal(v.archive.visited,true);
  assert.equal(objective(v).panel,'genesis');
  arrive(v,'ember');
  act(v,'archive');
  assert.throws(()=>act(v,'accord',{accord:'exchange'}),/already/);
});
