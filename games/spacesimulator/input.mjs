import { departing } from './departure.mjs';
import { lunar } from './lunar.mjs';
import { STEP, completed, step } from './flight.mjs';

const RETRY_SECONDS = 3;
const SAMPLES_PER_SECOND = 10;
const STEERING = ['KeyW', 'KeyS', 'KeyA', 'KeyD', 'Space'];
const AXIAL = ['KeyQ', 'KeyE', 'Space'];
const ALL_COMMANDS = [...STEERING, 'KeyQ', 'KeyE'];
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
};

/** Track physical holds and untimed button activations on the flight clock (milliseconds). */
export function flightInput(flight) {
  // Key codes and numeric pointer IDs are independent, even on the same button.
  const holds = new Map();
  const pulses = new Map();
  const held = code => pulses.has(code) || [...holds.values()].includes(code);
  let previous;
  let remainder = 0;
  let paused = false;
  const history = [{ ...flight }];
  let nextSample = flight.elapsed + 1 / SAMPLES_PER_SECOND;
  let waitingForRetry = false;
  let retried = false;

  function enabled(code) {
    if (flight.stage === 'storm') {
      if (code === 'Space') return flight.breakout;
      if (code === 'KeyE') return flight.sample < 1;
      if (code === 'KeyW' || code === 'KeyS') return !flight.breakout;
    }
    if (flight.stage === 'drop' && flight.elapsed && code === 'KeyE') return false;
    return (STAGE_COMMANDS[flight.stage] ?? ALL_COMMANDS).includes(code);
  }

  function clear() {
    holds.clear();
    pulses.clear();
    remainder = 0;
  }

  function record() {
    if (flight.elapsed < nextSample) return;
    history.push({ ...flight });
    if (history.length > RETRY_SECONDS * SAMPLES_PER_SECOND + 1) history.shift();
    nextSample += 1 / SAMPLES_PER_SECOND;
  }

  function retrySeconds() {
    if (!flight.result || completed(flight)) return 0;
    return flight.elapsed - history[0].elapsed;
  }

  function retry() {
    if (!retrySeconds()) return false;
    Object.assign(flight, history[0]);
    history.length = 1;
    nextSample = flight.elapsed + 1 / SAMPLES_PER_SECOND;
    clear();
    previous = undefined;
    paused = false;
    waitingForRetry = true;
    retried = true;
    return true;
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
      const forward = held('KeyE');
      step(flight, {
        right: held('KeyD') - held('KeyA'),
        up: held('KeyW') - held('KeyS'),
        // Q coasts in the lower orbit. On the Moon, E overrides a held rate trim.
        forward: lunar(flight) && forward ? 1 : forward - (previousStage !== 'phase' && held('KeyQ')),
        brake: held('Space'),
      }, dt);
      moved = true;
      if (flight.result) {
        clear();
        break;
      }
      // Keep pitch and power through liftoff. Release holds at a change of controls.
      const reset = flight.stage !== previousStage && !departing(flight);
      for (const [source, code] of holds) {
        if (reset || !enabled(code)) holds.delete(source);
      }
      record();
      remainder -= dt;
      for (const [code, duration] of pulses) {
        if (reset || duration <= dt || !enabled(code)) pulses.delete(code);
        else pulses.set(code, duration - dt);
      }
    }
    return moved;
  }

  // A click without a physical key or pointer (null) contributes one timed pulse.
  function press(source, code, now) {
    if (paused || holds.has(source) || !enabled(code)) return false;
    advance(now, true);
    if (flight.result || !enabled(code)) return false;
    previous = now;
    waitingForRetry = false;
    if (source === null) pulses.set(code, (pulses.get(code) ?? 0) + STEP);
    else holds.set(source, code);
    return true;
  }

  function release(source, now) {
    if (!holds.has(source)) return false;
    advance(now, true);
    holds.delete(source);
    return true;
  }

  function pause(now) {
    advance(now, true);
    clear();
    paused = true;
  }

  function resume(now) {
    paused = false;
    if (previous !== undefined) previous = now;
  }

  return {
    enabled, held, advance, press, release, pause, resume, retry, retrySeconds,
    get retried() { return retried; },
    get waitingForRetry() { return waitingForRetry; },
    get running() { return !paused && previous !== undefined && !flight.result; },
  };
}
