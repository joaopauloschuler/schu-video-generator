import test from 'node:test';
import assert from 'node:assert/strict';
import { flightAxes, flightCode, keyLabel } from './flight-keys.mjs';
import { pilotControls } from './yard-controls.mjs';
import { installPilot } from './universe-pilot.mjs';
import { cloudFlight, stepClouds } from './universe-cloud-flight.mjs';

test('steering and translation use the same physical keys with independent yaw and lift',()=>{
  const held=code=>['KeyW','KeyD','KeyQ','KeyR','KeyB','Minus'].includes(code);
  const axes=flightAxes(held);
  assert.deepEqual(axes,{pitch:-1,roll:1,yaw:-1,up:1,right:0,forward:0,brake:true,thrust:-1});
  assert.deepEqual(flightAxes(held,true),{...axes,pitch:0,roll:0,forward:1,right:1});
  assert.deepEqual(['NumpadAdd','NumpadSubtract','KeyW','Space'].map(flightCode).map(keyLabel),['+','−','W','Space']);
});

test('Universe orbit arrows move the camera even on autopilot and never steer the ship',t=>{
  const page=globalThis.document=new EventTarget(), fields=new Map();
  t.after(()=>{delete globalThis.document;});
  page.createElement=()=>({dataset:{},prepend() {},setAttribute() {},append() {},click() {this.onclick();}});
  page.querySelectorAll=()=>[];
  page.getElementById=id=>{
    if (!fields.has(id)) fields.set(id,page.createElement());
    return fields.get(id);
  };
  let look=0,input;
  const controls=pilotControls({environment:'orbit'},sample=>{input=sample;});
  const app={controls,mode:'flight',v:{player:{seated:true},autopilot:true},
    view:{orbit:{enabled:true,rotateLeft:n=>look+=n},setLens() {},home:()=>{look=0;}}};
  const pilot=installPilot(app);
  function key(code,type='keydown') {
    const event=new Event(type,{cancelable:true});
    Object.defineProperty(event,'target',{value:{closest:()=>false}});
    page.dispatchEvent(Object.assign(event,{code}));
    return event.defaultPrevented;
  }
  pilot.advance(0);
  assert.ok(key('ArrowLeft'));
  pilot.advance(100);
  assert.ok(look>.2);
  key('ArrowLeft','keyup');
  key('Home');
  app.v.autopilot=false;
  key('NumpadAdd');
  pilot.advance(200);
  assert.equal(look,0);
  assert.equal(input.yaw,0);
  assert.ok(input.throttle>0);
  key('NumpadAdd','keyup');
  const throttle=input.throttle;
  pilot.advance(300);
  assert.equal(input.throttle,throttle);

  controls.clear();
  app.mode='clouds';
  const s=app.clouds={state:cloudFlight()};
  pilot.advance(400);
  key('ArrowRight');
  pilot.advance(500);
  stepClouds(s.state,input,.1);
  assert.ok(s.state.orbit>0);
  assert.equal(s.state.yaw,0);
  key('KeyQ');
  key('KeyW');
  key('Equal');
  pilot.advance(600);
  stepClouds(s.state,input,.1);
  assert.ok(s.state.yaw<0 && s.state.vy<0 && s.state.throttle>0);
  key('KeyX');
  pilot.advance(700);
  assert.equal(input.thrust,0);
  assert.equal(s.state.throttle,0);
});
