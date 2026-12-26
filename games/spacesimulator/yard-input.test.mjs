import test from 'node:test';
import assert from 'node:assert/strict';
import { bindKeys, bindPointers } from './yard-input.mjs';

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
