import assert from 'node:assert/strict';
import test from 'node:test';
import { PerspectiveCamera, Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { newBlueprint } from './yard-blueprint.mjs';
import { REACH, evaDistance } from './yard-flight.mjs';
import { route } from './universe-hull.mjs';
import { createVoyage, hullOf, stepVoyage, performVoyage, restoreVoyage, crossDoor } from './universe-voyage.mjs';
import { accessible, duty, exitPlan, approachPath, suitInput, frameSuit } from './universe-response.mjs';

function start(v,kind) {
  performVoyage(v,{op:'drill',kind});
  performVoyage(v,{op:'leave'});
  const exit=exitPlan(v);
  const path=route(hullOf(v),v.player.room,exit.id);
  for (const to of path.slice(1)) crossDoor(v,to);
  performVoyage(v,{op:'eva'});
}

test('dispatch to an isolated leak works across the sealed door',()=>{
  const v=createVoyage(), [ana,sol]=v.crew;
  assert.match(duty(v,sol),/20%/);
  const {id}=performVoyage(v,{op:'drill',kind:'breach'});
  assert.ok(accessible(v,id));
  performVoyage(v,{op:'isolate'});
  assert.ok(!accessible(v,id));
  assert.ok(accessible(v,exitPlan(v).id));
  performVoyage(v,{op:'assign',id,crew:ana.id,job:'station'});
  assert.match(duty(v,ana),/Blocked/);
  performVoyage(v,{op:'assign',id,crew:ana.id,job:'repair'});
  for (let i=0;i<10;i++) stepVoyage(v);
  assert.match(duty(v,ana),/Repairing/);
  for (let i=0;i<320;i++) stepVoyage(v);
  assert.ok(!v.incident && accessible(v,id));
});

test('outside a damaged vessel, physical thrust gets within reach after reload, repair clears damage and reel returns to the hatch',()=>{
  const v=createVoyage();
  start(v,'breach');
  const {id}=v.incident, hatch=v.player.room;
  const route=approachPath(v,id);
  assert.ok(route.length>2);
  for (const point of route) assert.ok(!hullOf(v).rooms.some(r=>r.center.join()===point.join()));
  for (let i=0;i<48;i++) stepVoyage(v,suitInput({},0,v.flight.eva.position,route));
  const resumed=restoreVoyage(JSON.parse(JSON.stringify(v)));
  const f=resumed.flight;
  assert.ok(evaDistance(f,id)>REACH);
  const path=approachPath(resumed,id);
  for (let i=0;path.length && i<900;i++) stepVoyage(resumed,suitInput({},0,f.eva.position,path));
  assert.ok(evaDistance(f,id)<=REACH);
  performVoyage(resumed,{op:'repair',id});
  assert.equal(f.health[id],1);
  assert.equal(resumed.incident,null);
  for (let i=0;f.eva && i<240;i++) stepVoyage(resumed,{reel:true});
  assert.ok(!f.eva && !resumed.player.seated);
  assert.equal(resumed.player.room,hatch);
});

test('a single command pod gets remote engineering and a usable escape hatch under blackout',()=>{
  const v=createVoyage(newBlueprint('Pod','computer'));
  assert.ok(v.crew[0].remote);
  start(v,'blackout');
  assert.equal(exitPlan(v).kind,'escape');
  const {id}=v.incident;
  assert.deepEqual(approachPath(v,id),[]);
  performVoyage(v,{op:'repair',id});
  performVoyage(v,{op:'board'});
  assert.equal(v.incident,null);
  performVoyage(v,{op:'sit'});
});

test('camera-relative steering cancels a guided run even at the tether limit',()=>{
  const v=createVoyage();
  start(v,'breach');
  const {eva}=v.flight;
  eva.position=eva.hatch.map((x,i)=>x+(i===0?eva.tetherM:0));
  const path=approachPath(v,v.incident.id);
  assert.ok(path.length);
  const manual=suitInput({forward:1},Math.PI/2,eva.position,path);
  assert.equal(manual.right,-1);
  assert.ok(Math.abs(manual.forward)<1e-6);
  assert.deepEqual(path,[]);
});

test('EVA framing keeps both the target and astronaut clear of the HUD as the ship rotates',()=>{
  const v=createVoyage(), camera=new PerspectiveCamera();
  start(v,'blackout');
  const f=v.flight, target=hullOf(v).byId.get(v.incident.id).center;
  const attitude=new Quaternion(.2,.1,.3,.6).normalize();
  f.quaternion=attitude.toArray();
  for (const layout of [[390,844,251,164],[1360,768,195,110]]) {
    const [width,height,top,bottom]=layout;
    frameSuit(camera,f,target,.71,.39,1.09,...layout);
    for (const point of [target,f.eva.position]) for (const offset of [-1,1]) {
      const q=new Vector3(...point);
      q.y+=offset;
      q.applyQuaternion(attitude).project(camera);
      assert.ok(Math.abs(q.x)<1 && Math.abs(q.z)<1);
      assert.ok((1-q.y)*height/2>top && (1+q.y)*height/2>bottom);
    }
  }
});
