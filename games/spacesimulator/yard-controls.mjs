import { isSailplane } from './yard-blueprint.mjs';
import { STEP } from './yard-flight.mjs';
import { canHoldVelocity, crossedStop } from './yard-velocity.mjs';
import { button, el, node } from './yard-ui.mjs';

const movement = [
  ['KeyA','Left'], ['KeyW','Fwd'], ['KeyR','Up'],
  ['KeyD','Right'], ['KeyS','Back'], ['KeyF','Down'],
];
const steering = [
  ['KeyQ','Yaw L'], ['KeyW','Nose ↓','Fwd'], ['KeyE','Yaw R'],
  ['KeyA','Bank L','Left'], ['KeyS','Nose ↑','Back'], ['KeyD','Bank R','Right'],
];
const arrows = new Set(['ArrowUp','ArrowDown','ArrowLeft','ArrowRight']);
const codes = new Set([...movement,...steering].map(([code]) => code).concat(
  'KeyB','KeyT','Equal','Minus'));

export function canTestGravity({options,flight}) {
  // A transferred preset stays active even after reentry or staging away the device.
  const preset = !!flight.site && flight.gravity!==undefined;
  if (options.voyage) return preset;
  return options.trial && (flight.environment==='orbit' || preset) && flight.field!==undefined && !flight.ion;
}

function addPad(container, [code,label,translation]) {
  const key = code.at(-1);
  const pad = button(label,null,null,label+' ('+key+')');
  pad.dataset.hold = code;
  if (translation) {
    pad.dataset.steer = label;
    pad.dataset.translate = translation;
  }
  pad.prepend(node('kbd',key));
  container.append(pad);
}

/** Both cockpits use the same six flight keys. Universe puts R/F on the same pad. */
export function addSteering(container, vertical=false) {
  steering.forEach((entry,index) => {
    addPad(container,entry);
    if (vertical && index%3===2) addPad(container,movement[index]);
  });
}

export function showTranslation(toggle,container,translate) {
  if (toggle.getAttribute('aria-pressed')===String(translate)) return;
  toggle.setAttribute('aria-pressed',translate);
  for (const pad of container.querySelectorAll('[data-steer]')) {
    const text = translate ? pad.dataset.translate : pad.dataset.steer;
    pad.lastChild.textContent = text;
    pad.title = text+' ('+pad.dataset.hold.at(-1)+')';
    pad.setAttribute('aria-label',pad.title);
  }
}

// A short tap moves a fraction of the stick. Centre faster than full travel.
function deflect(value,target) {
  const delta = STEP / (value*target>0 || !value ? .28 : .09);
  return value + Math.max(-delta,Math.min(delta,target-value));
}

/** Sample key and pointer holds at the fixed simulation rate. A quick tap gets a short pulse. */
export function pilotControls(f, step, commands) {
  const held = new Map(), pulses = new Map();
  let remainder = 0, previous, throttle = 0, translate = false;
  let assist = true, velocityHold = null;
  let pitch = 0, roll = 0, yaw = 0;
  const active = code => pulses.has(code) || [...held.values()].includes(code);
  const axis = (plus,minus) => active(plus) - active(minus);
  const gliding = () => f.environment==='air' && isSailplane(f.blueprint);
  const steers = code => arrows.has(code) || steering.some(([key,,translation]) =>
    key===code && !(controls.translate && translation));
  function setThrottle(value) {
    throttle = f.eva || f.ion?.coast || gliding() ? 0 : Math.max(0, Math.min(1, value));
  }
  function forget(code) {
    pulses.delete(code);
    for (const [source,key] of held) if (key===code) held.delete(source);
  }
  function clear() {
    if (f.eva || f.result) velocityHold = null;
    pitch = roll = yaw = 0;
    held.clear();
    pulses.clear();
    previous = undefined;
    remainder = 0;
  }
  function shipInput(piloting) {
    if (velocityHold && (!piloting || !canHoldVelocity(f))) velocityHold = null;
    const move = !piloting || f.eva || controls.translate;
    const input = {
      right:move ? axis('KeyD','KeyA') : 0,
      forward:move ? axis('KeyW','KeyS') : 0,
      up:axis('KeyR','KeyF'),
    };
    if (f.eva) return { ...input, reel:active('KeyT') };
    const rate = f.environment==='air' ? .3 : .75;
    input.brake = active('KeyB');
    setThrottle(input.brake ? 0 : throttle + axis('Equal','Minus') * STEP * .25);
    if (piloting) {
      pitch = deflect(pitch, (active('ArrowUp') || (!move && active('KeyS'))) -
        (active('ArrowDown') || (!move && active('KeyW'))));
      yaw = deflect(yaw, (active('ArrowRight') || active('KeyE')) - (active('ArrowLeft') || active('KeyQ')));
      roll = deflect(roll, move ? 0 : axis('KeyD','KeyA'));
    } else {
      // Universe walk, survey and vehicle modes consume immediate direction inputs.
      pitch = axis('ArrowUp','ArrowDown');
      yaw = axis('ArrowRight','ArrowLeft');
      roll = axis('KeyE','KeyQ');
    }
    if (pitch || yaw || roll) velocityHold = null;
    if (velocityHold) input.velocityHold = velocityHold;
    return { ...input, pitch:rate*pitch, yaw:rate*yaw, roll:rate*roll, throttle, assist };
  }
  function tick(piloting) {
    const input = commands ? commands.read(active) : shipInput(piloting);
    for (const [code,seconds] of pulses) {
      if (seconds <= STEP) pulses.delete(code);
      else pulses.set(code, seconds - STEP);
    }
    const before = f.velocity;
    step(input);
    if (velocityHold && (!canHoldVelocity(f) || crossedStop(before,f.velocity))) velocityHold = null;
  }
  const controls = {
    clear, active,
    setThrottle(value) {
      controls.onManual?.();
      setThrottle(value);
    },
    get assist() { return assist; },
    set assist(value) {
      controls.onManual?.();
      assist = value;
      if (!assist) velocityHold = null;
    },
    get velocityHold() { return velocityHold; },
    toggleVelocityHold(mode) {
      if (commands || !assist || !canHoldVelocity(f)) return;
      controls.onManual?.();
      if (velocityHold===mode) {
        velocityHold = null;
        return;
      }
      if ([...held.values()].some(steers)) return;
      // A released stick may still be centring or finishing a tap.
      pitch = roll = yaw = 0;
      for (const code of pulses.keys()) if (steers(code)) pulses.delete(code);
      velocityHold = mode;
    },
    get translate() { return translate && !gliding(); },
    toggleTranslation() {
      if (commands || f.eva || f.ion || gliding()) return;
      controls.onManual?.();
      translate = !translate;
      // A held key or queued tap must never fire a thruster on switching modes.
      for (const code of ['KeyW','KeyA','KeyS','KeyD']) forget(code);
      pitch = roll = 0;
    },
    get throttle() { return throttle; },
    cut() {
      controls.onManual?.();
      throttle = 0;
      // Require a fresh throttle command after cutoff, even between ticks.
      forget('Equal');
    },
    press(source,code) {
      if (f.ion && (f.ion.auto || (code!=='Equal' && code!=='Minus'))) return;
      if (commands) {
        if (!commands.enabled(code)) return;
        if (commands.tap(code)) {
          step({...commands.read(key => key===code),tap:true});
          return;
        }
      } else if (!codes.has(code) && !arrows.has(code)) return; // Universe also steers with arrows.
      controls.onManual?.();
      if (velocityHold && steers(code)) velocityHold = null;
      if (source !== null) held.set(source, code);
      pulses.set(code, source === null ? .12 : .05);
    },
    release(source) { held.delete(source); },
    advance(now,piloting=true) {
      remainder += Math.max(0, Math.min(.125, (now - (previous ?? now)) / 1000));
      previous = now;
      while (remainder >= STEP) {
        remainder -= STEP;
        tick(piloting);
        // A callback may clear the clock on docking, pause or boarding.
        if (f.result) clear();
      }
    },
  };
  return controls;
}

/** Give taps a visible step and holds a real-time rate, even with the simulation paused. */
export function cameraKeys(orbit) {
  const held = new Set();
  let previous;
  function turn(keys,angle) {
    const yaw = keys.has('ArrowLeft')-keys.has('ArrowRight');
    const pitch = keys.has('ArrowUp')-keys.has('ArrowDown');
    if (yaw) orbit.rotateLeft(yaw*angle);
    if (pitch) orbit.rotateUp(pitch*angle);
  }
  return {
    press(code) {
      if (!orbit.enabled) return;
      turn(new Set([code]),.07);
      held.add(code);
    },
    release(code) { held.delete(code); },
    clear() { held.clear(); previous=undefined; },
    advance(now) {
      if (held.size) turn(held,Math.min(.1,(now-(previous ?? now))/1000)*1.7);
      previous=now;
    },
  };
}

/** Bind the shared, persistent controls once. Each session supplies a new flight clock. */
export function bindPilotControls(canvas, current) {
  for (const entry of movement) addPad(el('flightMove'),entry);
  addSteering(el('flightTurn'));
  el('flightTranslate').onclick = () => current()?.controls.toggleTranslation();

  function press(source,code) {
    const s = current();
    // The guided Ion Swan has no RCS, and the tether is only for EVA.
    if (s?.trip?.active && ['KeyR','KeyF','KeyB','KeyT'].includes(code)) return;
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
    const shortcut = (e.code==='KeyP' || e.code==='KeyX') &&
      ((s?.flight.ion && (e.target===el('ionWarp') || e.target===el('flightThrottle'))) ||
        (s?.trip?.active && e.target.closest('select, input[type=range]')));
    if (!s || e.defaultPrevented || e.isComposing || e.altKey || e.ctrlKey || e.metaKey ||
        document.querySelector('dialog[open]') || (!shortcut && e.target.closest('textarea, [contenteditable], select, input'))) return;
    if (s.options.commands && e.code!=='KeyP') {
      if (s.options.commands.enabled(e.code) || e.code==='Space') {
        e.preventDefault();
        if (!e.repeat) press(e.code,e.code);
      }
      return;
    }
    if (arrows.has(e.code) || ['KeyC','KeyV','Home'].includes(e.code)) {
      e.preventDefault();
      if (e.repeat) return;
      if (arrows.has(e.code)) s.camera.press(e.code);
      else if (e.code==='Home') s.setView(s.view.view);
      else {
        const views = [...el('flightView').options].filter(option => !option.disabled);
        const index = views.findIndex(option => option.selected);
        s.setView(views[(index+1)%views.length].value);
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
    const action = { KeyP:'flightPause', KeyX:'flightCut', KeyZ:'flightTranslate', KeyH:'flightSweep' }[e.code];
    if (action==='flightSweep' && el(action).hidden) return;
    if (!codes.has(e.code) && !action) return;
    e.preventDefault();
    if (e.repeat) return;
    if (action) el(action).click();
    else press(e.code,e.code);
  });
  document.addEventListener('keyup',e => {
    current()?.camera?.release(e.code);
    release(e.code);
  });
  window.addEventListener('blur',() => {
    current()?.camera?.clear();
    current()?.controls.clear();
  });
  document.addEventListener('visibilitychange',() => { if (document.hidden) current()?.pause(); });

  let tap;
  const moved = e => Math.hypot(e.clientX-tap.clientX,e.clientY-tap.clientY)>6;
  canvas.addEventListener('pointerdown',e => { tap = current() && e.isPrimary && !e.button ? e : null; });
  canvas.addEventListener('pointermove',e => { if (tap?.pointerId===e.pointerId && moved(e)) tap=null; });
  canvas.addEventListener('pointercancel',() => { tap=null; });
  canvas.addEventListener('pointerup',e => {
    const s = current();
    if (!s || tap?.pointerId!==e.pointerId || moved(e)) return;
    const hit = s.view.pick(e.clientX,e.clientY);
    if (hit) s.select(hit.id);
    tap = null;
  });
}
