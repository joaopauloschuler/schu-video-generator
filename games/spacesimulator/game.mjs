import { LIMITS, STEP, coastOffset, newFlight, step, stopPoint, telemetry } from './flight.mjs';

const byId = id => document.getElementById(id);
const dialog = document.querySelector('dialog');
const keys = new Set();
const pointers = new Map();
const buttons = new Map([...document.querySelectorAll('[data-code]')].map(b => [b.dataset.code, b]));
const held = code => keys.has(code) || [...pointers.values()].includes(code);

let flight = newFlight();
let running = false;
let previous;
let remainder = 0;
let draw;

function guidance({ offset, drift, closing }) {
  const stop = stopPoint(flight);
  if (closing > LIMITS.closing && stop.range < Math.max(1, closing * 0.75)) {
    return 'Brake now · Hold Space to slow down';
  }
  if (held('Space')) return drift || closing ? 'Braking on all axes' : 'Holding position';
  if (drift > LIMITS.drift && Math.hypot(stop.x, stop.y) <= LIMITS.offset) {
    return 'Brake now to stop over the port';
  }
  if (offset > LIMITS.offset) {
    const horizontal = flight.x < 0 ? 'right' : 'left';
    const vertical = flight.y < 0 ? 'up' : 'down';
    const direction = [
      Math.abs(flight.x) > 0.24 && horizontal,
      Math.abs(flight.y) > 0.24 && vertical,
    ].filter(Boolean).join(' and ');
    return `Move ${direction} to center the diamond`;
  }
  if (drift > LIMITS.drift) return 'Hold Brake to cancel sideways drift';
  if (closing <= 0) return 'Aligned · Use short forward pulses to approach';
  if (closing > LIMITS.closing) return 'Slow to the closing limit before contact';
  if (coastOffset(flight) > LIMITS.offset) return 'Drifting off target · Brake to cancel drift';
  return 'Ready for capture · Coast to the port';
}

function instruments() {
  const data = telemetry(flight);
  byId('range').textContent = flight.range.toFixed(2);
  for (const [name, value] of Object.entries(data)) {
    const display = byId(name);
    display.textContent = value.toFixed(2);
    display.classList.toggle('warning', value > LIMITS[name]);
  }
  const clock = n => String(Math.floor(n)).padStart(2, '0');
  byId('clock').textContent = clock(flight.elapsed / 60) + ':' + clock(flight.elapsed % 60);
  const message = guidance(data);
  const hint = byId('guidance');
  if (hint.textContent !== message) hint.textContent = message;
  hint.classList.toggle('warning', message.startsWith('Brake now'));
}

function render() {
  const { x, y } = draw(flight);
  const clamp = (n, max) => Math.sign(n) * Math.min(Math.abs(n), max);
  const dx = clamp(x, innerWidth / 2 - 22);
  const dy = clamp(y, innerHeight * 0.25);
  byId('target').style.transform = `translate(${dx}px, ${dy}px)`;
  instruments();
}

function updateButtons() {
  for (const [code, button] of buttons) button.classList.toggle('pressed', held(code));
}

function release() {
  keys.clear();
  pointers.clear();
  updateButtons();
}

function showPanel() {
  release();
  const { result, closing, elapsed } = flight;
  const messages = {
    'Docked': `Capture confirmed in ${elapsed.toFixed(1)} seconds at ${closing.toFixed(2)} m/s.`,
    'Hard contact': 'Start braking earlier. Use a short forward pulse for the last metre.',
    'Excess drift': 'Brake to cancel sideways drift before the final approach.',
    'Missed port': 'Center the diamond on the crosshair. Brake to hold alignment before moving forward.',
    'Out of range': 'Stay within 15 m of the approach axis and 60 m of the port.',
  };
  byId('heading').textContent = result || 'Flight paused';
  byId('detail').textContent = result ? messages[result] :
    'Use W A S D to center the diamond. E moves forward and Q reverses thrust. Release to coast or hold Space to brake. At contact, keep closing speed, offset and drift within the limits shown.';
  byId('resume').textContent = result ? 'Fly again' : 'Resume flight';
  dialog.showModal();
}

function reset() {
  release();
  flight = newFlight();
  running = false;
  remainder = 0;
  if (dialog.open) dialog.close();
  render();
}

function resume() {
  if (flight.result) return reset();
  dialog.close();
  previous = performance.now();
}

function advance(now) {
  if (dialog.open || !running) return;
  remainder += Math.min(0.25, Math.max(0, now - previous) / 1000);
  previous = now;
  if (remainder < STEP) return;
  const commands = {
    right: held('KeyD') - held('KeyA'),
    up: held('KeyW') - held('KeyS'),
    forward: held('KeyE') - held('KeyQ'),
    brake: held('Space'),
  };
  while (remainder >= STEP) {
    step(flight, commands);
    remainder -= STEP;
  }
  render();
  if (flight.result) showPanel();
}

function frame() {
  advance(performance.now());
  requestAnimationFrame(frame);
}

function press() {
  if (!running) previous = performance.now();
  running = true;
  updateButtons();
}

function bindControls() {
  byId('pause').onclick = showPanel;
  byId('reset').onclick = reset;
  byId('resume').onclick = resume;
  dialog.oncancel = event => {
    event.preventDefault();
    resume();
  };
  window.addEventListener('keydown', event => {
    if (event.ctrlKey || event.altKey || event.metaKey) return;
    const { code, repeat } = event;
    if (code === 'KeyR' && !repeat) return reset();
    if (code === 'KeyP' && !repeat) return dialog.open ? resume() : showPanel();
    if (dialog.open || !buttons.has(code)) return;
    event.preventDefault();
    if (!repeat) {
      advance(performance.now());
      if (dialog.open) return;
      keys.add(code);
      press();
    }
  });
  window.addEventListener('keyup', event => {
    if (!keys.has(event.code)) return;
    advance(performance.now());
    keys.delete(event.code);
    updateButtons();
  });
  for (const [code, button] of buttons) {
    button.oncontextmenu = event => event.preventDefault();
    button.onpointerdown = event => {
      if (event.button !== 0) return;
      event.preventDefault();
      advance(performance.now());
      if (dialog.open) return;
      button.setPointerCapture(event.pointerId);
      pointers.set(event.pointerId, code);
      press();
    };
    button.onlostpointercapture = event => {
      advance(performance.now());
      pointers.delete(event.pointerId);
      updateButtons();
    };
  }
  window.addEventListener('blur', () => {
    if (running && !dialog.open) showPanel();
  });
  window.addEventListener('resize', render);
}

try {
  const { createView } = await import('./scene.mjs');
  draw = createView(byId('space'));
  for (const [name, limit] of Object.entries(LIMITS)) {
    byId(name + 'Limit').textContent = '≤ ' + limit.toFixed(2) + (name === 'offset' ? ' m' : ' m/s');
  }
  render();
  bindControls();
  byId('loading').hidden = true;
  document.querySelector('main').hidden = false;
  requestAnimationFrame(frame);
} catch (error) {
  byId('loading').textContent = 'Camera unavailable. Enable WebGL 2 and serve the game from the repository root.';
  console.error(error);
}
