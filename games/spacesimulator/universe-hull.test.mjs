import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, links, newBlueprint, PITCH, starter, validateBlueprint } from './yard-blueprint.mjs';
import { analyze, board, createFlight, impact, resolveHatch, restoreFlight, startEVA, stepFlight } from './yard-flight.mjs';
import { startExpedition } from './yard-expedition.mjs';
import { buildHull, isolate, pressureZone, route } from './universe-hull.mjs';

const add = (bp,type,at,rotation) => edit(bp,{ op:'add', type, at, rotation });
const axes = [[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]];
const reload = f => restoreFlight(JSON.parse(JSON.stringify(f)));

test('Solstice has a forward panorama, living spaces, loops and a balanced engineering launch to Proxima', () => {
  const bp = starter('flagship');
  const hull = buildHull(bp);
  const bridge = hull.byId.get(bp.root);
  assert.equal(bridge.type,'bridge');
  assert.ok(bridge.windows[0].panoramic);
  assert.deepEqual(bridge.windows[0].normal,[0,0,-1]);
  assert.equal(hull.decks.length,3);
  assert.equal(hull.rooms.filter(r => r.doors.length === 1).length,2);
  for (const type of ['airlock','ring','habitat','science','greenhouse','cargo','antenna']) {
    const room = hull.rooms.find(r => r.type === type);
    assert.ok(route(hull,hull.root,room.id).length);
  }
  const options = { mode:'engineering' };
  const report = analyze(bp,options);
  assert.deepEqual(report.errors,[]);
  assert.deepEqual(report.warnings,[]);
  assert.ok(report.outputKW > report.powerKW && report.coolingKW > report.heatKW);
  assert.ok(report.thrustN && report.rcsN && report.deltaV > 0);
  assert.ok(Math.hypot(...report.torqueNm) < 1e-8);
  assert.equal(startExpedition(bp,'proxima',options).flight.deflector,100);
});

test('deck graph follows every joint both ways, including six directions and rotated service ducts', () => {
  let bp = newBlueprint('Hub');
  for (const at of axes) bp = add(bp,'rcs',at,[90,0,0]);
  const hull = buildHull(bp);
  const hub = hull.byId.get(bp.root);
  assert.equal(hub.hatch,null);
  assert.deepEqual(hub.windows,[]);
  assert.equal(hub.doors.length,6);
  assert.equal(hull.doors.length,links(bp).length);
  for (const door of hub.doors) {
    const other = hull.byId.get(door.to);
    assert.equal(other.kind,'duct');
    assert.deepEqual(other.forward,[0,1,0]);
    assert.deepEqual(door.normal,other.part.at);
    assert.deepEqual(other.center,other.part.at.map(n => PITCH*n));
    assert.deepEqual(door.position,other.doors[0].position);
    assert.equal(door.id,other.doors[0].id);
    assert.equal(other.doors[0].to,hub.id);
    assert.deepEqual(other.doors[0].normal,door.normal.map(n => -n || 0));
    assert.equal(hull.decks[other.deck-1].y,other.center[1]);
  }
  assert.equal(startEVA(createFlight(bp)).hatchId,hull.hatches[0].id);
});

test('routing goes around hazards while closing bulkheads isolates only the breached room', () => {
  let bp = add(newBlueprint(),'hull',[1,0,0]);
  bp = add(add(bp,'reactor',[0,0,1]),'cargo',[1,0,1]);
  const hull = buildHull(bp);
  const blocked = new Set(['p2']);
  assert.deepEqual(route(hull,'p1','p4',{ blocked }),['p1','p3','p4']);
  assert.equal(pressureZone(hull,'p1').size,4);
  const closed = isolate(hull,'p3');
  assert.deepEqual(route(hull,'p1','p4',{ closed }),['p1','p2','p4']);
  assert.deepEqual(route(hull,'p1','p4',{ closed,blocked }),[]);
  assert.deepEqual(pressureZone(hull,'p3',closed),new Set(['p3']));
  assert.equal(pressureZone(hull,'p1',closed).size,3);
  assert.deepEqual(route(hull,'p1','p1'),['p1']);
  assert.deepEqual(route(hull,'p1','unknown'),[]);
});

test('all starter modules are reachable, and windows and hatches never share a face or open onto a room', () => {
  for (const key of ['tug','station','carrier','explorer','flagship']) {
    const hull = buildHull(starter(key));
    assert.equal(pressureZone(hull,hull.root).size,hull.blueprint.parts.length);
    for (const room of hull.rooms) {
      const openings = [...room.doors,...room.windows];
      if (room.hatch) openings.push(room.hatch);
      assert.equal(new Set(openings.map(o => o.normal.join())).size,openings.length);
    }
  }
});

test('an empty cell sealed inside a shell is not an exit to space', () => {
  const bp = newBlueprint('Shell','bridge');
  const parts = [];
  for (const x of [-1,0,1]) for (const y of [-1,0,1]) for (const z of [-1,0,1]) {
    if (!x && !y && !z) continue;
    const type = !x && !y && z === 1 ? 'bridge' : !x && y === -1 && !z ? 'airlock' : 'hull';
    parts.push({ ...bp.parts[0], id:'b'+parts.length, at:[x,y,z], type });
  }
  const root = parts.find(p => p.type === 'bridge').id;
  const hull = buildHull({ ...bp, parts, root });
  assert.deepEqual(resolveHatch(createFlight(hull.blueprint)).normal,[0,-1,0]);
  assert.deepEqual(hull.byId.get(root).windows,[]);
});

test('airlocks honor rotation, avoid equipment clearances and may open beyond the build boundary', () => {
  let bp = add(newBlueprint(),'airlock',[0,0,1],[0,0,270]);
  bp = add(bp,'chemical',[1,0,0]);
  const exit = resolveHatch(createFlight(bp));
  assert.deepEqual(exit.normal,[0,-1,0]);
  const edge = validateBlueprint({ ...bp, parts:bp.parts.map(p => ({ ...p,at:[p.at[0],p.at[1]+64,p.at[2]] })) });
  const f = createFlight(edge);
  assert.deepEqual(startEVA(f,edge.root).hatchFace,[0,1,0]);
  assert.deepEqual(reload(f).eva,f.eva);
});

test('a legacy anchor in an exhaust cell migrates, and a modern save must match the installed face', () => {
  let bp = add(newBlueprint(),'airlock',[0,0,1],[0,0,270]);
  bp = add(bp,'chemical',[1,0,0]);
  const f = createFlight(bp);
  const safe = startEVA(f);
  f.eva = { ...safe, hatchFace:[1,0,0], hatch:[1.65,0,2], position:[2,0,2] };
  assert.throws(() => reload(f), /tether/);
  delete f.eva.hatchFace;
  const copy = reload(f);
  assert.deepEqual(copy.eva,{ ...safe, position:f.eva.position });
  assert.deepEqual(reload(copy).eva,copy.eva);
});

test('preferred airlock persists after failure, new exits skip destroyed locks and fall back to the bridge', () => {
  let bp = add(newBlueprint(),'airlock',[0,0,1]);
  bp = add(bp,'airlock',[0,0,2],[0,0,90]);
  const f = createFlight(bp);
  assert.equal(resolveHatch(f).id,'p2');
  assert.equal(startEVA(f,'p3').hatchId,'p3');
  assert.deepEqual(f.eva.hatchFace,[-1,0,0]);
  assert.deepEqual(f.eva.hatch,[-1.65,0,4]);
  impact(f,'p3',20);
  stepFlight(f,{ up:1 });
  const copy = reload(f);
  assert.deepEqual(copy.eva,f.eva);
  delete f.eva.hatchFace;
  assert.deepEqual(reload(f).eva,copy.eva);
  copy.eva.hatchFace = [0,1,0];
  assert.throws(() => reload(copy),/tether/);
  board(f);
  assert.equal(startEVA(f,'p3').hatchId,'p2');
  board(f);
  impact(f,'p2',20);
  assert.equal(startEVA(f).hatchId,bp.root);
});

test('buried airlocks are skipped and the winch rescues a legacy suit anchored inside the ship', () => {
  let bp = add(newBlueprint(),'airlock',[0,0,1]);
  for (const [x,y,z] of axes.slice(0,5)) bp = add(bp,'hull',[x,y,z+1]);
  bp = add(bp,'airlock',[0,0,3]);
  const f = createFlight(bp);
  const exit = resolveHatch(f,'p2');
  assert.equal(exit.id,bp.parts.at(-1).id);
  assert.equal(buildHull(bp).byId.get('p2').hatch,null);
  f.eva = { hatchId:'p2', hatch:[0,0,2], position:[0,0,2], tetherM:12 };
  const copy = reload(f);
  assert.equal(copy.eva.hatchId,exit.id);
  assert.deepEqual(copy.eva.position,f.eva.position);
  for (let i=0; copy.eva && i<120; i++) stepFlight(copy,{ reel:true });
  assert.equal(copy.eva,null);
});
