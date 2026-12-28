import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, starter } from './yard-blueprint.mjs';
import { COURSES, startCourse } from './yard-course.mjs';
import { activeGate, LIMITS } from './flight.mjs';
import { STEP, stage, startEVA } from './yard-flight.mjs';

for (const {id,name} of COURSES) {
  test(name+' · an assisted engineering tug completes the original route using its own RCS',() => {
    const bp = starter('tug');
    const course = startCourse(bp,id,{mode:'engineering',environment:'air'});
    const {flight,route} = course;
    const fuel = course.info.mono;
    assert.equal(flight.blueprint,bp);
    assert.equal(flight.environment,'orbit');
    while (!flight.result && flight.elapsed<60) course.step({},true);
    assert.equal(flight.result,'Docked',JSON.stringify(course.info));
    assert.equal(activeGate(route),undefined);
    assert.ok(course.info.offset<=LIMITS.offset && course.info.drift<=LIMITS.drift);
    assert.ok(course.info.closing<=LIMITS.closing);
    assert.ok(course.info.mono<fuel && course.info.mono>0);
    const elapsed = flight.elapsed;
    course.step({forward:1});
    assert.equal(flight.elapsed,elapsed);
  });
}

test('manual coasting after a short RCS burn docks a tug on final',() => {
  const {flight,step,route} = startCourse(starter(),'final');
  assert.equal(flight.position[2],5.5);
  assert.equal(route.range,2.5);
  while (!flight.result && flight.elapsed<10) step({forward:flight.elapsed<.5 ? 1 : 0});
  assert.equal(flight.result,'Docked');
});

test('the collar position and speed include the mount, attitude and angular motion',() => {
  const bp = edit(starter(),{op:'move',id:'p1',at:[0,1,0]});
  const {flight,route,sample} = startCourse(bp,'final');
  assert.deepEqual(flight.position,[0,-2,3.5]);
  flight.omega = [0,0,1];
  sample();
  assert.ok(route.vx < -1.5);
  assert.equal(route.y,0);
  flight.quaternion = [0,0,1,0];
  sample();
  assert.equal(route.y,-4);
});

test('guidance translates along a side port without artificial velocity or fuel',() => {
  const bp = edit(starter(),{op:'rotate',id:'p1',axis:'x'});
  const {flight,step} = startCourse(bp,'final');
  const input = step({},true);
  assert.ok(input.up>0);
  assert.ok(flight.velocity[2]<0 && Math.abs(flight.velocity[1])<1e-9);
  while (!flight.result && flight.elapsed<12) step({},true);
  assert.equal(flight.result,'Docked');
});

test('the trials require a free outer port and actual RCS, including after staging',() => {
  assert.throws(() => startCourse(edit(starter(),{op:'delete',id:'p1'}),'final'),/docking port/);
  assert.throws(() => startCourse(starter('station'),'halo'),/RCS/);
  const course = startCourse(edit(starter(),{op:'stage',id:'p1',stage:1}),'final');
  stage(course.flight);
  course.sample();
  assert.equal(course.flight.result,'Port lost');

  const dry = startCourse(starter(),'kestrel');
  for (const key in dry.flight.fuelKg) dry.flight.fuelKg[key] = 0;
  dry.step({},true);
  assert.equal(dry.info.accel,0);
  assert.deepEqual(dry.flight.velocity,[0,0,0]);
});

test('gates check the crossing, and failed attempts leave fresh starts untouched',() => {
  const bp = starter();
  const course = startCourse(bp,'slalom');
  const {flight} = course;
  flight.position = [0,0,33+.005];
  course.sample();
  course.step();
  assert.equal(flight.result,'Missed gate');
  const retry = startCourse(bp,'slalom');
  assert.equal(retry.route.gateIndex,0);
  assert.equal(retry.route.range,40);
  assert.equal(retry.flight.result,null);
  retry.flight.position[0] = 15.01;
  retry.step();
  assert.equal(retry.flight.result,'Out of range');
});

test('terminal approach checks each docking limit and requires the pilot on board',() => {
  for (const [reason,offset,drift,closing] of [
    ['Docked',0,0,.3],
    ['Missed port',LIMITS.offset+.01,0,.3],
    ['Excess drift',0,LIMITS.drift+.01,.3],
    ['Hard contact',0,0,LIMITS.closing+.01],
    ['Misaligned port',0,0,.3],
    ['Uncrewed contact',0,0,.3],
  ]) {
    const {flight,step,sample} = startCourse(starter(),'final');
    flight.velocity = [drift,0,-closing];
    flight.position = [offset,0,3+closing*STEP/2];
    if (reason==='Misaligned port') flight.quaternion = [0,0,1,0];
    if (reason==='Uncrewed contact') startEVA(flight);
    sample();
    step();
    assert.equal(flight.result,reason);
  }
});
