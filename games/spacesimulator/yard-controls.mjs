import { isSailplane } from './yard-blueprint.mjs';
import { STEP } from './yard-flight.mjs';
import { button, el, node } from './yard-ui.mjs';

const move = [
  ['KeyA','Left'], ['KeyW','Fwd','Forward'], ['KeyR','Up'],
  ['KeyD','Right'], ['KeyS','Back'], ['KeyF','Down'],
];
const turn = [
  ['KeyQ','Bank L','Bank left'], ['ArrowUp','Pitch +','Pitch up','↑'], ['KeyE','Bank R','Bank right'],
  ['ArrowLeft','Yaw L','Yaw left','←'], ['ArrowDown','Pitch −','Pitch down','↓'], ['ArrowRight','Yaw R','Yaw right','→'],
];
const codes = new Set([...move,...turn].map(([code]) => code).concat('KeyB','KeyT','Equal','Minus'));

/** Sample key and pointer holds at the fixed simulation rate. A quick tap gets a short pulse. */
export function pilotControls(f, step, commands) {
  const held = new Map(), pulses = new Map();
  let remainder = 0, previous, throttle = 0;
  const active = code => pulses.has(code) || [...held.values()].includes(code);
  const axis = (plus,minus) => active(plus) - active(minus);
  function setThrottle(value) {
    throttle = f.eva || f.ion?.coast || (f.environment==='air' && isSailplane(f.blueprint)) ? 0 : Math.max(0, Math.min(1, value));
  }
  function clear() {
    held.clear();
    pulses.clear();
    previous = undefined;
    remainder = 0;
  }
  function shipInput() {
    const rate = f.environment==='air' ? .3 : .75;
    const input = {
      right:axis('KeyD','KeyA'), forward:axis('KeyW','KeyS'), up:axis('KeyR','KeyF'),
    };
    if (f.eva) input.reel = active('KeyT');
    else {
      input.brake = active('KeyB');
      setThrottle(input.brake ? 0 : throttle + axis('Equal','Minus') * STEP * .25);
      Object.assign(input,{
        pitch:rate * axis('ArrowUp','ArrowDown'), yaw:rate * axis('ArrowRight','ArrowLeft'),
        roll:rate * axis('KeyE','KeyQ'), throttle, assist:controls.assist,
      });
    }
    return input;
  }
  function tick() {
    const input = commands ? commands.read(active) : shipInput();
    for (const [code,seconds] of pulses) {
      if (seconds <= STEP) pulses.delete(code);
      else pulses.set(code, seconds - STEP);
    }
    step(input);
  }
  const controls = {
    clear, active, setThrottle, assist:true,
    get throttle() { return throttle; },
    cut() {
      throttle = 0;
      // Require a fresh throttle command after cutoff, even between ticks.
      pulses.delete('Equal');
      for (const [source,code] of held) if (code==='Equal') held.delete(source);
    },
    press(source,code) {
      if (f.ion && (f.ion.auto || (code!=='Equal' && code!=='Minus'))) return;
      if (commands) {
        if (!commands.enabled(code)) return;
        if (commands.tap(code)) {
          step({...commands.read(key => key===code),tap:true});
          return;
        }
      } else if (!codes.has(code)) return;
      if (source !== null) held.set(source, code);
      pulses.set(code, source === null ? .12 : .05);
    },
    release(source) { held.delete(source); },
    advance(now) {
      remainder += Math.max(0, Math.min(.125, (now - (previous ?? now)) / 1000));
      previous = now;
      while (remainder >= STEP) {
        remainder -= STEP;
        tick();
        // A callback may clear the clock on docking, pause or boarding.
        if (f.result) clear();
      }
    },
  };
  return controls;
}

/** Bind the shared, persistent controls once. Each session supplies a new flight clock. */
export function bindPilotControls(canvas, current) {
  for (const [id,layout] of [['flightMove',move],['flightTurn',turn]]) {
    for (const [code,label,description=label,key=code.at(-1)] of layout) {
      const pad = button(label,null,null,description+' ('+key+')');
      pad.dataset.hold = code;
      pad.prepend(node('kbd',key));
      el(id).append(pad);
    }
  }

  function press(source,code) {
    const s = current();
    if (s && !s.paused && !s.locked) s.controls.press(source,code);
  }
  const release = source => current()?.controls.release(source);
  for (const pad of el('flightDeck').querySelectorAll('[data-hold],[data-command]')) {
    const code = pad.dataset.hold ?? pad.dataset.command;
    pad.onpointerdown = e => {
      if (e.button !== 0) return;
      pad.setPointerCapture(e.pointerId);
      press(e.pointerId,code);
    };
    pad.onpointerup = pad.onpointercancel = pad.onlostpointercapture = e => release(e.pointerId);
    pad.oncontextmenu = e => e.preventDefault();
    pad.onclick = e => { if (!e.detail) press(null,code); };
  }
  document.addEventListener('keydown',e => {
    const s = current();
    const ionShortcut = s?.flight.ion && (e.code==='KeyP' || e.code==='KeyX') &&
      (e.target===el('ionWarp') || e.target===el('flightThrottle'));
    if (!s || e.defaultPrevented || e.isComposing || e.altKey || e.ctrlKey || e.metaKey ||
        document.querySelector('dialog[open]') || (!ionShortcut && e.target.closest('textarea, [contenteditable], select, input'))) return;
    if (s.options.commands && e.code!=='KeyP') {
      if (s.options.commands.enabled(e.code) || e.code==='Space') {
        e.preventDefault();
        if (!e.repeat) press(e.code,e.code);
      }
      return;
    }
    if (!el('fieldControl').hidden && !s.locked && !el('flightField').disabled) {
      const preset = e.code==='KeyG' ? 'flightHover' : !el('flightPresets').hidden &&
        { KeyR:'flightRise', KeyX:'flightGlide' }[e.code];
      if (preset) {
        e.preventDefault();
        if (!e.repeat) el(preset).click();
        return;
      }
      if (e.code==='BracketLeft' || e.code==='BracketRight') {
        e.preventDefault();
        const field = el('flightField');
        if (e.code==='BracketRight') field.stepUp(5);
        else field.stepDown(5);
        field.dispatchEvent(new Event('input'));
        return;
      }
    }
    const action = { KeyP:'flightPause', KeyX:'flightCut' }[e.code];
    if (!codes.has(e.code) && !action && e.code!=='KeyV') return;
    e.preventDefault();
    if (e.repeat) return;
    if (action) el(action).click();
    else if (e.code==='KeyV') {
      const camera = el('flightView');
      s.setView(camera.options[(camera.selectedIndex+1)%camera.length].value);
    } else press(e.code,e.code);
  });
  document.addEventListener('keyup',e => release(e.code));
  window.addEventListener('blur',() => current()?.controls.clear());
  document.addEventListener('visibilitychange',() => { if (document.hidden) current()?.pause(); });

  let tap;
  canvas.addEventListener('pointerdown',e => { tap = current() && e.isPrimary && !e.button ? e : null; });
  canvas.addEventListener('pointerup',e => {
    const s = current();
    if (!s || tap?.pointerId!==e.pointerId || Math.hypot(e.clientX-tap.clientX,e.clientY-tap.clientY)>6) return;
    const hit = s.view.pick(e.clientX,e.clientY);
    if (hit) s.select(hit.id);
    tap = null;
  });
}
