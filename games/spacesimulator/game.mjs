import { LIMITS, activeGate, targetFrame, telemetry } from './flight.mjs';
import { MISSIONS, medal, missionFlight, nextMission, pilotLog } from './missions.mjs';
import { flightInput } from './input.mjs';
import { debrief, flightCue, formatTime, gateLabel, reading } from './guidance.mjs';
import { flightView, targetMarker } from './sights.mjs';

const byId = id => document.getElementById(id);
const dialog = byId('panel');
const board = byId('board');
const main = document.querySelector('main');
const header = document.querySelector('header');
const panel = document.querySelector('.instruments');
const controls = document.querySelector('.controls');
const buttons = new Map([...document.querySelectorAll('[data-code]')].map(b => [b.dataset.code, b]));

const log = pilotLog();
let mission, flight, input;
let draw;
let renderPending = false;

function instruments() {
  const gate = activeGate(flight);
  const target = targetFrame(flight);
  const data = telemetry(target);
  byId('rangeLabel').textContent = gate ? gateLabel(flight) : 'Range';
  byId('range').textContent = target.range.toFixed(2);
  const limits = gate ? { offset: gate.radius } : LIMITS;
  for (const [name, value] of Object.entries(data)) {
    const display = byId(name);
    const limit = limits[name];
    const { text, exceeded } = reading(value, limit ?? Infinity);
    display.textContent = text;
    display.classList.toggle('warning', exceeded);
    byId(name + 'Limit').textContent = limit === undefined ? (name === 'closing' ? 'axial' : 'lateral') :
      '≤ ' + limit.toFixed(2) + (name === 'offset' ? ' m' : ' m/s');
  }
  const clock = n => String(Math.floor(n)).padStart(2, '0');
  byId('clock').textContent = clock(flight.elapsed / 60) + ':' + clock(flight.elapsed % 60);
  const { message, warning = false, contactTime } = input.waitingForRetry
    ? { message: 'Rewound · Press a thruster or Brake to resume' }
    : flightCue(flight, data, input.held('Space'));
  byId('contactTime').textContent = contactTime ?? (gate ? 'to gate' : 'to port');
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
  const radius = activeGate(flight)?.radius ?? LIMITS.offset;
  const marker = targetMarker(view, x, y, radius * pixelsPerMetre);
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

function missionCard(item, index, best) {
  const button = byId('missionCard').content.firstElementChild.cloneNode(true);
  const field = name => button.querySelector(name);
  const start = missionFlight(item);
  const current = item === mission;
  field('.number').textContent = String(index + 1).padStart(2, '0') + (current ? ' · Current' : '');
  if (current) button.setAttribute('aria-current', 'true');
  if (best !== null) {
    const rank = medal(item, best);
    field('.best').textContent = `${rank} · Best ${best.toFixed(2)} s`;
    field('.best').classList.add(rank);
  }
  field('strong').textContent = item.name;
  const route = item.gates ? ` · ${item.gates.length} gates` : '';
  field('.conditions').textContent = `${start.range} m · ${start.closing} m/s closing` + route;
  field('.objective').textContent = item.objective;
  field('.targets .Gold').textContent = `Gold ≤ ${item.gold} s`;
  field('.targets .Silver').textContent = `Silver ≤ ${item.silver} s`;
  button.onclick = () => reset(item);
  return button;
}

function pauseFlight() {
  input.pause(performance.now());
  updateButtons();
  render();
}

function showBoard() {
  if (!dialog.open) {
    pauseFlight();
    // An input boundary can finish a flight before the next animation frame.
    if (flight.result) return showPanel();
  }
  const bests = MISSIONS.map(log.best);
  const completed = bests.filter(time => time !== null).length;
  byId('completed').textContent = `${completed} / ${MISSIONS.length} cleared`;
  byId('progress').max = MISSIONS.length;
  byId('progress').value = completed;
  byId('missionCards').replaceChildren(...MISSIONS.map((item, i) => missionCard(item, i, bests[i])));
  board.showModal();
  board.scrollTop = 0;
}

function closeBoard() {
  board.close();
  if (!dialog.open) input.resume(performance.now());
}

function showAward() {
  const award = byId('award');
  const score = log.record(mission, flight, input.retried);
  award.hidden = !score && !input.retried;
  if (award.hidden) return;
  award.className = score?.medal ?? '';
  if (score) {
    const best = score.improved ? 'Personal best' : `Best ${score.best.toFixed(2)} s`;
    award.textContent = `${score.medal} · ${score.time.toFixed(2)} s · ${best}`;
  } else {
    award.textContent = 'Practice flight · Restart for medals and records.';
  }
}

function showPanel() {
  pauseFlight();
  const { result } = flight;
  const messages = {
    'Docked': 'Capture confirmed. All docking checks passed.',
    'Hard contact': 'Start braking earlier. Use a short forward pulse for the last metre.',
    'Excess drift': 'Brake to cancel sideways drift before the final approach.',
    'Missed port': 'Center the diamond on the crosshair. Brake to hold alignment before moving forward.',
    'Missed gate': 'Fly through the bright hoop. Keep your offset inside its radius as you cross.',
    'Out of range': 'Brake earlier to stay inside the practice area.',
  };
  byId('destination').textContent = mission.name + ' / Port 03';
  byId('heading').textContent = result || 'Flight paused';
  const objective = activeGate(flight) ? 'Clear the bright gates in order, then slow down for docking.' :
    'At contact, keep closing speed, offset and drift within the limits shown.';
  byId('detail').textContent = result ? messages[result] :
    'Use W A S D to follow the chevron and center the diamond. E moves forward and Q reverses thrust. Release to coast or hold Space to brake. ' + objective;
  showAward();
  showDebrief();
  const next = result === 'Docked' && nextMission(mission);
  byId('next').hidden = !next;
  if (next) byId('next').textContent = 'Next · ' + next.name;
  const seconds = input.retrySeconds();
  byId('retry').hidden = !seconds;
  if (seconds) byId('retry').textContent = `Retry · Rewind ${formatTime(seconds)}`;
  byId('resume').textContent = result ? 'Fly again' : 'Resume flight';
  dialog.showModal();
  dialog.scrollTop = 0;
}

function showFlight() {
  updateButtons();
  byId('practice').hidden = !input.retried;
  if (board.open) board.close();
  if (dialog.open) dialog.close();
  render();
}

function reset(selected = mission) {
  mission = selected;
  byId('missionName').textContent = mission.name;
  flight = missionFlight(mission);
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
  byId('reset').onclick = () => reset();
  byId('openMissions').onclick = byId('chooseMission').onclick = showBoard;
  byId('back').onclick = closeBoard;
  board.oncancel = event => {
    event.preventDefault();
    closeBoard();
  };
  byId('next').onclick = () => reset(nextMission(mission));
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
    if (code === 'KeyM' && !repeat) return board.open ? closeBoard() : showBoard();
    if (code === 'KeyP' && !repeat && !board.open) return dialog.open ? resume() : showPanel();
    const activate = code === 'Enter' || code === 'NumpadEnter';
    // Holding Enter across a dialog close must not activate the restored focus.
    if (repeat && (activate || code === 'Space')) return event.preventDefault();
    if (board.open || dialog.open) return;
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
  main.hidden = false;
  reset(MISSIONS[0]);
  bindControls();
  byId('loading').hidden = true;
  requestAnimationFrame(frame);
} catch (error) {
  byId('loading').textContent = 'Camera unavailable. Enable WebGL 2 and serve the game from the repository root.';
  console.error(error);
}
