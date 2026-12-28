import test from 'node:test';
import assert from 'node:assert/strict';
import { edit,newBlueprint,starter } from './yard-blueprint.mjs';
import { createVoyage,performVoyage,restoreVoyage,hullOf,crossDoor,STEP } from './universe-voyage.mjs';
import { WALK_LIMIT,face,grab,drift,guide,follow,gravity,boardRing,walkRing,ridingLift } from './universe-walk.mjs';

function ship(bp) {
  const v=createVoyage(bp);
  performVoyage(v,{op:'leave'});
  return v;
}
const save=v => restoreVoyage(JSON.parse(JSON.stringify(v)));

function coast(v,input={},ticks=1) {
  const p=v.player, hull=hullOf(v);
  for (let k=0;k<ticks;k++) {
    const to=drift(p,hull.byId.get(p.room),v.closed,input,STEP);
    if (to) crossDoor(v,to,p.offset);
  }
}

test('push off, coast through all six doors, conserve momentum and grab a rail',() => {
  let bp=newBlueprint('Vertical test');
  const axes=[[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]];
  for (const at of axes) bp=edit(bp,{op:'add',type:'hull',at});
  const v=ship(bp), hull=hullOf(v);
  for (const {normal,to} of hull.byId.get(hull.root).doors) {
    const p=v.player;
    face(p,normal);
    grab(p);
    coast(v,{},80);
    assert.equal(p.room,to);
    const copy=save(v);
    assert.deepEqual(copy.player,p);
    coast(copy,{},30);
    assert.deepEqual(copy.player.velocity,p.velocity);
    grab(p);
    assert.deepEqual(p.velocity,[0,0,0]);
    face(p,normal.map(n => -n));
    grab(p);
    coast(v,{},80);
    assert.equal(p.room,hull.root);
    coast(v,{brake:true});
    assert.deepEqual(p.velocity,[0,0,0]);
  }
});

test('bulkheads stop a drifting player and an oblique approach slides against the jamb',() => {
  const v=ship(), p=v.player, r=hullOf(v).byId.get(p.room);
  const door=r.doors.find(d => d.normal[2]===1);
  v.closed=[door.id];
  coast(v,{forward:-1},180);
  assert.equal(p.room,r.id);
  assert.equal(p.offset[2],WALK_LIMIT);
  v.closed=[];
  p.offset=[.37,0,0];
  coast(v,{forward:-1},180);
  assert.equal(p.offset[2],WALK_LIMIT);
  p.offset[0]=.1;
  coast(v,{forward:-1},73);
  assert.equal(p.room,door.to);
  coast(v,{right:1},20);
  assert.ok(p.offset[0]<WALK_LIMIT);
});

test('braking exactly at a doorway keeps the same room after reload',() => {
  const v=ship(edit(newBlueprint(),{op:'add',type:'hull',at:[0,-1,0]}));
  v.player.offset[1]=-1+STEP;
  v.player.velocity[1]=-1;
  coast(v);
  const room=v.player.room;
  assert.equal(v.player.offset[1],1);
  const copy=save(v);
  coast(copy,{brake:true});
  assert.equal(copy.player.room,room);
  coast(copy);
  assert.equal(copy.player.room,room);
});

test('guide moves through real doors from off center to every starter deck',() => {
  for (const key of ['tug','carrier','explorer','station','flagship']) {
    const v=ship(starter(key)), p=v.player, hull=hullOf(v);
    for (const room of hull.rooms) {
      p.offset=[.42,.38,-.28];
      const trip=guide(hull,p,room.id,v.closed);
      let arrived=false;
      for (let tick=0;tick<1800 && !arrived;tick++) {
        const before=hull.byId.get(p.room).center.map((n,i) => n+p.offset[i]);
        const move=follow(hull,p,trip,v.closed,STEP);
        if (move.to) crossDoor(v,move.to,p.offset);
        const delta=hull.byId.get(p.room).center.map((n,i) => n+p.offset[i]-before[i]);
        assert.ok(Math.hypot(...delta)<.03);
        arrived=move.arrived;
      }
      assert.ok(arrived);
      assert.equal(p.room,room.id);
      if (['science','greenhouse','habitat'].includes(room.type)) {
        // The stop faces a corner fixture, clear of the window center.
        assert.ok(Math.abs(Math.sin(2*p.yaw))>.85);
      }
      assert.deepEqual(p.offset,[0,0,0]);
    }
  }
});

test('guide stops if the next bulkhead seals while the player is on the move',() => {
  const v=ship(), p=v.player, hull=hullOf(v);
  const d=hull.byId.get(p.room).doors[0];
  const trip=guide(hull,p,d.to,[]);
  for (let k=0;k<16;k++) follow(hull,p,trip,[],STEP);
  assert.ok(Math.hypot(...p.velocity)>0);
  assert.ok(follow(hull,p,trip,[d.id],STEP).blocked);
  assert.equal(Math.hypot(...p.velocity),0);
});

test('gravity rises on descent, walking and jumping persist, a spoke returns to the hub',() => {
  const v=ship(), p=v.player;
  p.room=hullOf(v).rooms.find(r => r.type==='ring').id;
  boardRing(p);
  assert.ok(gravity(p)<.45);
  for (let i=0;i<420;i++) walkRing(p,{},STEP);
  assert.equal(p.offset[1],0);
  assert.ok(gravity(p)>3.3);
  for (let i=0;i<240;i++) walkRing(p,{forward:1,right:1},STEP);
  assert.ok(p.offset[2]>2);
  grab(p);
  for (let i=0;i<30;i++) walkRing(p,{},STEP);
  assert.ok(p.offset[1]>.21);
  const resume=save(v).player;
  assert.deepEqual(resume,p);
  assert.ok(!ridingLift(resume));
  for (let i=0;i<700 && resume.ring;i++) walkRing(resume,{},STEP,true);
  assert.ok(!resume.ring);
  assert.deepEqual(resume.offset,[0,0,0]);
  assert.deepEqual(resume.velocity,[0,0,0]);
});

test('resuming a lift in mid-ascent carries the player back to the hub',() => {
  const v=ship();
  v.player.room=hullOf(v).rooms.find(r => r.type==='ring').id;
  boardRing(v.player);
  for (let i=0;i<420;i++) walkRing(v.player,{},STEP);
  for (let i=0;i<90;i++) walkRing(v.player,{},STEP,true);
  const p=save(v).player;
  const ascending=ridingLift(p);
  for (let i=0;i<250 && p.ring;i++) walkRing(p,{},STEP,ascending);
  assert.ok(!p.ring);
});
