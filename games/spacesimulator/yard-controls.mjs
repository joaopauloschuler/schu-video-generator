import {
  flightKeys as k, flightCode, keyLabel, flightAxes, flightHold, cameraAxes, cameraArrow, steering, movement,
} from './flight-keys.mjs';
import { pilotInput } from './pilot-input.mjs';
import { isSailplane } from './yard-blueprint.mjs';
import { STEP } from './yard-flight.mjs';
import { canHoldVelocity, crossedStop } from './yard-velocity.mjs';
import { button, el, node } from './yard-ui.mjs';

export function canTestGravity({options,flight}) {
  // A transferred preset stays active even after reentry or staging away the device.
  const preset = !!flight.site && flight.gravity!==undefined;
  if (options.voyage) return preset;
  return options.trial && (flight.environment==='orbit' || preset) && flight.field!==undefined && !flight.ion;
}

function addPad(container, [code,label,translation]) {
  const key = keyLabel(code);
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
    pad.title = text+' ('+keyLabel(pad.dataset.hold)+')';
    pad.setAttribute('aria-label',pad.title);
  }
}

/** Sample key and pointer holds at the fixed simulation rate. A quick tap gets a short pulse. */
export function pilotControls(f, step, commands) {
  let remainder = 0, previous, velocityHold = null;
  const gliding = () => f.environment==='air' && isSailplane(f.blueprint);
  const stick = pilotInput(() => !f.eva && !f.ion?.coast && !gliding());
  const { active } = stick;
  const steers = code => steering.some(([key,,translation]) =>
    key===code && !(controls.translate && translation));
  function clear() {
    if (f.eva || f.result) velocityHold = null;
    stick.clear();
    previous = undefined;
    remainder = 0;
  }
  function shipInput(piloting) {
    if (velocityHold && (!piloting || !canHoldVelocity(f))) velocityHold = null;
    if (f.eva) {
      const {right,forward,up} = flightAxes(active,true);
      return {right,forward,up,reel:active('KeyT')};
    }
    const input = stick.sample(STEP,{air:f.environment==='air',piloting,translating:controls.translate});
    if (input.pitch || input.yaw || input.roll) velocityHold = null;
    if (velocityHold) input.velocityHold = velocityHold;
    return input;
  }
  function tick(piloting,read) {
    const input = read ? read(active) : shipInput(piloting);
    stick.elapse(STEP);
    const before = f.velocity;
    step(input);
    if (velocityHold && (!canHoldVelocity(f) || crossedStop(before,f.velocity))) velocityHold = null;
  }
  const controls = {
    clear, active,
    setThrottle(value) {
      controls.onManual?.();
      stick.setThrottle(value);
    },
    get assist() { return stick.assist; },
    set assist(value) {
      controls.onManual?.();
      stick.assist = value;
      if (!stick.assist) velocityHold = null;
    },
    get velocityHold() { return velocityHold; },
    toggleVelocityHold(mode) {
      if (commands || !stick.assist || !canHoldVelocity(f)) return;
      controls.onManual?.();
      if (velocityHold===mode) {
        velocityHold = null;
        return;
      }
      if (stick.centreIfReleased(steers)) velocityHold = mode;
    },
    get translate() { return stick.translate && !gliding(); },
    toggleTranslation() {
      if (commands || f.eva || f.ion || gliding()) return;
      controls.onManual?.();
      stick.toggleTranslation();
    },
    get throttle() { return stick.throttle; },
    cut() {
      controls.onManual?.();
      stick.cut();
    },
    press(source,code) {
      if (f.ion && (f.ion.auto || (code!==k.increase && code!==k.decrease))) return;
      if (commands) {
        if (!commands.enabled(code)) return;
        if (commands.tap(code)) {
          step({...commands.read(key => key===code),tap:true});
          return;
        }
      } else if (!flightHold(code) && !cameraArrow(code) && code!=='KeyT') return;
      controls.onManual?.();
      if (velocityHold && steers(code)) velocityHold = null;
      stick.press(source,code);
    },
    release:stick.release,
    advance(now,piloting=true,read=commands?.read) {
      remainder += Math.max(0, Math.min(.125, (now - (previous ?? now)) / 1000));
      previous = now;
      while (remainder >= STEP) {
        remainder -= STEP;
        tick(piloting,read);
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
    const {lookRight,lookUp} = cameraAxes(code => keys.has(code));
    if (lookRight) orbit.rotateLeft(-lookRight*angle);
    if (lookUp) orbit.rotateUp(lookUp*angle);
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

export function bindHold(pad,press,release) {
  const code = () => pad.dataset.hold ?? pad.dataset.command;
  pad.onpointerdown = e => {
    if (e.button !== 0) return;
    pad.setPointerCapture(e.pointerId);
    press(e.pointerId,code());
  };
  pad.onpointerup = pad.onpointercancel = pad.onlostpointercapture = e => release(e.pointerId);
  pad.oncontextmenu = e => e.preventDefault();
  pad.onclick = e => { if (!e.detail) press(null,code()); };
}

/** Bind the shared, persistent controls once. Each session supplies a new flight clock. */
export function bindPilotControls(canvas, current) {
  for (const entry of movement) addPad(el('flightMove'),entry);
  addSteering(el('flightTurn'));
  el('flightTranslate').onclick = () => current()?.controls.toggleTranslation();

  function press(source,code) {
    const s = current();
    // The guided Ion Swan has no RCS, and the tether is only for EVA.
    if (s?.trip?.active && [k.up,k.down,k.brake,'KeyT'].includes(code)) return;
    if (s && !s.paused && !s.locked) s.controls.press(source,code);
  }
  const release = source => current()?.controls.release(source);
  for (const pad of el('flightDeck').querySelectorAll('[data-hold],[data-command]')) {
    bindHold(pad,press,release);
  }
  document.addEventListener('keydown',e => {
    const s = current();
    const code = flightCode(e.code);
    const shortcut = (code==='KeyP' || code===k.cut) &&
      ((s?.flight.ion && (e.target===el('ionWarp') || e.target===el('flightThrottle'))) ||
        (s?.trip?.active && e.target.closest('select, input[type=range]')));
    if (!s || e.defaultPrevented || e.isComposing || e.altKey || e.ctrlKey || e.metaKey ||
        document.querySelector('dialog[open]') || (!shortcut && e.target.closest('textarea, [contenteditable], select, input'))) return;
    if (s.options.commands && code!=='KeyP') {
      if (s.options.commands.enabled(code) || code==='Space') {
        e.preventDefault();
        if (!e.repeat) press(e.code,code);
      }
      return;
    }
    if (cameraArrow(code) || ['KeyC','KeyV',k.home].includes(code)) {
      e.preventDefault();
      if (e.repeat) return;
      if (cameraArrow(code)) s.camera.press(code);
      else if (code===k.home) s.setView(s.view.view);
      else {
        const views = [...el('flightView').options].filter(option => !option.disabled);
        const index = views.findIndex(option => option.selected);
        s.setView(views[(index+1)%views.length].value);
      }
      return;
    }
    if (!el('fieldControl').hidden && !s.locked && !el('flightField').disabled) {
      const preset = code==='KeyG' ? 'flightHover' : !el('flightPresets').hidden &&
        { [k.up]:'flightRise', [k.cut]:'flightGlide' }[code];
      if (preset) {
        e.preventDefault();
        if (!e.repeat) el(preset).click();
        return;
      }
      if (code==='BracketLeft' || code==='BracketRight') {
        e.preventDefault();
        const field = el('flightField');
        if (code==='BracketRight') field.stepUp(5);
        else field.stepDown(5);
        field.dispatchEvent(new Event('input'));
        return;
      }
    }
    const action = { KeyP:'flightPause', [k.cut]:'flightCut', [k.translate]:'flightTranslate', KeyH:'flightSweep' }[code];
    if (action==='flightSweep' && el(action).hidden) return;
    if (!flightHold(code) && code!=='KeyT' && !action) return;
    e.preventDefault();
    if (e.repeat) return;
    if (action) el(action).click();
    else press(e.code,code);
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
