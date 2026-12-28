import assert from 'node:assert/strict';
import test from 'node:test';
import { proximaSurfaceFields, proximaSurfacePlan, PROXIMA_SURFACE_STAGES } from './proxima-surface.mjs';
import { PROXIMA_BUILD, PROXIMA_PAD, proximaHeight } from './proxima-world.mjs';
import { proximaCamera, outpostSite, obscuresRover } from './proxima-camera.mjs';
import { proximaRadar } from './proxima-radar.mjs';
import { titanTerrain } from './titan-terrain.mjs';

const start = proximaSurfaceFields();
const screens = [[1280,800,510],[390,844,340],[740,330,105]].map(([width,height,room]) => ({
  width, height, left: width/2-22, right: width/2-16, centerY: height/2, up: room*.6, down: room*.4,
}));
const camera = (f,v) => proximaCamera(f, proximaSurfacePlan(f), v, v.width, v.height);

test('the pad, lander and projected stop stay clear of the instruments on descent', () => {
  for (const v of screens) for (const altitude of [46,12,1,0]) for (const dx of [-7,0,12]) {
    const f = { ...start, altitude, x: PROXIMA_PAD.x+dx };
    const { eye, tilt, yaw, focal, room, across } = camera(f,v);
    assert.equal(yaw,0);
    const check = (x,y,h) => {
      const z = (y-eye.y)*Math.cos(tilt) - (h-eye.altitude)*Math.sin(tilt);
      const up = (y-eye.y)*Math.sin(tilt) + (h-eye.altitude)*Math.cos(tilt);
      assert.ok(z>0);
      assert.ok(Math.abs(x-eye.x)*focal/z < across/2);
      assert.ok(Math.abs(up)*focal/z < room/2);
    };
    for (const side of [-1,1]) {
      check(PROXIMA_PAD.x + 7*side, PROXIMA_PAD.y + 7*side, 0);
      check(f.x + 5*side,f.y,altitude+4);
      check(f.x,f.y,altitude+8);
    }
    check(f.x,f.y,.1);
  }
});

test('the rover camera keeps north up and clears each work site, the aircraft follows the nose', () => {
  for (const view of screens) for (const heading of [0,90,180,270]) {
    for (const i of [0,1,2]) {
      const f = { ...start, ...PROXIMA_BUILD[i], altitude:0, heading, stage:'proximaRover', base:i };
      const { x,y } = outpostSite(i);
      const shot = camera(f,view);
      assert.equal(shot.yaw,0);
      assert.ok(!obscuresRover(f,shot,x,y,9));
      assert.ok(obscuresRover({ ...f, x,y },camera({ ...f,x,y },view),x,y,9));
    }
    const flight = { ...start, stage:'proximaFlight', heading, x:0, y:-1200, altitude:65, base:5 };
    const { eye, yaw, centerY, focal, across } = camera(flight,view);
    const d = Math.hypot(eye.x-flight.x,eye.y-flight.y);
    assert.ok(Math.abs(yaw-Math.PI*heading/180)<1e-8);
    assert.ok(eye.altitude>proximaHeight(eye.x,eye.y));
    assert.ok(centerY>view.centerY-view.up && centerY<view.centerY+view.down);
    assert.ok(focal*8.4/(d-6)<across/2);
  }
});

test('the rolling ground mesh samples the same transect on each visit', () => {
  const grids = titanTerrain(proximaHeight,6);
  assert.equal(grids.length,6);
  for (const y of [-120,-1200,-1191,1200,-120]) {
    let child;
    for (const grid of grids) {
      child = grid.update({ x:0,y },child);
      const { position } = grid;
      for (let i=0;i<position.length;i+=423) {
        assert.equal(position[i+1],Math.fround(proximaHeight(position[i],-position[i+2])));
      }
    }
  }
});

test('each overlay clears and redraws from its snapshot after replaying a protected flare', t => {
  const old = globalThis.devicePixelRatio;
  globalThis.devicePixelRatio = 1.5;
  t.after(() => {
    if (old===undefined) delete globalThis.devicePixelRatio;
    else globalThis.devicePixelRatio = old;
  });
  for (const view of screens) {
    const draw = stage => {
      const f = Object.freeze({ ...start, stage, base:5, flareTime:20, shutters:true });
      const commands = [];
      const ctx = new Proxy({}, { get: (_,name) => (...args) => {
        assert.ok(args.every(arg => typeof arg!=='number' || Number.isFinite(arg)));
        commands.push([name,...args]);
      } });
      const canvas = { clientWidth:view.width, clientHeight:view.height, getContext:() => ctx };
      proximaRadar(canvas,view,f,proximaSurfacePlan(f),camera(f,view),{ x:47,y:9 },{ x:0,y:0 });
      assert.equal(commands[1][0],'clearRect');
      assert.ok(commands.some(([name,s]) => name==='fillText' && s.includes('SHUTTERS')));
      return commands;
    };
    const first = PROXIMA_SURFACE_STAGES.map(draw);
    assert.deepEqual(PROXIMA_SURFACE_STAGES.slice().reverse().map(draw),first.reverse());
  }
});
