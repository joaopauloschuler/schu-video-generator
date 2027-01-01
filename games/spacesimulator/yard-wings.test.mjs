import test from 'node:test';
import assert from 'node:assert/strict';
import { Box3, Group, Mesh, Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { edit, exportBlueprint, importBlueprint, newBlueprint, sockets, starter } from './yard-blueprint.mjs';
import { createDraft } from './yard-draft.mjs';
import { resolveForces, vehicle } from './yard-engineering.mjs';
import { STEP, analyze, canCoast, createFlight, inspectFlight, restoreFlight, stage, stepFlight, worldPoint } from './yard-flight.mjs';
import { separatedStages } from './yard-separation.mjs';
import { groundContact } from './yard-launch.mjs';
import { atmosphere } from './yard-systems.mjs';
import { bounds } from './yard-spatial.mjs';
import { collide } from './yard-docking.mjs';
import { airframe, surfaceMotion, wideWing } from './yard-sailplane.mjs';

const near = (a,b) => assert.ok(Math.abs(a-b)<1e-7,a+' ≠ '+b);
const pair = (type, scale=1) => edit(newBlueprint(),{ op:'add',type,scale,at:[1,0,0],mirror:true });
const wings = ['gliderWing','deltaWing','swingWing'];

function windTunnel(type,sweep=0) {
  const bp = pair(type);
  const f = createFlight(bp,{ environment:'air', position:[0,0,0], sweep });
  const report = inspectFlight(f), ship = vehicle(bp,f);
  const air = atmosphere(f,ship,new Vector3(0,0,-100),STEP);
  const forces = resolveForces(ship);
  near(forces.torque.z,0);
  near(report.wing.lateral,0);
  return { ...report, ...air, ...forces };
}

test('broad panels trade speed and root strength for low-speed lift', () => {
  const [long,delta,open] = wings.map(type => windTunnel(type));
  const swept = windTunnel('swingWing',1);
  assert.ok(long.wing.stallMS < open.wing.stallMS && open.wing.stallMS < delta.wing.stallMS);
  assert.ok(long.liftN > open.liftN && open.liftN > delta.liftN);
  assert.ok(delta.dragN < long.dragN && delta.heatKW < long.heatKW);
  assert.ok(long.loadRatio>1 && long.weakId!=='p1' && delta.loadRatio<.2);
  assert.ok(long.massKg < open.massKg && open.massKg < delta.massKg);
  assert.ok(open.wing.aft < swept.wing.aft && open.wing.stallMS < swept.wing.stallMS);
  for (const key of ['liftN','dragN','heatKW','loadRatio']) assert.ok(open[key]>swept[key],key);
  near(open.massKg,swept.massKg);
  const f = createFlight(pair('gliderWing'),{environment:'air',position:[0,100,0]});
  stepFlight(f);
  assert.ok(f.health[f.readings.weakId]<1);
});

test('wing loading tracks scale, health, off-axis panels and reflected placement previews', () => {
  for (const type of wings) {
    const draft = createDraft({draft:newBlueprint(),list:[],saveDraft() {}});
    draft.start(type);
    const at = [1,0,0], preview = draft.preview(at,true);
    assert.deepEqual(preview.part.map(p => p.side),[1,-1]);
    draft.place(at,true);
    assert.deepEqual(draft.report,preview.report);
    assert.deepEqual(importBlueprint(exportBlueprint(draft.bp)),draft.bp);
    const smaller = analyze(pair(type,.5));
    near(draft.report.liftM2,4*smaller.liftM2);
    near(draft.report.liftM2*1.25**2,analyze(pair(type,1.25)).liftM2);
    const damaged = analyze(draft.bp,{health:{p2:0}});
    near(damaged.wing.loading,2*draft.report.wing.loading);
    assert.ok(damaged.wing.lateral < 0);
    const single = edit(draft.bp,{op:'delete',id:'p3'});
    const turned = edit(single,{op:'rotate',axis:'z',id:'p2'});
    assert.equal(analyze(turned).wing,undefined);
    assert.ok(bounds(turned).max.y>8);
  }
});

test('the swept arc blocks sockets, including after moving and rotating a section', () => {
  const bp = edit(newBlueprint(),{ op:'add',type:'swingWing',at:[-1,0,0] });
  assert.ok(!sockets(bp).some(p => p.at.join()==='-2,0,0'));
  assert.throws(() => edit(bp,{op:'add',type:'truss',at:[-3,0,4]}),/wing space/);
  const draft = createDraft({draft:bp,list:[],saveDraft() {}});
  draft.select('p2');
  draft.moveSection();
  draft.liftSection();
  draft.change({op:'rotate',axis:'z'});
  const at = [0,-1,0];
  assert.ok(draft.section.sockets.some(s => s.at.join()===at.join()));
  const preview = draft.preview(at);
  draft.place(at);
  assert.deepEqual(draft.bp.parts[1],preview.part[0]);
  assert.ok(bounds(draft.bp).min.y < -11);
  assert.throws(() => edit(draft.bp,{op:'add',type:'truss',at:[0,-3,4]}),/wing space/);
  for (const type of wings) {
    const swapped = edit(draft.bp,{op:'replace',id:'p2',type});
    assert.equal(swapped.parts[1].side,-1);
    assert.ok(bounds(swapped).min.y < -10);
  }
  assert.equal(edit(draft.bp,{op:'replace',id:'p2',type:'truss'}).parts[1].side,undefined);
});

test('Falcon takes off level and can sweep at speed without damaging a joint', () => {
  const f = createFlight(starter('falcon'),{site:'runway',mode:'engineering'});
  while (f.grounded && f.elapsed<6) stepFlight(f,{ throttle:1 });
  assert.ok(!f.grounded && f.elapsed>3 && f.elapsed<4 && -f.velocity[2]>55);
  while (f.elapsed<15) stepFlight(f,{ throttle:1,sweep:f.elapsed>9 ? 1 : 0 });
  assert.equal(f.sweep,1);
  assert.ok(f.position[1]>60 && -f.velocity[2]>170 && f.heat<.1);
  assert.ok(Object.values(f.health).every(h => h===1));
  assert.equal(f.result,null);
});

test('mid-sweep save continues in orbit and reversing preserves the world mass-centre trajectory', () => {
  const bp = starter('falcon'), coast = createFlight(bp,{site:'orbit',mode:'engineering'});
  const f = restoreFlight(JSON.parse(JSON.stringify(coast)));
  stepFlight(f,{sweep:1});
  stepFlight(coast);
  assert.ok(!canCoast(f) && f.sweep>0 && f.sweep<1);
  const copy = restoreFlight(JSON.parse(JSON.stringify(f)));
  assert.throws(() => restoreFlight({...copy,sweepTarget:2}));
  for (let i=0;i<2/STEP;i++) {
    stepFlight(f);
    stepFlight(copy);
    stepFlight(coast);
  }
  assert.equal(f.sweep,1);
  assert.deepEqual(copy,f);
  assert.equal(f.readings.liftN+f.readings.dragN,0);
  assert.ok(canCoast(f));
  for (const target of [0,1,0]) {
    stepFlight(f,{sweep:target});
    stepFlight(coast);
    worldPoint(f,inspectFlight(f).com).forEach((n,i) => near(n,worldPoint(coast,inspectFlight(coast).com)[i]));
  }
  assert.deepEqual(f.velocity,coast.velocity);
});

test('an unpowered, freely rolling ship spins faster as its wings sweep in', () => {
  const bp = pair('swingWing'), f = createFlight(bp,{omega:[0,0,.5]});
  f.batteryKWh = 0;
  const momentum = () => new Vector3(...f.omega).applyMatrix3(vehicle(bp,f).inertia).z;
  const initial = momentum();
  for (let i=0;i<2/STEP;i++) stepFlight(f,{assist:false,sweep:1});
  assert.equal(f.sweep,1);
  assert.ok(f.omega[2]>.5);
  near(momentum(),initial);
});

test('a moving wingtip can strike a stationary craft during sweep', () => {
  const f = createFlight(starter('falcon')), before = {...f};
  const host = createFlight(newBlueprint(),{position:[14.12,.28,7.62]});
  const others = [{id:'station',body:host,prior:host}];
  assert.equal(collide(f,host,before,others),null);
  stepFlight(f,{sweep:1});
  const hit = collide(f,host,before,others);
  assert.ok(hit.speedMps>4 && hit.speedMps<6);
  assert.ok(f.health[hit.partId]<1 && host.health[hit.targetPartId]<1);
});

test('released panels tumble about their swept centres after the ship loses sweep controls', () => {
  const bp = edit(pair('swingWing'),{op:'stage',id:'p2',stage:1,mirror:true});
  const f = createFlight(bp,{sweep:1}), sweep = f.sweep;
  const panels = separatedStages(f,stage(f),sweep);
  assert.equal(panels.length,2);
  assert.equal(f.sweep,undefined);
  assert.equal(f.sweepTarget,undefined);
  for (const panel of panels) {
    const centre = bounds(panel.blueprint,sweep).getCenter(new Vector3());
    const group = new Group();
    assert.ok(panel.place(group,1,new Vector3()));
    const drift = group.localToWorld(centre.clone()).sub(centre);
    near(drift.normalize().dot(centre.normalize()),1);
  }
});

test('wingtips can touch the runway or strike a nearby craft that swept panels clear', () => {
  function encounter(sweep) {
    const f = createFlight(starter('falcon'),{sweep});
    const host = createFlight(newBlueprint(),{position:[13,0,5]});
    const q = new Quaternion().setFromAxisAngle(new Vector3(0,0,1),.3);
    const contact = groundContact(vehicle(f.blueprint,f),q,f);
    assert.equal(contact.b.part.type,'swingWing');
    return collide(f,host,f,[{id:'station',body:host,prior:host}]);
  }
  assert.equal(encounter(0).type,'impact');
  assert.equal(encounter(1),null);
});

// Run the same loft and hinge transforms as the browser without a renderer.
function section() {
  const extras = new Group();
  return { extras,section,rod(){},box(){},
    add(color,geometry,at=[0,0,0]) {
      const mesh = new Mesh(geometry);
      mesh.position.fromArray(at);
      extras.add(mesh);
    },
    finish(name) { extras.name=name; return extras; },
  };
}

test('segmented tips strike at the height of the rendered wing skin', () => {
  const q = new Quaternion().setFromAxisAngle(new Vector3(0,0,1),-.24);
  for (const key of ['albatross','dragonfly','condor','blackSwan']) {
    const f = createFlight(starter(key));
    const {b,height,wheel} = groundContact(vehicle(f.blueprint,f),q,f);
    assert.ok(!wheel && b.part.type.endsWith('Tip') && b.at.x>0);
    const builder = section();
    airframe(builder,b.part.type,b);
    const mesh = builder.finish('tip'), plane = new Group();
    mesh.position.copy(b.at);
    plane.add(mesh);
    plane.quaternion.copy(q);
    const box = new Box3().setFromObject(plane,true);
    assert.ok(Math.abs(box.min.y+height)<.01,key);
  }
});

test('mirrored meshes swing aft together inside their predicted envelopes', () => {
  for (const type of wings) {
    const b = section();
    wideWing(b,type);
    for (const part of pair(type).parts.slice(1)) {
      const shell = b.finish(type).clone();
      shell.scale.x = part.side;
      shell.position.fromArray(part.at).multiplyScalar(2);
      const update = surfaceMotion(shell);
      const spread = new Box3().setFromObject(shell,true);
      assert.ok(bounds({parts:[part]}).containsBox(spread),type);
      assert.ok(spread.getSize(new Vector3()).x>8);
      if (type!=='swingWing') continue;
      update({},1);
      const swept = new Box3().setFromObject(shell,true);
      assert.ok(bounds({parts:[part]},1).containsBox(swept));
      assert.ok(swept.getSize(new Vector3()).x<6 && swept.max.z>9);
    }
  }
});
