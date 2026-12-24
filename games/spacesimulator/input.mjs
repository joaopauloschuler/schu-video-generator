import { STEP, step } from './flight.mjs';

/** Track physical holds and untimed button activations on the flight clock (milliseconds). */
export function flightInput(flight) {
  // Key codes and numeric pointer IDs are independent, even on the same button.
  const holds = new Map();
  const pulses = new Map();
  const held = code => pulses.has(code) || [...holds.values()].includes(code);
  let previous;
  let remainder = 0;
  let paused = false;

  function clear() {
    holds.clear();
    pulses.clear();
    remainder = 0;
  }

  function advance(now, flush = false) {
    if (paused || previous === undefined || flight.result) return false;
    remainder += Math.min(0.25, Math.max(0, now - previous) / 1000);
    previous = now;
    // Frames consume whole ticks. At an input boundary finish the old command first.
    let moved = false;
    while (remainder >= STEP || (flush && remainder > 0)) {
      const dt = Math.min(STEP, remainder, ...pulses.values());
      step(flight, {
        right: held('KeyD') - held('KeyA'),
        up: held('KeyW') - held('KeyS'),
        forward: held('KeyE') - held('KeyQ'),
        brake: held('Space'),
      }, dt);
      moved = true;
      if (flight.result) {
        clear();
        break;
      }
      remainder -= dt;
      for (const [code, duration] of pulses) {
        if (duration <= dt) pulses.delete(code);
        else pulses.set(code, duration - dt);
      }
    }
    return moved;
  }

  // A click without a physical key or pointer (null) contributes one timed pulse.
  function press(source, code, now) {
    if (paused || holds.has(source)) return false;
    advance(now, true);
    if (flight.result) return false;
    previous = now;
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
    held, advance, press, release, pause, resume,
    get running() { return !paused && previous !== undefined && !flight.result; },
  };
}
