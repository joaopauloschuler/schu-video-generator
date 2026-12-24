import { LIMITS, newFlight, telemetry } from './flight.mjs';
import { flightInput } from './input.mjs';
import { debrief, flightCue, formatTime, reading } from './guidance.mjs';
import { flightView, targetMarker } from './sights.mjs';

const byId = id => document.getElementById(id);
const dialog = document.querySelector('dialog');
const main = document.querySelector('main');
const header = document.querySelector('header');
const panel = document.querySelector('.instruments');
const controls = document.querySelector('.controls');
const buttons = new Map([...document.querySelectorAll('[data-code]')].map(b => [b.dataset.code, b]));

let flight = newFlight();
let input = flightInput(flight);
let draw;
let renderPending = false;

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
  const { message, warning = false, contactTime } = input.waitingForRetry
    ? { message: 'Rewound · Press a thruster or Brake to resume' }
    : flightCue(flight, data, input.held('Space'));
  byId('contactTime').textContent = contactTime ?? 'to port';
  const hint = byId('guidance');
  if (hint.textContent !== message) hint.textContent = message;
  hint.classList.toggle('warning', warning);
}

function render() {
  renderPending = false;
  instruments();
  const view = flightView(innerWidth, innerHeight, header.getBoundingClientRect(),
    byId('guidance').getBoundingClientRect(), panel.getBoundingClientRect(), controls.getBoundingClientRect());
  const { x, y, pixelsPerMetre } = draw(flight, innerHeight / 2 - view.centerY);
  const marker = targetMarker(view, x, y, LIMITS.offset * pixelsPerMetre);
  main.style.setProperty('--sight-y', `${view.centerY}px`);
  main.style.setProperty('--sight-scale', view.scale);
  const target = byId('target');
  target.classList.toggle('clipped', marker.clipped);
  target.style.transform = `translate(${marker.x}px, ${marker.y}px) rotate(${marker.angle}rad)`;
  byId('offsetRing').setAttribute('r', marker.ring);
}

function updateButtons() {
  for (const [code, button] of buttons) button.classList.toggle('pressed', input.held(code));
}

function showDebrief() {
  const table = byId('debrief');
  table.hidden = !flight.result;
  if (table.hidden) return;
  const { caption, checks } = debrief(flight);
  table.caption.textContent = caption;
  for (const row of table.tBodies[0].rows) {
    const check = checks[row.dataset.metric];
    row.hidden = !check;
    if (!check) continue;
    const { text, limit, exceeded } = check;
    row.cells[1].textContent = text;
    row.cells[2].textContent = '≤ ' + limit;
    row.cells[3].textContent = exceeded ? 'Over' : 'OK';
    row.classList.toggle('warning', exceeded);
  }
}

function showPanel() {
  input.pause(performance.now());
  updateButtons();
  render();
  const { result } = flight;
  const messages = {
    'Docked': 'Capture confirmed. All docking checks passed.',
    'Hard contact': 'Start braking earlier. Use a short forward pulse for the last metre.',
    'Excess drift': 'Brake to cancel sideways drift before the final approach.',
    'Missed port': 'Center the diamond on the crosshair. Brake to hold alignment before moving forward.',
    'Out of range': 'Brake earlier to stay inside the practice area.',
  };
  byId('heading').textContent = result || 'Flight paused';
  byId('detail').textContent = result ? messages[result] :
    'Use W A S D to follow the chevron and center the diamond. E moves forward and Q reverses thrust. Release to coast or hold Space to brake. At contact, keep closing speed, offset and drift within the limits shown.';
  showDebrief();
  const seconds = input.retrySeconds();
  byId('retry').hidden = !seconds;
  if (seconds) byId('retry').textContent = `Retry · Rewind ${formatTime(seconds)}`;
  byId('resume').textContent = result ? 'Fly again' : 'Resume flight';
  dialog.showModal();
}

function showFlight() {
  updateButtons();
  if (dialog.open) dialog.close();
  render();
}

function reset() {
  flight = newFlight();
  input = flightInput(flight);
  showFlight();
}

function resume() {
  if (flight.result) return;
  dialog.close();
  input.resume(performance.now());
}

function refresh() {
  if (flight.result) return showPanel();
  updateButtons();
  renderPending = true;
}

function frame() {
  if (input.advance(performance.now())) refresh();
  if (renderPending) render();
  requestAnimationFrame(frame);
}

function release(source) {
  if (input.release(source, performance.now())) refresh();
}

function bindControls() {
  byId('pause').onclick = showPanel;
  byId('reset').onclick = reset;
  byId('retry').onclick = () => {
    if (input.retry()) showFlight();
  };
  byId('resume').onclick = () => flight.result ? reset() : resume();
  dialog.oncancel = event => {
    event.preventDefault();
    resume();
  };
  window.addEventListener('keydown', event => {
    if (event.ctrlKey || event.altKey || event.metaKey) return;
    const { code, repeat } = event;
    if (code === 'KeyR' && !repeat) return reset();
    if (code === 'KeyP' && !repeat) return dialog.open ? resume() : showPanel();
    const activate = code === 'Enter' || code === 'NumpadEnter';
    // Holding Enter across a dialog close must not activate the restored focus.
    if (repeat && (activate || code === 'Space')) return event.preventDefault();
    if (dialog.open) return;
    const command = activate ? event.target?.dataset?.code : code;
    if (!buttons.has(command)) return;
    event.preventDefault();
    if (!repeat) {
      input.press(code, command, performance.now());
      refresh();
    }
  });
  window.addEventListener('keyup', event => release(event.code));
  for (const [code, button] of buttons) {
    button.oncontextmenu = event => event.preventDefault();
    button.onpointerdown = event => {
      if (event.button !== 0 || dialog.open) return;
      event.preventDefault();
      if (input.press(event.pointerId, code, performance.now())) button.setPointerCapture(event.pointerId);
      refresh();
    };
    button.onpointerup = button.onpointercancel = button.onlostpointercapture =
      event => release(event.pointerId);
    button.onclick = event => {
      // Pointer clicks already have a measured hold. Assistive clicks have no duration.
      if (event.detail !== 0 || dialog.open) return;
      input.press(null, code, performance.now());
      refresh();
    };
  }
  window.addEventListener('blur', () => {
    if (input.running && !dialog.open) showPanel();
  });
  window.addEventListener('resize', render);
}

try {
  const { createView } = await import('./scene.mjs');
  draw = createView(byId('space'));
  for (const [name, limit] of Object.entries(LIMITS)) {
    byId(name + 'Limit').textContent = '≤ ' + limit.toFixed(2) + (name === 'offset' ? ' m' : ' m/s');
  }
  main.hidden = false;
  render();
  bindControls();
  byId('loading').hidden = true;
  requestAnimationFrame(frame);
} catch (error) {
  byId('loading').textContent = 'Camera unavailable. Enable WebGL 2 and serve the game from the repository root.';
  console.error(error);
}
