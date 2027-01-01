import { committed, mounting } from './mountain.mjs';
import { departing } from './departure.mjs';
import { missionAxes, missionCode, missionCommand, missionCommands } from './mission-keys.mjs';
import { inEntryCorridor } from './return.mjs';
import { transferring } from './odyssey-transfer.mjs';
import { marsTransferring } from './mars-transfer.mjs';
import { marsFlightTap } from './mars-flight.mjs';
import { marsDroneTap } from './mars-drone.mjs';
import { marsLabels } from './mars-legs.mjs';
import { europaLabels, europaTap } from './europa-legs.mjs';
import { titanLabels, titanTap } from './titan-legs.mjs';
import { titanSite } from './titan-world.mjs';
import { proximaLabels, proximaTap } from './proxima-legs.mjs';
import { proximaMilestone, proximaSurface, safeProximaSurface } from './proxima-surface.mjs';
import { STEP, step } from './flight.mjs';
import { flightKeys as k } from './flight-keys.mjs';
import { missionPilot } from './mission-pilot.mjs';
import { flightRecorder } from './recorder.mjs';

const STEERING = ['KeyW', 'KeyS', 'KeyA', 'KeyD', 'Space'];
const AXIAL = ['KeyQ', 'KeyE', 'Space'];
const recorded = [...missionCommands, 'KeyX'];
const STAGE_COMMANDS = {
  drop: ['KeyQ', 'KeyE'],
  phase: ['KeyQ', 'KeyE'],
  raise: ['KeyQ'],
  match: ['Space'],
  undock: AXIAL,
  burn: ['KeyE'],
  entry: STEERING,
  glide: [...STEERING, 'KeyQ'],
  rollout: ['KeyA', 'KeyD', 'Space'],
  relay: STEERING,
  pair: STEERING,
  trace: STEERING,
  skim: AXIAL,
  'mount Q': STEERING,
  'mount E': ['KeyA', 'KeyD', 'Space'],
  deflect: AXIAL,
  service: ['KeyE', 'Space'],
  moonNode: STEERING,
  earthNode: STEERING,
  moonCoast: AXIAL,
  earthCoast: AXIAL,
  moonCapture: ['Space'],
  earthApproach: ['Space'],
  moonSite: ['KeyA', 'KeyD', 'Space'],
  moonLanded: ['Space'],
  roverOut: STEERING,
  roverBack: STEERING,
  moonLift: ['KeyE', 'Space'],
  moonOrbit: ['Space'],
};

/** Track physical holds and untimed button activations on the flight clock (milliseconds). */
export function flightInput(flight, onTransition) {
  // Key codes and numeric pointer IDs are independent, even on the same button.
  const holds = new Map();
  const pulses = new Map();
  const tapped = new Set();
  const held = code => pulses.has(code) || [...holds.values()].includes(code);
  let previous;
  let remainder = 0;
  let paused = false;
  let halted = false;
  const pilot = missionPilot(flight);
  let physical = false;
  const recorder = flightRecorder(flight, () => recorded.filter(held), pilot);
  let waitingForRetry = false;
  let retried = false;
  let nextSurvey = flight.elapsed + 8;
  const surveying = () => flight.destination === 'titan' && flight.titanRadar && !flight.homebound && !flight.result;
  const crossing = flight.destination === 'proxima';
  let pendingMilestone = false;

  // A chart selection works while paused. Keep it on the recorder clock.
  function target(id) {
    if (halted || !surveying() || (id !== '' && !titanSite(id))) return false;
    if (flight.titanTarget === id) return true;
    flight.titanTarget = id;
    if (!retried) onTransition?.(flight);
    recorder.record(true);
    return true;
  }

  function enabled(code) {
    if (code === 'KeyX') return departing(flight);
    if (['moonClimb', 'marsChute', 'marsClimb', 'europaClimb'].includes(flight.stage) ||
        (flight.stage === 'proximaBrake' && flight.brakeRange)) {
      return waitingForRetry && code === 'Space';
    }
    if (flight.stage === 'service' && code === 'Space') return flight.kit;
    const labels = crossing ? proximaLabels(flight) : flight.destination === 'titan' ? titanLabels(flight) :
      flight.destination === 'mars' ? marsLabels(flight) : flight.destination === 'europa' ? europaLabels(flight) : null;
    if (labels) return Object.hasOwn(labels, code);
    if (committed(flight)) return waitingForRetry && code === 'Space';
    if (flight.stage === 'burn' && code === 'Space') return waitingForRetry && inEntryCorridor(flight.burn);
    if (flight.stage === 'deflect') {
      if (code === 'KeyQ') return flight.fuelQ > 0;
      if (code === 'KeyE') return flight.fuelE > 0;
    }
    if (flight.stage === 'storm') {
      if (code === 'Space') return flight.breakout;
      if (code === 'KeyE') return flight.sample < 1;
      if (code === 'KeyW' || code === 'KeyS') return !flight.breakout;
    }
    if (flight.stage === 'drop' && flight.elapsed && code === 'KeyE') return false;
    return (STAGE_COMMANDS[flight.stage] ?? missionCommands).includes(code);
  }

  function clear() {
    pilot.clear();
    holds.clear();
    pulses.clear();
    tapped.clear();
    remainder = 0;
  }

  function takeOver(index) {
    if (halted) return false;
    const frame = recorder.rewind(index);
    if (!frame) return false;
    clear();
    pilot.restore(frame.pilot);
    physical = frame.physical;
    previous = undefined;
    paused = false;
    waitingForRetry = true;
    retried = true;
    return true;
  }

  function tick(dt, tap = false) {
    const previousStage = flight.stage;
    const milestone = crossing && proximaMilestone(flight);
    const { titanFinds, subFirst, subSecond } = flight;
    // Read before the tick consumes a pulse or releases the controls at a handoff.
    const keys = physical && pilot.mode ? pilot.commands() : null;
    if (keys) pilot.tick(dt, () => recorder.record(false, previousStage, keys));
    else {
      step(flight, missionAxes(previousStage, held), dt, recorder.record);
      // A scripted departure can change pitch and power inside the same mode.
      if (!physical && pilot.mode) pilot.restore();
      else pilot.sync();
    }
    const discovery = flight.titanFinds !== titanFinds;
    if (discovery && ((flight.titanFinds ^ titanFinds) & titanSite(flight.titanTarget)?.bit)) flight.titanTarget = '';
    const survey = surveying() && (discovery || flight.subFirst !== subFirst || flight.subSecond !== subSecond ||
      flight.elapsed >= nextSurvey);
    let transition = flight.stage !== previousStage || flight.result || survey;
    if (crossing && !retried && !flight.result && proximaSurface(flight)) {
      // A scan can happen in a climb or a landing during a flare. Wait for a safe pose.
      pendingMilestone ||= transition || milestone !== proximaMilestone(flight);
      transition = pendingMilestone && safeProximaSurface(flight);
      if (transition) pendingMilestone = false;
    }
    if (!retried && transition) {
      nextSurvey = flight.elapsed + 8;
      onTransition?.(flight);
    }
    recorder.record(tap, previousStage, keys);
  }

  function advance(now, flush = false) {
    if (paused || previous === undefined || flight.result) return false;
    remainder += Math.min(0.25, Math.max(0, now - previous) / 1000);
    previous = now;
    // Frames consume whole ticks. At an input boundary finish the old command first.
    let moved = false;
    while (remainder >= STEP || (flush && remainder > 0)) {
      const dt = Math.min(STEP, remainder, ...pulses.values());
      const previousStage = flight.stage;
      const selecting = mounting(flight);
      tick(dt);
      moved = true;
      if (flight.result || halted) {
        clear();
        break;
      }
      // Keep pitch and power through liftoff. Release holds at a change of controls.
      // Socket and spin choices advance once per press.
      const reset = selecting || (flight.stage !== previousStage && !departing(flight));
      const inactive = code => reset || !enabled(code) || (previousStage !== flight.stage &&
        missionCode(previousStage, code) !== missionCode(flight.stage, code));
      for (const [source, code] of holds) {
        if (inactive(code)) holds.delete(source);
      }
      remainder -= dt;
      for (const [code, duration] of pulses) {
        if (duration <= dt || inactive(code)) pulses.delete(code);
        else pulses.set(code, duration - dt);
      }
    }
    return moved;
  }

  function startPilot(now) {
    const mode = pilot.mode;
    if (paused || !mode || flight.result) return false;
    advance(now, true);
    if (halted || flight.result || mode !== pilot.mode) return false;
    if (!physical) {
      clear();
      pilot.restore();
      physical = true;
    }
    previous = now;
    waitingForRetry = false;
    return true;
  }

  function pressKey(source, code, now) {
    if (!pilot.mode) return press(source, missionCommand(flight.stage, code), now, true);
    if (pilot.has(source) || !pilot.enabled(code) || !startPilot(now)) return false;
    if (!pilot.press(source, code)) return false;
    if (code === k.cut || code === k.translate) recorder.record(true, flight.stage, [...pilot.commands(), code]);
    return true;
  }

  function setThrottle(value, now) {
    if (!pilot.enabled(k.increase) || !startPilot(now)) return;
    pilot.setThrottle(value);
    recorder.record(true, flight.stage, pilot.commands(), 'Throttle');
  }

  function toggleAssist(now) {
    if (!pilot.enabled(k.bankLeft) || !startPilot(now)) return;
    pilot.assist = !pilot.assist;
    recorder.record(true, flight.stage, pilot.commands(), 'Assist');
  }

  // A click without a physical key or pointer (null) contributes one timed pulse.
  function press(source, code, now, fromKey = false) {
    if (paused || holds.has(source) || tapped.has(source) || !enabled(code)) return false;
    const stage = flight.stage;
    advance(now, true);
    if (halted || flight.result || (fromKey && pilot.mode) || !enabled(code) || (stage !== flight.stage &&
      (flight.odyssey || missionCode(stage, code) !== missionCode(flight.stage, code)))) return false;
    // Scripted pilots use logical mission commands. Real controls stay physical during coasts.
    if (physical && !fromKey) pilot.clear();
    physical = fromKey;
    previous = now;
    waitingForRetry = false;
    if (code === 'KeyX') {
      // A held throttle or a queued touch must not restart the engine.
      for (const [id, command] of holds) if (command === 'KeyE') holds.delete(id);
      pulses.delete('KeyE');
      flight.throttle = 0;
      pulses.set(code, STEP);
      recorder.record(true);
      pulses.delete(code);
      return true;
    }
    // Apply each discrete command at its actual timestamp, even if several
    // taps occur in one frame. A held key cannot repeat across the handoff.
    if (proximaTap(flight, code) || titanTap(flight, code) || europaTap(flight, code) || marsTransferring(flight) ||
        marsFlightTap(flight, code) || marsDroneTap(flight, code) || transferring(flight) ||
        ['moonSite', 'moonLanded', 'moonOrbit'].includes(stage) || (stage === 'service' && code === 'Space')) {
      if (source !== null) tapped.add(source);
      pulses.set(code, STEP);
      tick(0, true);
      pulses.delete(code);
      if (stage !== flight.stage) {
        holds.clear();
        pulses.clear();
      }
      return true;
    }
    if (source === null) pulses.set(code, (pulses.get(code) ?? 0) + STEP);
    else holds.set(source, code);
    return true;
  }

  function release(source, now) {
    if (pilot.has(source)) {
      advance(now, true);
      pilot.release(source);
      return true;
    }
    if (tapped.delete(source)) return true;
    if (!holds.has(source)) return false;
    const code = holds.get(source);
    const moved = advance(now, true);
    // A discrete tap still counts if the clock gives both events the same timestamp.
    const spaceTap = code === 'Space' && (flight.stage === 'deflect' || flight.stage === 'moonLift');
    if (!moved && (mounting(flight) || spaceTap)) {
      pulses.set(code, STEP);
    }
    holds.delete(source);
    return true;
  }

  function pause(now, { saveSurvey = true } = {}) {
    advance(now, true);
    clear();
    if (saveSurvey && !retried && !paused && (surveying() || (crossing && safeProximaSurface(flight)))) {
      onTransition?.(flight);
    }
    paused = true;
  }

  function resume(now) {
    if (halted) return;
    paused = false;
    if (previous !== undefined) previous = now;
  }

  return {
    pilot, pressKey, setThrottle, toggleAssist,
    halt() { halted = paused = true; clear(); },
    get halted() { return halted; },
    enabled, held, advance, press, release, pause, resume, target, takeOver, review: recorder.review,
    retry: () => takeOver(recorder.retryPoint()?.index),
    retrySeconds: () => recorder.retryPoint()?.seconds ?? 0,
    get retried() { return retried; },
    get waitingForRetry() { return waitingForRetry; },
    get running() { return !paused && previous !== undefined && !flight.result; },
  };
}
