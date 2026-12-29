import { test } from 'node:test';
import assert from 'node:assert/strict';
import { starter, newBlueprint } from './yard-blueprint.mjs';
import { createFlight, restoreFlight, stepFlight, worldDirection, STEP } from './yard-flight.mjs';
import { PAD } from './yard-launch.mjs';
import { flightTape } from './yard-replay.mjs';

function fly(f,seconds,input={}) {
  for (let i=0; i<Math.round(seconds/STEP); i++) stepFlight(f,input);
}

test('three trial sites use the same design and leave specialist defaults alone', () => {
  const bp = starter('explorer');
  for (const site of ['orbit','runway','pad']) {
    const f = createFlight(bp,{site,mode:'engineering'});
    assert.deepEqual(f.blueprint,bp);
    assert.equal(f.environment,site==='orbit' ? 'orbit' : 'air');
    assert.equal(restoreFlight(JSON.parse(JSON.stringify(f))).site,site);
    assert.throws(() => createFlight(newBlueprint(),{site,mode:'engineering'}));
    assert.equal(createFlight(newBlueprint(),{site}).mode,'creative');
  }
  assert.equal(createFlight(bp,{environment:'air'}).site,undefined);
  assert.throws(() => createFlight(bp,{site:'hangar'}),/Choose/);
});

test('Swift rolls on its wheels until its wings support the weight', () => {
  const f = createFlight(starter('explorer'),{site:'runway'});
  const start = [...f.position];
  assert.equal(start[1],1.45);
  fly(f,.2);
  assert.deepEqual(f.position,start);
  assert.deepEqual(f.velocity,[0,0,0]);
  assert.deepEqual(f.quaternion,[0,0,0,1]);
  fly(f,1,{throttle:1});
  assert.ok(f.grounded && f.position[2]<start[2] && f.velocity[2]<-10);
  assert.equal(f.position[1],start[1]);
  assert.equal(f.velocity[1],0);
  const rolling = restoreFlight(JSON.parse(JSON.stringify(f)));
  fly(rolling,3,{throttle:1});
  assert.ok(!rolling.grounded && rolling.position[1]>start[1] && rolling.velocity[1]>0);
  assert.equal(rolling.result,null);
});

test('pad hold-down releases under thrust, then gentle contact ends the flight', () => {
  const f = createFlight(starter('tug'),{site:'pad',mode:'engineering'});
  const tape = flightTape({flight:f,input:{},options:{}});
  assert.ok(worldDirection(f,[0,0,-1])[1]>.99999);
  const start = [...f.position];
  assert.ok(Math.abs(start[1]-(PAD.height+4.8))<1e-8);
  fly(f,.5,{throttle:.1,pitch:1});
  assert.deepEqual(f.position,start);
  assert.deepEqual(f.velocity,[0,0,0]);
  assert.ok(f.grounded && f.readings.thrustN>0);
  fly(f,.5,{throttle:1});
  tape.record();
  assert.ok(!f.grounded && f.position[1]>start[1]+1 && f.velocity[1]>1);
  assert.equal(tape.at(0).flight.site,'pad');
  assert.equal(tape.at(0).flight.grounded,true);
  f.velocity = [0,-.4,0];
  f.position[1] = start[1]+.02;
  fly(f,.1);
  assert.equal(f.result,'Landed');
  assert.ok(Math.abs(f.position[1]-start[1])<1e-8);
});

test('field ships wait for the pilot on either surface', () => {
  for (const key of ['albatross','cirrus']) for (const site of ['runway','pad']) {
    const f = createFlight(starter(key),{site,mode:'engineering'});
    const start = [...f.position];
    fly(f,.1);
    assert.equal(f.field,0);
    assert.deepEqual(f.position,start);
    fly(f,.4,{field:1});
    assert.equal(f.result,null);
    assert.ok(!f.grounded && f.position[1]>start[1]);
  }
});
