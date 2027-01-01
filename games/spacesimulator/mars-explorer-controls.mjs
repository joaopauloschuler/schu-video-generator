import { clamp } from 'vidgen/music-time';
import { flightKeys as k, flightAxes, flightCode, flightHold, cameraAxes, cameraArrow, keyLabel, steering } from './flight-keys.mjs';

const byId = id => document.getElementById(id);

/** Canvas gestures, keyboard and independent steer buttons. Distances are screen pixels. */
export function controls(canvas, {flight, rotate, zoom, home, pin, action, pause, roverKey, boardShip, roadKey}) {
  const pointers = new Map(), holds = new Map();
  const pad = byId('steer');
  for (const [code,label] of [...steering.slice(0,3),[k.increase,'+'],...steering.slice(3),[k.decrease,'−']]) {
    const button = document.createElement('button');
    button.textContent = label;
    button.dataset.key = code;
    button.className = 'air-key';
    const name = code===k.increase ? 'Speed up' : code===k.decrease ? 'Slow down' : label;
    button.title = name+' ('+keyLabel(code)+')';
    button.setAttribute('aria-label',button.title);
    pad.append(button);
  }
  const buttons = Array.from(document.querySelectorAll('[data-key]'));
  const held = key => [...holds.values()].includes(key);
  let lastMode;
  function aircraft() {
    const mode = flight.mode;
    const flying = mode==='plane' || mode==='glide';
    if (lastMode!==mode) {
      release();
      lastMode = mode;
      pad.classList.toggle('flying',flying);
      byId('plus').title = flying ? 'Zoom in' : 'Zoom in (+)';
      byId('minus').title = flying ? 'Zoom out' : 'Zoom out (−)';
    }
    return flying;
  }
  function release() {
    pointers.clear();
    holds.clear();
  }
  function releasePedals() {
    for (const [source,code] of holds) if (code==='KeyW' || code==='KeyS') holds.delete(source);
  }
  function hold(source,code) {
    holds.set(source,code);
    if ((code==='KeyA' || code==='KeyD') && held('KeyA')!==held('KeyD')) roadKey?.(code);
  }
  function stick(dt) {
    const flying = aircraft();
    const {lookRight,lookUp} = cameraAxes(held);
    if (lookRight || lookUp) rotate(-lookRight*260*dt, lookUp*260*dt);
    for (const button of buttons) button.classList.toggle('active', held(button.dataset.key));
    if (flying) {
      const {pitch,roll,yaw,up,thrust,brake} = flightAxes(held);
      return {right:roll,forward:brake ? -1 : thrust,sink:0-clamp(pitch+up,-1,1),yaw};
    }
    if (flight.mode==='descent') {
      const {pitch,roll} = flightAxes(held);
      return {right:roll,forward:-pitch};
    }
    return {right:held('KeyD')-held('KeyA'), forward:held('KeyW')-held('KeyS'), sink:held('KeyE')-held('KeyQ')};
  }
  function spread() {
    const [a,b] = pointers.values();
    return Math.hypot(a.x-b.x, a.y-b.y);
  }
  canvas.onpointerdown = e => {
    if (e.button !== 0) return;
    canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, {x: e.clientX, y: e.clientY, travel: 0});
    if (pointers.size > 1) for (const p of pointers.values()) p.travel = Infinity;
  };
  canvas.onpointermove = e => {
    const p = pointers.get(e.pointerId);
    if (!p) return;
    const before = pointers.size === 2 ? spread() : 0;
    const dx = e.clientX-p.x, dy = e.clientY-p.y;
    p.x = e.clientX;
    p.y = e.clientY;
    p.travel += Math.hypot(dx,dy);
    if (before > 1) zoom(spread()/before);
    else if (pointers.size === 1 && p.travel > 5) rotate(dx,dy);
  };
  canvas.onpointerup = e => {
    if (pointers.get(e.pointerId)?.travel <= 5) pin(e.clientX,e.clientY);
    pointers.delete(e.pointerId);
  };
  canvas.onlostpointercapture = e => pointers.delete(e.pointerId);
  canvas.onwheel = e => {
    e.preventDefault();
    zoom(Math.exp(clamp(-.0015*e.deltaY,-.4,.4)));
  };
  for (const button of buttons) {
    button.onpointerdown = e => {
      if (e.button !== 0) return;
      e.preventDefault();
      button.setPointerCapture(e.pointerId);
      if (aircraft()) holds.set(e.pointerId,button.dataset.key);
      else hold(e.pointerId,button.dataset.key);
    };
    button.onpointerup = button.onpointercancel = button.onlostpointercapture = e => holds.delete(e.pointerId);
  }
  window.addEventListener('keydown', e => {
    if (e.defaultPrevented || e.isComposing || e.ctrlKey || e.metaKey || e.altKey || document.querySelector('dialog[open]:not(#paused)')) return;
    if (e.code === 'KeyP' || e.key === '?' || e.key === 'Escape') {
      e.preventDefault();
      if (!e.repeat) pause();
      return;
    }
    if (byId('paused').open) return;
    if (e.target.matches('select, input, textarea, [contenteditable]')) {
      // Confirming the current time setting leaves focus on the select without a change event.
      const driving = flight.mode==='journey' && e.target.id==='world-speed' ||
        ['racer','rover'].includes(flight.mode) && ['hour','cycle'].includes(e.target.id);
      if (!driving || !/^Key[WASD]$/.test(e.code)) return;
      canvas.focus();
    }
    if (e.code === 'Space' && e.target.tagName === 'BUTTON' && e.target.matches(':focus-visible')) return;
    const flying = aircraft(), code = flightCode(e.code);
    if (flying && flight.mode==='plane' && (code===k.cut || code===k.brake && !flight.plane.dock)) {
      if (!e.repeat) action();
    } else if (flying && flightHold(code) && !(code===k.brake && flight.plane?.dock)) {
      if (!e.repeat) holds.set(e.code,code);
    } else if (e.code === 'Space') {
      if (!e.repeat) action();
    } else if (e.code === 'KeyB') {
      if (!e.repeat) boardShip();
    } else if (e.code === 'KeyX' || e.code === 'KeyN') {
      if (!e.repeat && !roadKey?.(e.code)) return;
    } else if (/^Key[RCTJVFGL]$/.test(e.code) || code==='KeyO' && (flying || flight.mode==='docked')) {
      if (!e.repeat) roverKey(e.code);
    } else if (e.code === k.home) home();
    else if (['+','=','-'].includes(e.key)) {
      if (!roadKey?.(e.key === '-' ? 'Minus' : 'Equal')) zoom(e.key === '-' ? 1/1.18 : 1.18);
    }
    else if (cameraArrow(code) || /^Key[WASDQE]$/.test(e.code)) {
      if (!e.repeat) hold(e.code,e.code);
    }
    else return;
    e.preventDefault();
  });
  window.addEventListener('keyup', e => holds.delete(e.code));
  window.addEventListener('blur', release);
  byId('discover').addEventListener('click',release);
  byId('plus').onclick = () => zoom(1.2);
  byId('minus').onclick = () => zoom(1/1.2);
  byId('home').onclick = home;
  // Pointer users can resume flight with Space. Tab users keep the focused lens button.
  byId('lens').onclick = e => { if (e.detail) canvas.focus(); };
  byId('help').onclick = byId('pause').onclick = byId('resume').onclick = pause;
  aircraft();
  return {release, releasePedals, stick};
}
