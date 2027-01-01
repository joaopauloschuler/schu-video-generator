import { WINDOW, committed, mountain, mounting } from './mountain.mjs';
import { mountainHelp, mountainInstruments, mountainReport } from './mountain-guidance.mjs';
import { signal, reserve } from './signal.mjs';
import { signalHelp, signalInstruments, signalReport } from './signal-guidance.mjs';
import { storm } from './storm.mjs';
import { stormHelp, stormInstruments, stormReport } from './storm-guidance.mjs';
import { exhausted, rescuing, onMap, orbitState } from './rescue.mjs';
import { approachBudget, rescueHelp, rescueInstruments, rescueResults } from './rescue-guidance.mjs';
import { CAPTURE_ANGLE, LIMITS, activeGate, activeLeg, completed, targetFrame, telemetry } from './flight.mjs';
import { MISSIONS, medal, missionFlight, nextMission, pilotLog } from './missions.mjs';
import { expedition } from './expedition.mjs';
import { expeditionBoard, expeditionPanel } from './expedition-view.mjs';
import { boardModes } from './board.mjs';
import { voyageBoard } from './voyage-board.mjs';
import { odyssey } from './odyssey.mjs';
import { landerDocking } from './odyssey-flight.mjs';
import { transferMap, transferring } from './odyssey-transfer.mjs';
import { marsJourney } from './mars.mjs';
import { marsTransferCoast, marsTransferMap, marsTransferring } from './mars-transfer.mjs';
import { europaJourney } from './europa.mjs';
import { europaTransferCoast, europaTransferMap, europaTransferring } from './europa-transfer.mjs';
import { europaDiving } from './europa-sub.mjs';
import { titanAtlas, titanExploration, titanJourney } from './titan.mjs';
import { titanTransferCoast, titanTransferMap, titanTransferring } from './titan-transfer.mjs';
import { titanFlying } from './titan-flight.mjs';
import { titanDiving } from './titan-sub.mjs';
import { createTitanAtlasView } from './titan-atlas-view.mjs';
import { proximaJourney } from './proxima.mjs';
import { proximaTransferring } from './proxima-transfer.mjs';
import { proximaSurface, proximaMilestone } from './proxima-surface.mjs';
import { odysseyDetail, odysseyInstruments } from './odyssey-guidance.mjs';
import { journeyDeck, odysseyPanel, showOdysseyLeg, updateOdysseyHud } from './odyssey-view.mjs';
import { departing, departureCue, timeScale, RUNWAY, ROTATE, ORBIT_ALTITUDE, ORBIT_SPEED } from './departure.mjs';
import { returning } from './return.mjs';
import { returnInstruments, returnHelp, returnResults } from './return-guidance.mjs';
import { lunar, lunarProjection } from './lunar.mjs';
import { lunarVisitLabels } from './odyssey-lunar-guidance.mjs';
import { lunarHelp, lunarInstruments, lunarReport } from './lunar-guidance.mjs';
import { missionCode, missionCommand, missionKey } from './mission-keys.mjs';
import { missionCamera } from './mission-camera.mjs';
import { bindCameraOverlay } from './camera-controls.mjs';
import { flightOrbit } from './yard-viewport.mjs';
import { flightKeys as k } from './flight-keys.mjs';
import { bindHold } from './pilot-deck.mjs';
import { missionDeck } from './mission-deck.mjs';
import { pilotMode } from './mission-pilot.mjs';
import { flightInput } from './input.mjs';
import { recorderControls } from './recorder-view.mjs';
import { debrief, flightCue, formatTime, gateLabel, pilotCue, reading, rewindCue } from './guidance.mjs';
import { flightView, targetMarker } from './sights.mjs';

const byId = id => document.getElementById(id);
const dialog = byId('panel');
const board = byId('board');
const main = document.querySelector('main');
const header = document.querySelector('header');
const panel = document.querySelector('.instruments');
const controls = document.querySelector('.controls');
const reticle = document.querySelector('.reticle');
const buttons = new Map([...controls.querySelectorAll('[data-command]')].map(b => [b.dataset.command, b]));

const pilotDeck = missionDeck(() => input, refresh, press, release);
const log = pilotLog();
const journey = expedition();
let mission, flight, input, attempt, deck;
let draw;
let renderPending = false;
const camera = missionCamera(flightOrbit(byId('space')), byId('flightView'), () => { renderPending = true; });

function resumeFromBoard() {
  closeBoard();
  if (dialog.open) resume();
}

const showExpedition = expeditionBoard(journey, flyLeg, resumeFromBoard, () => {
  if (dialog.open) expeditionPanel(journey, attempt, flight.result, input.retried);
});
const atlas = titanAtlas();
const showAtlas = createTitanAtlasView(atlas, id => {
  if (!input.target(id)) return;
  resumeFromBoard();
  render();
});
const decks = {
  odyssey: journeyDeck('odyssey', odyssey(), flyOdyssey, resumeFromBoard),
  mars: journeyDeck('mars', marsJourney(), flyOdyssey, resumeFromBoard),
  europa: journeyDeck('europa', europaJourney(), flyOdyssey, resumeFromBoard),
  titan: journeyDeck('titan', titanJourney(undefined, atlas), flyOdyssey, resumeFromBoard),
  titanFree: journeyDeck('titanFree', titanExploration(undefined, atlas), flyOdyssey, resumeFromBoard),
  proxima: journeyDeck('proxima', proximaJourney(), flyOdyssey, resumeFromBoard),
};
let boardMode;
function refreshVoyage() {
  voyageBoard(boardMode,{log,decks,fly:reset,select:selectBoard});
}
const selectBoard = boardModes(mode => {
  boardMode=mode;
  refreshVoyage();
  const live = !input.retried && !flight.result;
  showExpedition(mode === 'expedition', Boolean(attempt && live));
  decks[mode]?.showBoard(live && deck?.id === mode ? flight : null);
  if (mode === 'titan') {
    decks.titanFree.showBoard(live && flight.titanFree ? flight : null);
    const surveying = !flight.result && (titanFlying(flight) || titanDiving(flight));
    showAtlas(surveying ? flight : null, input.retried);
  }
});

const recorder = recorderControls(main, render, () => {
  // Reopen the original result, including its award, without scoring again.
  render();
  camera.pause();
  dialog.showModal();
  byId('review').focus();
}, index => {
  if (input.takeOver(index)) showFlight();
});

function labelCommand(code, label, stage) {
  const button = buttons.get(code);
  const key = missionKey(stage, code);
  button.dataset.code = missionCode(stage, code);
  button.querySelector('kbd').textContent = key;
  button.setAttribute('aria-label', label + ', ' + key);
  button.title = label + ' (' + key + ')';
  button.querySelector('span').textContent = label;
}

function standardLabels(flight) {
  const { stage } = flight;
  const bank = { KeyA: 'Bank L', KeyD: 'Bank R' };
  const pitch = { KeyW: 'Nose ↑', KeyS: 'Nose ↓' };
  const move = { KeyW: 'Up', KeyS: 'Down', KeyA: 'Left', KeyD: 'Right' };
  if (stage === 'burn') return { KeyE: 'Burn', Space: 'Coast' };
  if (storm(flight)) return { ...pitch, ...bank, KeyE: 'Scoop', KeyQ: 'Trim', Space: 'Hook' };
  if (signal(flight)) return stage === 'skim' ? { KeyE: 'Dive', KeyQ: 'Exit', Space: 'Scan' } :
    { ...move, Space: stage === 'trace' ? 'Tune' : 'Drop' };
  if (mountain(flight)) return mounting(flight) ?
    { KeyA: 'Prev', KeyD: 'Next', KeyW: 'Spin +', KeyS: 'Spin −', Space: 'Mount' } :
    { KeyQ: 'Fire Q', KeyE: 'Fire E', Space: committed(flight) ? 'Coast' : 'Commit' };
  if (onMap(flight)) return { KeyE: stage === 'drop' ? 'Economy' : 'Raise', KeyQ: 'Coast', Space: 'Match' };
  if (lunar(flight)) return lunarVisitLabels(flight);
  return {};
}

function needsMap(state) {
  return onMap(state) || (mountain(state) && !committed(state)) || transferMap(state) || marsTransferMap(state) ||
    proximaTransferring(state) || proximaSurface(state) ||
    europaTransferMap(state) || europaDiving(state) || titanTransferMap(state) || titanFlying(state) || titanDiving(state);
}

// Building, sampling, firing the brake and seeking in the recorder can change the controls within a stage.
let lastControls;
function crossingControls(state) {
  if (state.destination === 'proxima') return [proximaMilestone(state), state.landings, state.brakeRange].join('/');
}

function showStage(flight) {
  lastControls = crossingControls(flight);
  const stage = flight.stage ?? 'docking';
  const launch = departing(flight);
  const home = returning(flight);
  const chart = onMap(flight);
  const moon = lunar(flight);
  const riding = storm(flight);
  const orbit = stage === 'orbit';
  const leg = activeLeg(flight);
  const route = byId('route');
  const plan = mission?.route ?? [];
  route.hidden = !plan.length;
  const current = plan.indexOf(leg);
  route.replaceChildren(...plan.map((name, index) => {
    const item = document.createElement('li');
    item.textContent = name === 'docking' ? 'dock' : name;
    item.classList.toggle('done', index < current);
    if (index === current) item.setAttribute('aria-current', 'step');
    return item;
  }));
  main.dataset.stage = leg;
  const rock = mountain(flight);
  const mode = pilotMode(flight);
  const labels = mode ? null : deck?.labels(flight);
  const actions = mode ? {} : labels ?? standardLabels(flight);
  main.classList.toggle('piloting', Boolean(mode));
  controls.hidden = Boolean(mode);
  pilotDeck.show(mode);
  main.classList.toggle('named-pad', Boolean(actions.KeyA || actions.KeyW));
  if (deck?.board === 'titan') {
    byId('openMissions').querySelector('small').textContent = titanFlying(flight) || titanDiving(flight) ? 'Atlas ▾' : 'Missions ▾';
  }
  const alternate = home || chart || moon || riding || rock || signal(flight) || Boolean(labels);
  main.classList.toggle('departing', launch || alternate);
  main.classList.toggle('chart', !mode && !actions.KeyA && !actions.KeyW);
  const map = byId('orbitMap');
  map.hidden = !needsMap(flight);
  map.setAttribute('aria-label', stage === 'subArm' ? 'Sonar paused for close-up sampling at the vent.' :
    proximaTransferring(flight) ? 'Proxima flight instruments. Align with the highlighted target.' :
    proximaSurface(flight) ? 'Dusk field radar. North points toward the star. Gold marks your target.' :
    titanDiving(flight) ? 'Kraken Mare sonar. Amber marks the next sounding and the square marks the boat.' :
    titanFlying(flight) ? 'North-up terrain radar. Gold marks the waypoint, red shows storms and cyan marks the carrier.' :
    titanTransferring(flight) ? 'Saturn transfer chart, ring crossing, Titan descent and return guidance.' :
    europaDiving(flight) ? 'Sonar chart of the cave, tether and sub beneath Europa’s ice.' :
    europaTransferring(flight) ? 'Europa transfer route, flyby corridors and radiation belts.' :
    marsTransferring(flight) ? 'Earth–Mars transfer path, launch window and arrival corridor.' :
    transferring(flight) ? 'Earth–Moon transfer path and arrival window.' :
    rock ? 'Asteroid sockets, push arrows and Earth clearance forecast.' :
    'Earth orbit map. Mint rescue ship and amber Lark.');
  byId('departure').hidden = !launch;
  byId('readouts').hidden = !alternate;
  byId('docking').hidden = launch || alternate;
  if (deck) showOdysseyLeg(deck, leg, flight);
  else byId('missionName').textContent = orbit ?
    `Orbit · ${Math.round(flight.altitude / 1000)} km · ${(flight.speed / 1000).toFixed(1)} km/s` : mission.name;
  for (const [code, button] of buttons) {
    button.hidden = !actions[code];
    if (button.hidden) delete button.dataset.code;
    else labelCommand(code, actions[code], stage);
  }
}

function launchInstruments(flight) {
  const runway = flight.stage === 'runway';
  byId('airspeed').textContent = Math.floor(flight.speed);
  byId('altitude').textContent = (flight.altitude / 1000).toFixed(flight.altitude < 10000 ? 2 : 1);
  byId('pitch').textContent = Math.round(flight.pitch);
  byId('throttle').textContent = Math.round(flight.throttle * 100);
  byId('speedGoal').textContent = runway ? `↑ ${ROTATE} m/s` : `↑ ${ORBIT_SPEED} m/s`;
  byId('heightGoal').textContent = runway ? Math.max(0, Math.ceil(RUNWAY - flight.distance)) + ' m left' :
    `↑ ${ORBIT_ALTITUDE / 1000} km`;
  byId('pitchGoal').textContent = flight.stage === 'insertion' ? 'Level ±5°' : 'Aim 30°';
  byId('scale').textContent = timeScale(flight).toFixed(1) + '× sim';
  return departureCue(flight);
}

function dockingInstruments(flight, pose) {
  const gate = activeGate(flight);
  const target = targetFrame(flight);
  const data = telemetry(target);
  byId('rangeLabel').textContent = gate ? gateLabel(flight) : landerDocking(flight) ? 'Orbiter' : 'Range';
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
  const angle = reading(pose.angle, CAPTURE_ANGLE);
  byId('angle').textContent = angle.exceeded ? Math.ceil(pose.angle) : Math.round(pose.angle);
  byId('angle').classList.toggle('warning', angle.exceeded);
  byId('angleLimit').textContent = '≤ ' + CAPTURE_ANGLE + '°';
  const cue = flightCue(flight, data, recorder.frame?.commands.includes(k.brake) ?? input.pilot.active(k.brake));
  byId('contactTime').textContent = cue.contactTime ?? (gate ? 'to gate' : 'to port');
  return cue;
}

function readouts({ metrics, ...cue }) {
  const panel = byId('readouts');
  metrics.forEach(([label, value, units, detail, warning], i) => {
    let item = panel.children[i];
    if (!item) {
      item = document.createElement('div');
      item.innerHTML = '<dt></dt><dd><span></span> </dd><small></small>';
      panel.append(item);
    }
    const [title, data, target] = item.children;
    title.textContent = label;
    data.firstChild.textContent = value;
    data.lastChild.data = ' ' + units;
    data.classList.toggle('warning', Boolean(warning));
    target.textContent = detail;
  });
  return cue;
}

function instruments(flight, orbit, touchdown, pose) {
  if (rescuing(flight) && !orbit) byId('missionName').textContent = approachBudget(flight);
  if (europaDiving(flight) || titanDiving(flight) || titanFlying(flight)) {
    // Transfer control to the active instrument or docking latch as soon as it is in range.
    const action = deck.labels(flight).Space;
    if (byId('brake').querySelector('span').textContent !== action) labelCommand('Space', action, flight.stage);
  } else if (orbit) {
    const label = buttons.get('KeyQ').querySelector('span');
    const name = flight.stage === 'drop' && !flight.elapsed ? 'Fast' : 'Coast';
    if (label.textContent !== name) labelCommand('KeyQ', name, flight.stage);
  }
  const clock = n => String(Math.floor(n)).padStart(2, '0');
  if (deck) updateOdysseyHud(flight, deck, recorder.frame, input.retried);
  else byId('clock').textContent = flight.stage === 'deflect' ? 'Burn ' + (WINDOW - flight.burns).toFixed(1) + ' s' :
    signal(flight) ? 'Margin ' + Math.max(0, reserve(flight)).toFixed(1) + ' s' :
    clock(flight.elapsed / 60) + ':' + clock(flight.elapsed % 60);
  const special = flight.odyssey && odysseyInstruments(flight, touchdown);
  let cue = special ? readouts(special) : mountain(flight) ? readouts(mountainInstruments(flight)) :
    signal(flight) ? readouts(signalInstruments(flight)) :
    storm(flight) ? readouts(stormInstruments(flight)) :
    touchdown ? readouts(lunarInstruments(flight, touchdown)) :
    orbit ? readouts(rescueInstruments(flight, orbit)) : returning(flight) ? readouts(returnInstruments(flight)) :
    departing(flight) ? launchInstruments(flight) : dockingInstruments(flight, pose);
  if (pose) cue = pilotCue(flight, pose, cue);
  if (touchdown) byId('missionName').textContent = cue.prediction;
  if (flight.odyssey && !recorder.frame && !input.running && !flight.result) {
    if (flight.stage === 'roverOut') cue.message = 'Hold W to unfold the rover · A/D to steer';
    if (flight.stage === 'moonCoast' || flight.stage === 'earthCoast' || marsTransferCoast(flight) ||
        europaTransferCoast(flight) || titanTransferCoast(flight)) {
      cue.message = 'Tap E to resume the coast · Space for ' + (flight.showTrajectory ? 'ship' : 'map');
    }
    if (flight.stage === 'titanClimb') cue.message = 'Tap E to resume the guided climb';
    if (flight.stage === 'titanCanopy') cue.message = 'Press A or D to steer and resume descent';
    if (flight.stage === 'proximaFlight') cue.message = 'Tap Q to resume the survey flight';
    if (flight.stage === 'proximaRover' && flight.shutters) cue.message = 'Tap Q to resume the flare countdown';
  }
  const { message, warning = false } = recorder.frame && flight.result
    ? { message: flight.result, warning: !completed(flight) }
    : input.waitingForRetry ? rewindCue(flight, cue, orbit) : cue;
  const hint = byId('guidance');
  if (hint.textContent !== message) hint.textContent = message;
  hint.classList.toggle('warning', warning);
}

function render() {
  const state = recorder.frame?.flight ?? flight;
  const look = camera.look(state, recorder.frame, board.open || dialog.open);
  renderPending = false;
  if (main.dataset.stage !== activeLeg(state) || needsMap(state) === byId('orbitMap').hidden ||
      lastControls !== crossingControls(state)) showStage(state);
  const orbit = onMap(state) ? orbitState(state) : null;
  const touchdown = lunar(state) ? lunarProjection(state) : null;
  const pose = recorder.frame ? recorder.frame.pilot : input.pilot.pose;
  instruments(state, orbit, touchdown, pose);
  const { left, right, bottom } = header.getBoundingClientRect();
  const view = flightView(innerWidth, innerHeight,
    { left, right, bottom: Math.max(bottom, byId(state.odyssey ? 'odysseyHud' : 'route').getBoundingClientRect().bottom) },
    byId('guidance').getBoundingClientRect(), panel.getBoundingClientRect(),
    (recorder.frame ? byId('recorder') : pose ? pilotDeck.base : controls).getBoundingClientRect());
  const projection = draw(state, view, orbit, touchdown, look, pose);
  const target = byId('target');
  target.hidden = !projection;
  const sight = projection?.sight;
  reticle.style.display = !sight || targetMarker(view, sight.x, sight.y, 0).clipped ? 'none' : '';
  if (!projection) return;
  if (sight) reticle.style.transform = `translate(${sight.x}px, ${sight.y}px)`;
  const { x, y, pixelsPerMetre } = projection;
  const radius = activeGate(state)?.radius ?? LIMITS.offset;
  const marker = targetMarker(view, x, y, radius * pixelsPerMetre);
  main.style.setProperty('--sight-y', `${view.centerY}px`);
  main.style.setProperty('--sight-scale', view.scale);
  target.classList.toggle('clipped', marker.clipped);
  target.style.transform = `translate(${marker.x}px, ${marker.y}px) rotate(${marker.angle}rad)`;
  byId('offsetRing').setAttribute('r', marker.ring);
}

function updateButtons() {
  if (input.pilot.mode) return pilotDeck.update();
  for (const [code, button] of buttons) {
    const disabled = !input.enabled(code);
    if (button.disabled !== disabled) button.disabled = disabled;
    button.classList.toggle('pressed', input.held(code));
  }
}

function showDebrief() {
  const table = byId('debrief');
  const contact = flight.stage === 'proximaDescent' || ['Missed lakebed', 'Hard Mars landing', 'Lander tipped',
    'Fractured ice', 'Hard ice landing', 'Skidded on ice', 'Hard splashdown'].includes(flight.result);
  table.hidden = !flight.result || (flight.odyssey && !contact && !landerDocking(flight) && !['orbit', 'lunar', 'glide', 'rollout'].includes(flight.stage))
    || mountain(flight) || departing(flight) || onMap(flight) || storm(flight) || signal(flight)
    || exhausted(flight.result) || flight.result === 'Left landing site' || (returning(flight) && !flight.touchdownSpeed);
  if (table.hidden) return;
  const { caption, checks } = debrief(flight, input.pilot.pose);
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

function scoreLabel(item, value) {
  return item.points ? value + ' pts' : value.toFixed(2) + ' s';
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
    field('.best').textContent = `${rank} · Best ${scoreLabel(item, best)}`;
    field('.best').classList.add(rank);
  }
  field('strong').textContent = item.name;
  const route = item.gates ? ` · ${item.gates.length} gates` : '';
  button.classList.toggle('featured', Boolean(item.featured));
  field('.conditions').textContent = (item.conditions ??
    `${start.range} m · ${start.closing} m/s closing`) + route;
  field('.objective').textContent = item.objective;
  const target = n => item.points ? '≥ ' + n + ' pts' : '≤ ' + n + ' s';
  field('.targets .Gold').textContent = 'Gold ' + target(item.gold);
  field('.targets .Silver').textContent = 'Silver ' + target(item.silver);
  button.onclick = () => reset(item);
  return button;
}

function pauseFlight() {
  input.pause(performance.now());
  updateButtons();
  render();
  camera.pause();
}

function showBoard(mode = deck?.board ?? (attempt ? 'expedition' : 'singleMissions')) {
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
  selectBoard(mode);
  board.showModal();
  board.scrollTop = 0;
}

function closeBoard() {
  board.close();
  if (!dialog.open) {
    camera.resume();
    input.resume(performance.now());
  }
}

function showAward() {
  const award = byId('award');
  const score = log.record(mission, flight, input.retried);
  attempt?.finish(flight, input.retried, score);
  award.hidden = !score && !input.retried;
  if (award.hidden) return;
  award.className = score?.medal ?? '';
  if (score) {
    const best = score.improved ? 'Personal best' : 'Best ' + scoreLabel(mission, score.best);
    award.textContent = `${score.medal} · ${scoreLabel(mission, score.value)} · ${best}`;
  } else {
    award.textContent = attempt ? 'Practice flight · No medals or records.' : 'Practice flight · Restart for medals and records.';
  }
}

function showPanel() {
  pauseFlight();
  const { result } = flight;
  const messages = {
    ...rescueResults,
    'Left runway': 'Steer along the centerline with Q and E. Pull up with S once you reach 80 m/s.',
    'Runway overrun': 'The runway is 2 km long. Hold + for full power and rotate with S at 80 m/s.',
    'Ground impact': 'Hold full power and raise the nose with S. Keep a positive pitch in the climb.',
    'Overshot orbit': 'Hold Space at 150 km to level out before you pass 300 km.',
    'Docked': 'Capture confirmed. All docking checks passed.',
    'Hard contact': 'Start braking earlier. Use a short forward pulse for the last metre.',
    'Excess drift': 'Brake to cancel sideways drift before the final approach.',
    'Misaligned port': 'Hold Align (Space) until the port angle is within ' + CAPTURE_ANGLE + '°. Brake with B to buy time.',
    'Missed port': 'Center the diamond on the crosshair. Brake to hold alignment before moving forward.',
    'Missed gate': 'Fly through the bright hoop. Keep your offset inside its radius as you cross.',
    'Out of range': 'Brake earlier to stay inside the practice area.',
  };
  const home = returning(flight);
  if (!flight.odyssey) byId('destination').textContent = mission.name + (mountain(flight) ? ' / Earth' : signal(flight) ? ' / Relay' :
    storm(flight) ? ' / Skyhook' : lunar(flight) ? ' / Moon' :
    home ? ' / Earth' : rescuing(flight) ? ' / Lark' : ' / Port 03');
  byId('heading').textContent = result || 'Flight paused';
  const objective = activeGate(flight) ? 'Clear the bright gates in order, then slow down for docking.' :
    'Keep closing speed, offset and drift within the limits shown.';
  const detail = flight.odyssey && odysseyDetail(flight);
  byId('detail').textContent = detail || (mountain(flight) ? (result ? mountainReport(flight) : mountainHelp) :
    signal(flight) ? (result ? signalReport(flight) : signalHelp) :
    storm(flight) ? (result ? stormReport(flight) : stormHelp(flight)) :
    lunar(flight) ? (result ? lunarReport(flight) : lunarHelp) :
    home ? (result ? returnResults[result] : returnHelp) :
    result ? messages[result] : onMap(flight) ? rescueHelp : departing(flight) ?
    'Hold + for four seconds or slide Throttle to full. − reduces power, X cuts it and B brakes. Q/E steer. At 80 m/s hold S to pitch up to 30°. W lowers the nose and A/D bank. Assist levels the wings on release. Hold Space at 150 km and reach 7,700 m/s. Z switches WASD to thrusters. R/F thrust up or down in flight.' :
    'Press Z for Translate. Center the diamond with A/D and R/F. W moves forward and S reverses. B cuts power and brakes. Press Z again to steer. Q/E yaw, W/S pitch and A/D bank. Assist stops rotation on release. Hold Align (Space) to face the port within ' + CAPTURE_ANGLE + '°. ' + objective);
  if (flight.odyssey) byId('award').hidden = true;
  else showAward();
  odysseyPanel(deck, flight, input.retried);
  expeditionPanel(journey, attempt, result, input.retried);
  showDebrief();
  byId('review').hidden = !result;
  const multiLeg = Boolean(attempt || flight.odyssey);
  const next = !multiLeg && completed(flight) && nextMission(mission);
  byId('next').hidden = !next;
  if (next) byId('next').textContent = 'Next · ' + next.name;
  const seconds = input.retrySeconds();
  byId('retry').hidden = !seconds;
  byId('retry').classList.toggle('secondary', multiLeg);
  if (seconds) byId('retry').textContent = `${multiLeg ? 'Practice' : 'Retry'} · Rewind ${formatTime(seconds)}`;
  byId('resume').hidden = Boolean(multiLeg && result);
  byId('resume').textContent = result ? 'Fly again' : 'Resume flight';
  byId('chooseMission').textContent = (titanFlying(flight) || titanDiving(flight)) ? 'Atlas and missions' :
    attempt && result ? 'Single missions' : 'Missions';
  dialog.showModal();
  dialog.scrollTop = 0;
}

function showFlight() {
  updateButtons();
  const reset = byId('reset');
  const action = !deck ? 'Reset flight' : deck.trip.checkpoint ? 'Restore checkpoint' : 'View ' + deck.title;
  reset.title = action + ' (Shift+R)';
  reset.setAttribute('aria-label', action);
  byId('practice').hidden = !input.retried;
  if (board.open) board.close();
  if (dialog.open) dialog.close();
  showStage(flight);
  render();
}

function beginFlight(selected, official, session) {
  camera.reset();
  attempt = official;
  mission = selected;
  ({ flight, input } = session);
  deck = flight.odyssey ? decks[flight.titanFree ? 'titanFree' : flight.destination ?? 'odyssey'] : null;
  document.body.dataset.journey = deck?.board ?? '';
  main.classList.toggle('odyssey', Boolean(flight.odyssey));
  byId('odysseyHud').hidden = !flight.odyssey;
  const brand = byId('openMissions');
  brand.classList.toggle('expedition', Boolean(attempt));
  brand.querySelector('b').textContent = deck ? deck.brand : !attempt ? 'SCHU' : attempt.leg ? 'Leg ' + attempt.leg + '/5' : 'Halo';
  brand.querySelector('small').textContent = attempt ? 'Expedition ▾' : 'Missions ▾';
  showFlight();
}

function reset(selected, official = null) {
  const flight = missionFlight(selected);
  beginFlight(selected, official, { flight, input: flightInput(flight) });
}

function flyOdyssey(session) {
  if (session) beginFlight(null, null, session);
}

function flyLeg(official) {
  if (official) reset(MISSIONS.find(item => item.id === official.id), official);
}

function restartFlight() {
  if (!flight.odyssey && !attempt) return reset(mission);
  if (attempt && journey.run.chosen !== mission.id) return showBoard();
  if (deck && !deck.trip.checkpoint) return showBoard();
  if (!dialog.open) {
    // Restart restores the previous survey checkpoint. A normal pause saves the current position.
    input.pause(performance.now(), { saveSurvey: false });
    if (flight.result) return showPanel();
  }
  if (deck) flyOdyssey(deck.trip.resume());
  else flyLeg(journey.launch(mission.id));
}

function resume() {
  if (flight.result) return;
  dialog.close();
  camera.resume();
  input.resume(performance.now());
}

function refresh() {
  if (flight.result) return showPanel();
  if (main.dataset.stage !== activeLeg(flight)) showStage(flight);
  updateButtons();
  renderPending = true;
}

function frame() {
  const now = performance.now();
  camera.advance(now);
  if (recorder.frame) recorder.advance(now);
  else if (input.advance(now)) refresh();
  if (renderPending) render();
  requestAnimationFrame(frame);
}

function press(source, code) {
  if (board.open || dialog.open || recorder.frame) return;
  input.pressKey(source, code, performance.now());
  refresh();
}

function release(source) {
  if (input.release(source, performance.now())) refresh();
}

function bindControls() {
  bindCameraOverlay(main);
  byId('pause').onclick = showPanel;
  byId('reset').onclick = byId('restoreOdyssey').onclick = byId('expeditionAction').onclick = restartFlight;
  byId('openMissions').onclick = () => showBoard();
  byId('chooseMission').onclick = () => showBoard(attempt && flight.result ? 'singleMissions' : undefined);
  byId('back').onclick = closeBoard;
  board.oncancel = event => {
    event.preventDefault();
    closeBoard();
  };
  byId('next').onclick = () => reset(nextMission(mission));
  byId('review').onclick = () => {
    dialog.close();
    recorder.open(input.review());
  };
  byId('retry').onclick = () => {
    if (input.retry()) showFlight();
  };
  byId('resume').onclick = () => flight.result ? restartFlight() : resume();
  dialog.oncancel = event => {
    event.preventDefault();
    resume();
  };
  const keyboard = new Set();
  const fields = 'input, select, textarea, [contenteditable]';
  // A native menu may consume the keyup. Keep independent pointer holds alive.
  main.addEventListener('focusin', event => {
    if (!event.target.closest(fields)) return;
    camera.clear();
    keyboard.forEach(release);
    keyboard.clear();
  });
  window.addEventListener('keydown', event => {
    if (event.defaultPrevented || event.isComposing || event.ctrlKey || event.altKey || event.metaKey) return;
    if (!recorder.frame && event.target.closest?.(fields)) return;
    const { code, repeat } = event;
    const activate = code === 'Enter' || code === 'NumpadEnter';
    // Holding Enter across a dialog close must not activate the restored focus.
    if (repeat && (activate || code === 'Space')) return event.preventDefault();
    if (recorder.frame) return recorder.keydown(event);
    if (code === 'KeyR' && event.shiftKey && !repeat && !board.open) return restartFlight();
    if (code === 'KeyM' && !repeat) return board.open ? closeBoard() : showBoard();
    if (code === 'KeyP' && !repeat && !board.open) return dialog.open ? resume() : showPanel();
    if (board.open || dialog.open || camera.keydown(event)) return;
    const physical = activate ? event.target?.dataset?.hold ?? event.target?.dataset?.code : code;
    const bound = input.pilot.mode ? input.pilot.enabled(physical) : buttons.has(missionCommand(flight.stage, physical));
    if (!bound && code !== 'Space') return;
    event.preventDefault();
    if (!repeat && bound) {
      keyboard.add(code);
      press(code, physical);
    }
  });
  window.addEventListener('keyup', event => {
    keyboard.delete(event.code);
    camera.release(event.code);
    release(event.code);
  });
  for (const button of buttons.values()) bindHold(button, press, release);
  function blur() {
    keyboard.clear();
    camera.clear();
    if (input.running && !dialog.open) showPanel();
  }
  window.addEventListener('blur', blur);
  document.addEventListener('visibilitychange', () => { if (document.hidden) blur(); });
  window.addEventListener('resize', render);
  for (const event of ['pageshow','storage']) window.addEventListener(event,()=>{
    if (board.open) refreshVoyage();
  });
}

try {
  const { createView } = await import('./scene.mjs');
  draw = createView(byId('space'), byId('orbitMap'));
  main.hidden = false;
  reset(MISSIONS[0]);
  bindControls();
  byId('loading').hidden = true;
  requestAnimationFrame(frame);
} catch (error) {
  byId('loading').textContent = 'Camera unavailable. Enable WebGL 2 and serve the game from the repository root.';
  console.error(error);
}
