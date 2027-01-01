import test from 'node:test';
import assert from 'node:assert/strict';
import {planetImports} from './planet-imports.mjs';

const hook=planetImports();
const {controls}=await import('../games/spacesimulator/mars-explorer-controls.mjs');
hook.deregister();

function mount(t) {
  const buttons=[], elements=new Map(), calls=[];
  const element=()=>Object.assign(new EventTarget(),{
    dataset:{},classList:{toggle() {}},append:b=>buttons.push(b),setAttribute() {},setPointerCapture() {},focus() {},
  });
  const page=globalThis.window=new EventTarget();
  globalThis.document={
    createElement:element,querySelector:()=>null,querySelectorAll:()=>buttons,
    getElementById(id) {
      if (!elements.has(id)) elements.set(id,element());
      return elements.get(id);
    },
  };
  t.after(()=>{delete globalThis.document; delete globalThis.window;});
  const flight={mode:'rover'};
  const input=controls(element(),{
    flight,zoom:()=>calls.push('zoom'),home:()=>calls.push('home'),rotate:()=>calls.push('camera'),
    action:()=>{input.release(); calls.push('stop');},boardShip:()=>calls.push('board'),
    roverKey:code=>calls.push(code),roadKey:code=>{calls.push(code);return false;},
  });
  function key(code,type='keydown',repeat=false,id) {
    const e=new Event(type,{cancelable:true});
    Object.defineProperty(e,'target',{value:{id,matches:()=>!!id}});
    page.dispatchEvent(Object.assign(e,{code,key:code==='Equal'?'+':code,repeat}));
    return e.defaultPrevented;
  }
  return {key,flight,buttons,calls,releasePedals:input.releasePedals,stick:()=>input.stick(.1)};
}

test('driving recovers steering from the multiplier or clock, leaving forms and flight alone',t=>{
  const {flight,key,stick,calls,releasePedals}=mount(t);
  flight.mode='journey';
  assert.ok(!key('KeyA','keydown',false,'world-to'));
  assert.ok(key('KeyA','keydown',false,'world-speed'));
  assert.equal(stick().right,-1);
  key('KeyD');
  assert.equal(stick().right,0);
  assert.deepEqual(calls,['KeyA']);
  key('KeyA','keyup');
  assert.equal(stick().right,1);
  window.dispatchEvent(new Event('blur'));
  key('KeyD','keydown',true);
  assert.equal(stick().right,0);
  for (const mode of ['racer','rover']) for (const id of ['hour','cycle']) {
    flight.mode=mode;
    assert.ok(!key('ArrowDown','keydown',false,id));
    assert.ok(key('KeyD','keydown',false,id));
    key('KeyW');
    releasePedals();
    assert.equal(stick().forward,0);
    assert.equal(stick().right,1);
    key('KeyD','keyup');
  }
  flight.mode='plane';
  assert.ok(!key('KeyD','keydown',false,'hour'));
  assert.ok(!key('KeyD','keydown',false,'cycle'));
});

test('plane controls separate thrust, pitch, yaw, bank, camera and landing shortcuts',t=>{
  const {flight,key,stick,calls,buttons}=mount(t);
  flight.mode='plane';
  flight.plane={dock:'spaceport'};
  key('KeyB');
  flight.plane.dock=null;
  for (const code of ['KeyW','KeyD','KeyQ','Equal','ArrowRight']) assert.ok(key(code));
  assert.deepEqual(stick(),{forward:1,right:1,yaw:-1,sink:1});
  assert.ok(buttons.some(b=>b.dataset.key==='KeyW' && b.title==='Nose ↓ (W)'));
  key('KeyX');
  key('Equal','keydown',true);
  assert.equal(stick().forward,0);
  for (const code of ['KeyB','KeyL','KeyO','Home']) key(code);
  assert.deepEqual(calls,['board','camera','stop','stop','KeyL','KeyO','home']);
  key('KeyR');
  assert.equal(stick().sink,-1);
  key('KeyR','keyup');
  key('KeyF');
  assert.equal(stick().sink,1);
});

test('glide accepts simultaneous pointer and keyboard holds and clears them on mode changes',t=>{
  const {flight,key,buttons,stick,calls}=mount(t);
  flight.mode='glide';
  const pad=buttons.find(b=>b.dataset.key==='Equal');
  pad.onpointerdown({button:0,pointerId:4,preventDefault() {}});
  key('NumpadAdd');
  key('KeyE');
  key('KeyS');
  assert.deepEqual(stick(),{forward:1,right:0,yaw:1,sink:-1});
  pad.onpointercancel({pointerId:4});
  assert.equal(stick().forward,1);
  key('NumpadAdd','keyup');
  assert.equal(stick().forward,0);
  key('KeyB');
  assert.equal(stick().forward,-1);
  flight.mode='dive';
  assert.deepEqual(stick(),{forward:0,right:0,sink:0});
  for (const code of ['KeyW','KeyE','KeyR','KeyF']) key(code);
  assert.deepEqual(stick(),{forward:1,right:0,sink:1});
  flight.mode='rover';
  for (const code of ['KeyW','KeyD','Equal','KeyB']) key(code);
  assert.deepEqual(stick(),{forward:1,right:1,sink:0});
  assert.deepEqual(calls,['KeyR','KeyF','KeyD','Equal','zoom','board']);
});
