import test from 'node:test';
import assert from 'node:assert/strict';
import { starter } from './yard-blueprint.mjs';
import { createFlight, stage, impact, startEVA, board } from './yard-flight.mjs';
import { flightTape } from './yard-replay.mjs';
import { movieFormat, startMovie } from './yard-movie.mjs';

test('scrubbing across damage, separation and EVA preserves the live ship and each earlier pose', () => {
  const flight = createFlight(starter('carrier'));
  const design = flight.blueprint, input = {right:1};
  const tape = flightTape({flight,input,options:{}});
  flight.elapsed = 1;
  const booster = stage(flight)[0];
  const id = flight.blueprint.root;
  impact(flight,id,7);
  const health = flight.health[id];
  assert.ok(health<1);
  const suit = startEVA(flight), start = [...suit.position];
  tape.record();
  flight.health[id] = 1;
  input.right = -1;
  flight.elapsed = 2;
  suit.position[0] += 2;
  tape.record();
  assert.equal(tape.at(1.5).flight.eva.position[0],start[0]+1);
  board(flight);
  tape.record(true);
  const live = JSON.stringify(flight);
  assert.equal(tape.at(0).flight.blueprint,design);
  assert.equal(tape.at(0).flight.health[booster.id],1);
  assert.equal(tape.at(0).flight.health[id],1);
  assert.equal(tape.at(1).flight.health[booster.id],undefined);
  assert.equal(tape.at(1).flight.health[id],health);
  assert.equal(tape.at(1).input.right,1);
  assert.deepEqual(tape.at(1).flight.eva.position,start);
  assert.equal(tape.at(2).flight.eva,null);
  assert.equal(JSON.stringify(flight),live);
});

test('replay uses pilot time, limits history and stores independent visiting vessels', () => {
  const flight = createFlight(starter('tug')), station = createFlight(starter('station'));
  const visitor = {id:'station',flight:station,controls:{up:1}};
  const tape = flightTape({flight,options:{nearby:() => [visitor]}});
  for (let i=1;i<=320;i++) {
    flight.elapsed = i/10;
    station.position[0] = i;
    tape.record();
  }
  station.position[0] = -1;
  visitor.controls.up = 0;
  assert.equal(tape.duration,30);
  assert.equal(tape.at(-1).flight.elapsed,2);
  assert.equal(tape.at(0).nearby[0].flight.position[0],20);
  assert.equal(tape.at(30).nearby[0].controls.up,1);
  assert.equal(tape.at(99).nearby[0].flight.position[0],320);
  assert.ok(Math.abs(tape.at(3.05).nearby[0].flight.position[0]-50.5)<1e-6);
});

test('browser movie format selection falls back to MP4 or PNG', () => {
  const canvas = {captureStream() {}};
  const mp4 = {isTypeSupported:type => type==='video/mp4'};
  assert.equal(movieFormat(canvas,mp4),'video/mp4');
  assert.equal(movieFormat({},mp4),null);
  assert.equal(movieFormat(canvas,null),null);
  assert.equal(movieFormat(canvas,{isTypeSupported:() => false}),null);
});

test('movie export keeps the last chunk and stops tracks on finish, cancel and encoder failure', async () => {
  let stopped = 0, callback = 0, movie;
  const canvas = {captureStream:() => ({getTracks:() => [{stop() { stopped++; }}]})};
  class Recorder {
    start() { this.state = 'recording'; }
    stop() {
      this.state = 'inactive';
      this.ondataavailable({data:new Blob(['clip'])});
      this.onstop();
    }
  }
  function done(blob) { callback++; movie = blob; }
  startMovie(canvas,'video/webm',done,Recorder).stop();
  assert.equal(await movie.text(),'clip');
  assert.equal(movie.type,'video/webm');
  startMovie(canvas,'video/webm',done,Recorder).cancel();
  class Broken extends Recorder {
    start() { throw new Error('unsupported'); }
  }
  assert.throws(() => startMovie(canvas,'video/webm',done,Broken),/unsupported/);
  assert.equal(stopped,3);
  assert.equal(callback,1);
});
