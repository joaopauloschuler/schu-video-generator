import { LIMITS, STEP, newFlight, step, telemetry } from './flight.mjs';
import { flightCue, reading } from './guidance.mjs';

const byId = id => document.getElementById(id);
const dialog = document.querySelector('dialog');
const header = document.querySelector('header');
const panel = document.querySelector('.instruments');
const controls = document.querySelector('.controls');
const keys = new Set();
const pointers = new Map();
const buttons = new Map([...document.querySelectorAll('[data-code]')].map(b => [b.dataset.code, b]));
const held = code => keys.has(code) || [...pointers.values()].includes(code);

let flight = newFlight();
let running = false;
let previous;
let remainder = 0;
let draw;

function instruments() {
  const data = telemetry(flight);
  byId('range').textContent = flight.range.toFixed(2);
  for (const [name, value] of Object.entries(data)) {
    const display = byId(name);
    const { text, exceeded } = reading(value, LIMITS[name]);
    display.textContent = text;
    display.classList.toggle('warning', exceeded);
  }
  const clock = n => String(Math.floor(n)).padStart(2, '0');
  byId('clock').textContent = clock(flight.elapsed / 60) + ':' + clock(flight.elapsed % 60);
  const { message, warning = false, contactTime } = flightCue(flight, data, held('Space'));
  byId('contactTime').textContent = contactTime ?? 'to port';
  const hint = byId('guidance');
  if (hint.textContent !== message) hint.textContent = message;
  hint.classList.toggle('warning', warning);
}

function render() {
  instruments();
  const { x, y, pixelsPerMetre } = draw(flight);
  const cx = innerWidth / 2;
  const cy = innerHeight / 2;
  // On short screens the guidance moves from the panel to just below the header.
  const cue = byId('guidance').getBoundingClientRect();
  const top = Math.max(header.getBoundingClientRect().bottom, cue.bottom <= cy ? cue.bottom : 0);
  const bottom = Math.min(panel.getBoundingClientRect().top, controls.getBoundingClientRect().top);

  // Stop at the first edge along the true bearing, leaving room for the diamond.
  const margin = 22;
  const scale = Math.min(1, x ? (cx - margin) / Math.abs(x) : 1,
    y ? ((y < 0 ? cy - top : bottom - cy) - margin) / Math.abs(y) : 1);
  const target = byId('target');
  target.style.visibility = scale > 0 ? 'visible' : 'hidden';
  target.style.transform = `translate(${x * scale}px, ${y * scale}px)`;

  // A clipped bearing or a ring smaller than the center dot cannot show true alignment.
  const radius = LIMITS.offset * pixelsPerMetre;
  const fits = radius >= 5 && radius + 1 <= Math.min(cx, cy - top, bottom - cy);
  byId('offsetRing').setAttribute('r', scale === 1 && fits ? radius : 0);
}

function updateButtons() {
  for (const [code, button] of buttons) button.classList.toggle('pressed', held(code));
}

function release() {
  keys.clear();
  pointers.clear();
  updateButtons();
}

function showDebrief() {
  const table = byId('debrief');
  table.hidden = !flight.result;
  if (table.hidden) return;
  table.caption.textContent = `Flight time ${flight.elapsed.toFixed(1)} s · Range ${flight.range.toFixed(2)} m`;
  const data = telemetry(flight);
  for (const row of table.tBodies[0].rows) {
    const name = row.dataset.metric;
    const { text, exceeded } = reading(data[name], LIMITS[name]);
    row.cells[1].textContent = text;
    row.cells[2].textContent = '≤ ' + LIMITS[name].toFixed(2);
    row.cells[3].textContent = exceeded ? 'Over' : 'OK';
    row.classList.toggle('warning', exceeded);
  }
}

function showPanel() {
  release();
  const { result } = flight;
  const messages = {
    'Docked': 'Capture confirmed. All docking checks passed.',
    'Hard contact': 'Start braking earlier. Use a short forward pulse for the last metre.',
    'Excess drift': 'Brake to cancel sideways drift before the final approach.',
    'Missed port': 'Center the diamond on the crosshair. Brake to hold alignment before moving forward.',
    'Out of range': 'Stay within 15 m of the approach axis and 60 m of the port.',
  };
  byId('heading').textContent = result || 'Flight paused';
  byId('detail').textContent = result ? messages[result] :
    'Use W A S D to center the diamond. E moves forward and Q reverses thrust. Release to coast or hold Space to brake. At contact, keep closing speed, offset and drift within the limits shown.';
  showDebrief();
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
  document.querySelector('main').hidden = false;
  render();
  bindControls();
  byId('loading').hidden = true;
  requestAnimationFrame(frame);
} catch (error) {
  byId('loading').textContent = 'Camera unavailable. Enable WebGL 2 and serve the game from the repository root.';
  console.error(error);
}
