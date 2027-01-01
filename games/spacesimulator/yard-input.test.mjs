import test from 'node:test';
import assert from 'node:assert/strict';
import { bindKeys, bindPointers } from './yard-input.mjs';
import { bindPilotControls, cameraKeys, pilotControls } from './yard-controls.mjs';

function mount(t, elements) {
  const page = new EventTarget();
  page.getElementById = id => elements[id];
  page.querySelector = () => null;
  globalThis.document = page;
  t.after(() => { delete globalThis.document; });
  return page;
}

test('releasing a dragged tile after Escape leaves the tool closed', t => {
  const catalog = new EventTarget(), draft = {};
  mount(t,{ catalog, hangar:{} });
  const tile = { dataset:{type:'truss'}, setPointerCapture() {}, classList:{ add() {}, remove() {} } };
  const start = { button:0, isPrimary:true, pointerId:1, target:{closest:() => tile}, clientX:0, clientY:0 };
  const move = { ...start, clientX:20 };
  let previews = 0;
  bindPointers({
    draft, active:() => true, h:{ controls:new EventTarget(), pick:() => null },
    begin:() => { draft.placing = 'add'; }, preview:() => previews++,
    showTool:() => assert.fail('Placement reopened'),
  });
  catalog.onpointerdown(start);
  catalog.onpointermove(move);
  assert.equal(draft.placing,'add');
  draft.placing = undefined;
  catalog.onpointermove(move);
  catalog.onpointerup({ ...move, type:'pointerup' });
  assert.equal(previews,1);
});

test('Save commits the typed name first and Undo respects text editing', t => {
  const calls = [];
  const name = { closest:q => q.includes('input'), blur:() => calls.push('rename') };
  const scale = { closest:q => q.includes('select') };
  const page = mount(t,{ name, save:{click:() => calls.push('save')}, undo:{click:() => calls.push('undo')} });
  bindKeys({ active:() => true });
  function shortcut(target,key) {
    const event = new Event('keydown',{cancelable:true});
    Object.defineProperty(event,'target',{value:target});
    page.dispatchEvent(Object.assign(event,{key,ctrlKey:true}));
    return event.defaultPrevented;
  }
  assert.equal(shortcut(name,'z'),false);
  assert.equal(shortcut(name,'s'),true);
  assert.equal(shortcut(scale,'z'),true);
  assert.deepEqual(calls,['rename','save','undo']);
});

test('section taps adjust the group before lift and keyboard controls work in the socket list', t => {
  const catalog = new EventTarget(), hangar = {}, calls = [];
  const page = mount(t,{ catalog, hangar });
  const draft = { section:{ lifted:false }, placing:'section', part:{} };
  const h = { controls:new EventTarget(), pick:() => ({id:'p5'}) };
  bindPointers({ h, active:() => true, draft, select:id => calls.push(id) });
  const tap = { pointerId:1, isPrimary:true, button:0, clientX:2, clientY:4 };
  hangar.onpointerdown(tap);
  hangar.onpointerup(tap);
  draft.section.lifted = true;
  bindKeys({ active:() => true, draft, target:() => [0,1,1],
    rotate:(axis,n) => calls.push([axis,n]), commit:at => calls.push(at), cancel:() => calls.push('cancel') });
  for (const key of ['X','Enter','Escape']) {
    const event = new Event('keydown',{ cancelable:true });
    Object.defineProperty(event,'target',{value:{closest:query => query === 'select'}});
    page.dispatchEvent(Object.assign(event,{ key, shiftKey:key === 'X' }));
  }
  assert.deepEqual(calls,['p5',['x',-1],[0,1,1],'cancel']);
});

test('flight arrows look while flying or paused, leaving widgets, mission commands and taps intact', t => {
  const canvas = new EventTarget(), pad = {append() {}}, picked = [], views = [];
  const flightDeck = Object.assign(new EventTarget(), {querySelectorAll:() => []});
  let cuts = 0;
  const page = mount(t,{
    flightMove:pad,flightTurn:pad,flightTranslate:{},flightDeck,
    fieldControl:{hidden:true},flightCut:{click:() => cuts++},
    flightView:{options:[{value:'chase',selected:true},{value:'ground',disabled:true},{value:'map'}]},
  });
  page.createElement = () => ({dataset:{},prepend(){},setAttribute(){}});
  globalThis.window = new EventTarget();
  t.after(() => { delete globalThis.window; });
  let yaw = 0, pitch = 0, input;
  const camera = cameraKeys({enabled:true,rotateLeft:n => yaw+=n,rotateUp:n => pitch+=n});
  const flight = {environment:'orbit'};
  const controls = pilotControls(flight,sample => { input=sample; });
  const session = {camera,controls,flight,options:{},view:{view:'chase',pick:() => ({id:'panel'})},
    setView:name => views.push(name), select:id => picked.push(id)};
  bindPilotControls(canvas,() => session);
  // A second finger on a pad must not move or release an ongoing camera drag.
  for (const type of ['pointermove','pointerup']) {
    for (const target of [flightDeck,canvas]) {
      const touch = Object.assign(new Event(type,{bubbles:true}),{pointerType:'touch',pointerId:2});
      target.dispatchEvent(touch);
      assert.equal(touch.cancelBubble,target===flightDeck);
    }
  }
  function key(code,editable=false) {
    const e = new Event('keydown',{cancelable:true});
    Object.defineProperty(e,'target',{value:{closest:q => editable && q.includes('input')}});
    page.dispatchEvent(Object.assign(e,{code}));
    return e.defaultPrevented;
  }
  camera.advance(0);
  controls.advance(0);
  assert.ok(key('ArrowUp') && key('ArrowRight'));
  controls.advance(100);
  assert.deepEqual([input.yaw,input.pitch,input.roll],[0,0,0]);
  assert.ok(!controls.active('ArrowRight'));
  session.paused = true;
  camera.advance(100);
  assert.ok(pitch>.2 && yaw<-.2);
  window.dispatchEvent(new Event('blur'));
  const held = pitch;
  assert.ok(!key('ArrowUp',true) && !key('Home',true));
  camera.advance(200);
  assert.equal(pitch,held);
  assert.ok(key('ArrowDown') && pitch<held);
  assert.ok(key('Home') && key('KeyC'));
  assert.deepEqual(views,['chase','map']);
  session.trip = {active:true};
  assert.ok(key('KeyX',true));
  assert.equal(cuts,1);
  session.paused = false;
  let takeovers = 0;
  controls.onManual = () => takeovers++;
  for (const code of ['KeyR','KeyF','KeyB','KeyT']) key(code);
  assert.equal(takeovers,0);
  for (const code of ['KeyW','Equal','Minus']) key(code);
  assert.equal(takeovers,3);
  session.trip = null;
  session.options.commands = {enabled:() => false};
  assert.ok(!key('ArrowLeft') && !key('KeyC'));

  const point = (type,x=0,id=1) => canvas.dispatchEvent(Object.assign(new Event(type),
    {pointerId:id,isPrimary:id===1,clientX:x,clientY:10}));
  point('pointerdown'); point('pointermove',15); point('pointerup');
  point('pointerdown'); point('pointerdown',5,2); point('pointerup',5,2); point('pointerup');
  point('pointerdown'); point('pointerup');
  assert.deepEqual(picked,['panel']);
});
