import test from 'node:test';
import assert from 'node:assert/strict';
import { newBlueprint } from './yard-blueprint.mjs';
import {
  STEP, createVoyage, course, objective, performVoyage, restoreVoyage, stepVoyage,
} from './universe-voyage.mjs';
import { aperture, approach, shadow, steer } from './universe-approach.mjs';
import { DOCKED, listening } from './universe-signal.mjs';

const copy=v=>JSON.parse(JSON.stringify(v));
const reload=v=>restoreVoyage(copy(v));
const act=(v,op,data)=>performVoyage(v,{op,...data});
const gen=(v,op,data)=>act(v,'genesis',{command:{op,...data}});

function outpost() {
  const v=createVoyage(newBlueprint('Listening post','computer'));
  for (let i=0;i<2;i++) act(v,'genesis',{command:objective(v).command});
  act(v,'depart',{to:'mars'});
  act(v,'skip');
  for (let i=0;i<4;i++) act(v,'genesis',{command:objective(v).command});
  act(v,'depart',{to:'proxima'});
  act(v,'skip');
  act(v,'assign',{crew:'ana',job:'repair',id:v.incident.id});
  for (let i=0;i<310;i++) stepVoyage(v);
  gen(v,'found');
  gen(v,'advance',{months:12});
  return v;
}

const build=v=>gen(v,'build',{type:'observatory',plot:4});

function ember(reply) {
  const v=outpost();
  build(v);
  act(v,'tune',{channel:54});
  act(v,'lock');
  for (const glyph of [2,3,1]) act(v,'echo',{glyph});
  act(v,'reply',{reply});
  assert.equal(objective(v).to,'ember');
  act(v,'depart',{to:'ember'});
  act(v,'skip');
  assert.equal(objective(v).panel,'approach');
  act(v,'approach');
  return v;
}

test('the Proxima array powers the receiver. Wrong echoes give hints, never coordinates',()=>{
  const v=outpost();
  assert.equal(listening(v),false);
  assert.throws(()=>act(v,'lock'),/observatory/);
  build(v);
  assert.equal(objective(v).panel,'radio');
  act(v,'lock');
  assert.equal(v.contact.hints,1);
  act(v,'hint');
  assert.equal(reload(v).contact.hints,2);
  assert.throws(()=>act(v,'tune',{channel:54.4}));
  act(v,'tune',{channel:55});
  act(v,'lock');
  assert.equal(reload(v).contact.locked,true);
  act(v,'echo',{glyph:1});
  assert.equal(v.contact.round,0);
  assert.equal(v.contact.hints,1);
  assert.throws(()=>act(v,'reply',{reply:'open'}));
  assert.equal(course(v,'ember').ok,false);
  act(v,'echo',{glyph:2});
  gen(v,'dismantle',{plot:4});
  assert.equal(reload(v).contact.round,1);
  assert.throws(()=>act(v,'echo',{glyph:3}),/observatory/);
  gen(v,'advance',{months:12});
  build(v);
  act(v,'echo',{glyph:3});
  act(v,'echo',{glyph:1});
  assert.throws(()=>act(v,'reply',{reply:'invalid'}));
  act(v,'reply',{reply:'veil'});
  assert.equal(reload(v).contact.reply,'veil');
  assert.equal(course(v,'ember').ok,true);
  assert.throws(()=>act(v,'reply',{reply:'open'}));
});

test('legacy saves, impossible checkpoints, alarms and crossing locks',()=>{
  const old=copy(createVoyage());
  delete old.contact;
  assert.deepEqual(restoreVoyage(old).contact,createVoyage().contact);
  const v=ember('open');
  const legacy=copy(v);
  delete legacy.contact;
  assert.equal(restoreVoyage(legacy).contact.reply,'veil');
  for (const invalid of [{reply:null},{gate:5},{gate:1.5},{round:2},{locked:false},{channel:51},{hints:3}]) {
    const corrupted=copy(v);
    Object.assign(corrupted.contact,invalid);
    assert.throws(()=>restoreVoyage(corrupted));
  }
  act(v,'drill',{kind:'blackout'});
  assert.throws(()=>act(v,'approach'),/alarm/);
  assert.equal(objective(v).panel,'crew');
  const w=outpost();
  build(w);
  assert.throws(()=>act(w,'approach'),/Ember/);
  act(w,'depart',{to:'saturn'});
  assert.throws(()=>act(w,'lock'),/arrival/);
});

test('an old voyage en route to Ember resumes unseated and can dock under guidance',()=>{
  const legacy=ember('open');
  act(legacy,'depart',{to:'proxima'});
  act(legacy,'skip');
  gen(legacy,'dismantle',{plot:4});
  act(legacy,'leave');
  act(legacy,'depart',{to:'ember'});
  stepVoyage(legacy);
  delete legacy.contact;
  const v=reload(legacy);
  assert.equal(v.contact.reply,'veil');
  assert.equal(v.player.seated,false);
  act(v,'skip');
  assert.equal(objective(v).panel,'approach');
  act(v,'approach');
  const run={...approach(v.contact),running:true,guided:true};
  for (let i=0;i<19/STEP && run.running;i++) steer(v.contact,run,0);
  assert.equal(run.failure,null);
  assert.equal(reload(v).contact.gate,DOCKED);
});

test('both replies change the approach. Missing shade trips protection and a retry can dock',()=>{
  const a=ember('open'), b=ember('veil');
  assert.ok(aperture(a.contact)>aperture(b.contact));
  const fly=v=>({...approach(v.contact),running:true});
  const open=fly(a),veil=fly(b);
  for (let i=0;i<4/STEP;i++) {
    steer(a.contact,open,-1);
    steer(b.contact,veil,-1);
    if (i===100) assert.ok(open.heat>veil.heat);
  }
  assert.equal(open.failure,'Shade sail overheated');
  assert.equal(veil.failure,'Shade sail overheated');
  assert.equal(b.contact.gate,0);
  for (let v of [a,b]) {
    const guided=v===a;
    const original=v.flight.blueprint;
    for (let gate=0;gate<DOCKED;gate++) {
      const run={...fly(v),guided};
      for (let i=0;i<6/STEP && v.contact.gate===gate;i++) {
        const delta=shadow(gate,run.progress)-run.x;
        steer(v.contact,run,Math.abs(delta)<.06?0:Math.sign(delta));
      }
      assert.equal(run.failure,null);
      v=reload(v);
      assert.equal(v.contact.gate,gate+1);
    }
    assert.deepEqual(v.flight.blueprint,original);
    assert.equal(v.autopilot,true);
    act(v,'depart',{to:'proxima'});
    act(v,'skip');
    assert.equal(reload(v).contact.gate,DOCKED);
  }
});
