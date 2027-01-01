import assert from 'node:assert/strict';
import test from 'node:test';
import { planetImports } from './planet-imports.mjs';
import { edit, starter } from '../games/spacesimulator/yard-blueprint.mjs';
import { createFlight, impact, inspectFlight } from '../games/spacesimulator/yard-flight.mjs';
import { boarding } from '../games/spacesimulator/mars-explorer-voyage.mjs';
import {
  course, createVoyage, createVoyageStore, destinationName, earthFlight,
  performVoyage, restoreVoyage, voyageFromEarth,
} from '../games/spacesimulator/universe-voyage.mjs';
import { glassLakeVoyage } from '../games/spacesimulator/universe-voyage.test-helper.mjs';

const hook = planetImports();
const { WORLDS, destination } = await import('vidgen/planet-worlds');
const { GIANTS } = await import('vidgen/planet-giants');
const { readArrival } = await import('../games/spacesimulator/mars-explorer-route.mjs');
hook.deregister();

function device(initial=null) {
  const disk = {
    data:initial, getItem() { return this.data; }, setItem(_,text) { this.data = text; },
    open() { return createVoyageStore(()=>disk); },
    port(here) { return boarding(here,disk.open()); },
  };
  return disk;
}

test('every catalogue orbit and seeded moon handles a saved course and a return to the helm',()=>{
  const disk=device(), bp=starter('carrier');
  disk.port('saturn').takeHelm(bp);
  const targets=[...WORLDS,...GIANTS,destination('exo-813-b1'),destination('exo-4294967295-b')];
  for (const body of targets) {
    const {id,name}=body, v=disk.open().voyage;
    assert.equal(destinationName(id),name);
    const port=disk.port(v.here);
    const leg=course(v,id);
    port.depart(null,id);
    assert.equal(disk.open().voyage.transit.to,id);
    port.arrive();
    const at=disk.open().voyage;
    assert.equal(at.here,id);
    assert.equal(at.genesis.month,v.genesis.month+leg.months);
    assert.deepEqual(at.flight.blueprint,bp);
    assert.throws(()=>port.arrive());
  }
});

test('a round trip through a giant keeps the unsaved Earth ship, damaged parts, crew and living colony',()=>{
  const bp=edit(starter(),{op:'add',type:'battery',at:[0,-1,0]});
  const f=createFlight(bp,{site:'orbit'});
  f.batteryKWh/=2;
  f.heat=.51;
  impact(f,bp.root,3);
  const disk=device(), campaign=glassLakeVoyage();
  performVoyage(campaign,{op:'depart',to:'earth'});
  performVoyage(campaign,{op:'skip'});
  const expected=voyageFromEarth(f,campaign);
  assert.ok(disk.open().save(expected));
  for (const to of ['uranus','earth']) {
    const port=disk.port(expected.here);
    const before=inspectFlight(expected.flight).fuelKg;
    performVoyage(expected,{op:'depart',to});
    const ship=port.depart(starter('carrier'),to);
    assert.deepEqual(ship.blueprint,bp);
    assert.ok(inspectFlight(ship).fuelKg<before);
    performVoyage(expected,{op:'skip'});
    port.arrive();
    assert.deepEqual(disk.open().voyage,restoreVoyage(expected));
  }
  assert.deepEqual(earthFlight(disk.open().voyage).health,f.health);
});

test('reload, duplicate clicks and stale tabs cannot charge for a second departure or complete a different trip',()=>{
  const disk=device(), port=disk.port('moon'), stale=disk.port('moon');
  port.depart(starter(),'saturn');
  const paid=disk.data, resumed=disk.port('moon');
  assert.throws(()=>port.depart(null,'mars'),/crossing/);
  assert.throws(()=>resumed.depart(null,'mars'),/crossing/);
  assert.throws(()=>resumed.arrive());
  assert.throws(()=>stale.depart(starter(),'earth'),/tab/);
  assert.equal(disk.data,paid);
  const helm=disk.open();
  performVoyage(helm.voyage,{op:'skip'});
  performVoyage(helm.voyage,{op:'depart',to:'earth'});
  assert.ok(helm.save(helm.voyage));
  const newer=disk.data;
  assert.throws(()=>port.arrive(),/tab/);
  assert.equal(disk.data,newer);
});

test('a forged approach, missing destination, locked course or absent pilot cannot relocate the ship',()=>{
  const disk=device(), v=createVoyage();
  assert.ok(disk.open().save(v));
  const before=disk.data;
  const url=new URL('https://example.org/?world=mars&from=earth&ship=fake');
  const world=destination(url.searchParams.get('world'));
  const legacy=readArrival(url,world);
  assert.equal(legacy.ship,'fake');
  assert.throws(()=>disk.port(world.id).depart(starter(),'moon'),/Mars/);
  for (const id of ['__proto__','unknown','exo-012-b','exo-813-b9','proxima','ember']) {
    assert.throws(()=>disk.port('saturn').depart(null,id));
    assert.throws(()=>createVoyage(starter(),id));
    assert.throws(()=>restoreVoyage({...v,here:id}));
    assert.equal(course(v,id).ok,false);
  }
  assert.equal(disk.data,before);
  for (const action of [{op:'drill',kind:'breach'},{op:'leave'}]) {
    const copy=restoreVoyage(v);
    performVoyage(copy,action);
    const other=device();
    assert.ok(other.open().save(copy));
    assert.throws(()=>other.port('saturn').depart(null,'earth'),/alarm|helm/);
  }
});

test('read-only and corrupt saves stay untouched, including the in-memory checkpoint',()=>{
  for (const data of ['{',JSON.stringify(createVoyage())]) {
    const disk=device(data), port=disk.port('saturn');
    disk.setItem=()=>{throw new Error('quota');};
    assert.throws(()=>port.depart(starter(),'mars'));
    assert.throws(()=>port.arrive());
    assert.ok(!port.store.voyage?.transit);
    assert.equal(disk.data,data);
  }
});
