import { activeGate, activeLeg, completed } from './flight.mjs';
import { odysseyLeg } from './odyssey-guidance.mjs';
import { marsLeg } from './mars-legs.mjs';
import { europaLeg } from './europa-legs.mjs';
import { titanLeg } from './titan-legs.mjs';
import { proximaChapter, proximaLeg } from './proxima-legs.mjs';

const RETRY_SECONDS = 3;
const SAMPLE_SECONDS = 0.1;
const MAX_FRAMES = 4096;

// Thin older stretches of very long flights, keeping the first visit to each
// leg, all gate crossings, the branch point and the latest 600 frames.
function compact(frames, boundary) {
  const recent = frames.length - 600;
  const spacing = (frames[recent].flight.elapsed - frames[0].flight.elapsed) / (MAX_FRAMES / 2);
  const seen = new Set();
  let next = -Infinity;
  return frames.filter((frame, index) => {
    if (index >= recent) return true;
    // Numbered dives and flights repeat indefinitely in exploration mode.
    const key = frame.flight.destination === 'proxima' && frame.flight.base === 5 ? frame.label?.replace(/ \d+$/, '') :
      frame.flight.destination === 'titan' && frame.flight.titanTime ? frame.flight.stage : frame.label;
    const landmark = frame.label && !seen.has(key);
    if (landmark) seen.add(key);
    if (!landmark && frame !== boundary && frame.flight.elapsed < next) return false;
    next = frame.flight.elapsed + spacing;
    return true;
  });
}

/** Read the original pilot clock, including fractional ticks at transitions and contact. */
function playback(frames, boundary) {
  const chapters = [];
  frames.forEach((frame, index) => {
    const label = frame.label || (frame === boundary && 'Practice');
    if (label) chapters.push({ index, label, elapsed: frame.flight.elapsed });
  });
  const last = frames.length - 1;
  let index = 0;
  let previous, elapsed;

  function seek(target) {
    previous = undefined;
    index = Math.max(0, Math.min(last, Math.round(target)));
  }

  function toggle(now) {
    if (previous !== undefined) return seek(index);
    if (index === last) index = 0;
    previous = now;
    elapsed = frames[index].flight.elapsed;
  }

  function advance(now, rate = 1) {
    if (previous === undefined) return false;
    elapsed += Math.max(0, now - previous) * rate / 1000;
    previous = now;
    const start = index;
    while (index < last && frames[index + 1].flight.elapsed <= elapsed) index++;
    if (index === last) previous = undefined;
    return index !== start;
  }

  return {
    chapters, last, duration: frames[last].flight.elapsed, seek, toggle, advance,
    get playing() { return previous !== undefined; },
    get index() { return index; },
    get frame() { return frames[index]; },
  };
}

/** Keep one attempt in memory. Practice keeps the prefix but replaces its future. */
export function flightRecorder(flight, commands, pilot) {
  let frames = [];
  let boundary, leg, nextSample = flight.elapsed;

  function record(tap = false, commandStage = flight.stage, physicalKeys, action) {
    const current = activeLeg(flight);
    const last = frames.at(-1);
    let label = flight.result;
    if (!label && last && flight.gateIndex > last.flight.gateIndex) {
      label = 'Gate ' + flight.gateIndex + (activeGate(flight) ? ' clear' : ' · Dock');
    } else if (!label && current !== leg) {
      const journeyLeg = flight.destination === 'proxima' ? proximaLeg : flight.destination === 'titan' ? titanLeg :
        flight.destination === 'europa' ? europaLeg : flight.destination === 'mars' ? marsLeg : null;
      label = journeyLeg ? journeyLeg(current, flight).name : flight.odyssey ? odysseyLeg(current).name :
        current === 'docking' && activeGate(flight) ? 'Approach' : current[0].toUpperCase() + current.slice(1);
    } else if (!label && flight.destination === 'proxima') {
      label = proximaChapter(flight, last.flight);
    }
    const keys = physicalKeys ?? commands();
    if (!tap && !label && flight.elapsed < nextSample) {
      // Short taps and one-tick activations can fit between regular samples.
      if (flight.elapsed === last.flight.elapsed) return;
      if (keys.length === last.commands.length && keys.every((key, i) => key === last.commands[i])) return;
    }
    if (flight.elapsed >= nextSample) nextSample += SAMPLE_SECONDS;
    leg = current;
    frames.push({ flight: { ...flight }, commands: keys, commandStage, label,
      physical: Boolean(physicalKeys), pilot: pilot?.record(), action });
    if (frames.length > MAX_FRAMES) frames = compact(frames, boundary);
  }

  record();
  boundary = frames[0];

  function retryPoint() {
    if (!flight.result || completed(flight) || flight.elapsed <= boundary.flight.elapsed) return null;
    let index = frames.length - 2;
    // Count back from the last chance to steer, even if both tanks ran dry before commit.
    let lastControl = flight.elapsed - (flight.coast ?? 0);
    while (frames[index] !== boundary) {
      const state = frames[index].flight;
      if (state.fuelQ === 0 && state.fuelE === 0) lastControl = state.elapsed;
      else if (state.elapsed <= lastControl - RETRY_SECONDS) break;
      index--;
    }
    return { index, seconds: flight.elapsed - frames[index].flight.elapsed };
  }

  function rewind(index) {
    if (!Number.isInteger(index)) return false;
    const frame = frames[index];
    if (!flight.result || !frame || frame.flight.result) return false;
    for (const key of Object.keys(flight)) {
      if (!Object.hasOwn(frame.flight, key)) delete flight[key];
    }
    Object.assign(flight, frame.flight);
    boundary = frame;
    frames.length = index + 1;
    leg = activeLeg(flight);
    nextSample = flight.elapsed + SAMPLE_SECONDS;
    return frame;
  }

  return { record, rewind, retryPoint, review: () => flight.result ? playback(frames.slice(), boundary) : null };
}
