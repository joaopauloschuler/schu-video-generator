import { clamp } from 'vidgen/music-time';

const byId = id => document.getElementById(id);

/** Canvas gestures, keyboard and independent steer buttons. Distances are screen pixels. */
export function controls(canvas, {rotate, zoom, home, pin, action, pause, roverKey, boardShip, roadKey}) {
  const pointers = new Map(), holds = new Map();
  const buttons = Array.from(document.querySelectorAll('[data-key]'));
  const held = key => [...holds.values()].includes(key);
  const axis = (a,b) => Number(held(a))-Number(held(b));
  function release() {
    pointers.clear();
    holds.clear();
  }
  function stick(dt) {
    const dx = axis('ArrowRight', 'ArrowLeft'), dy = axis('ArrowUp', 'ArrowDown');
    if (dx || dy) rotate(-dx*260*dt, dy*260*dt);
    for (const button of buttons) button.classList.toggle('active', held(button.dataset.key));
    return {right: axis('KeyD','KeyA'), forward: axis('KeyW','KeyS'), sink: axis('KeyE','KeyQ')};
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
      if (['KeyA','KeyD'].includes(button.dataset.key)) roadKey?.(button.dataset.key);
      holds.set(e.pointerId, button.dataset.key);
    };
    button.onpointerup = button.onpointercancel = button.onlostpointercapture = e => holds.delete(e.pointerId);
  }
  window.addEventListener('keydown', e => {
    if (e.ctrlKey || e.metaKey || e.altKey || document.querySelector('dialog[open]:not(#paused)')) return;
    if (e.code === 'KeyP' || e.key === '?' || e.key === 'Escape') {
      e.preventDefault();
      if (!e.repeat) pause();
      return;
    }
    if (byId('paused').open || e.target.matches('select, input')) return;
    if (e.code === 'Space' && e.target.tagName === 'BUTTON' && e.target.matches(':focus-visible')) return;
    if (e.code === 'Space') {
      if (!e.repeat) action();
    } else if (e.code === 'KeyB') {
      if (!e.repeat) boardShip();
    } else if (e.code === 'KeyX' || e.code === 'KeyN') {
      if (!e.repeat && !roadKey?.(e.code)) return;
    } else if (/^Key[RCTJVFGL]$/.test(e.code)) {
      if (!e.repeat) roverKey(e.code);
    } else if (e.code === 'Home') home();
    else if (['+','=','-'].includes(e.key)) {
      if (!roadKey?.(e.key === '-' ? 'Minus' : 'Equal')) zoom(e.key === '-' ? 1/1.18 : 1.18);
    }
    else if (/^(Arrow(Left|Right|Up|Down)|Key[WASDQE])$/.test(e.code)) {
      if (!e.repeat) {
        if (['KeyA','KeyD'].includes(e.code)) roadKey?.(e.code);
        holds.set(e.code,e.code);
      }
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
  return {release, stick};
}
