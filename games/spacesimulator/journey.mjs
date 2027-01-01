import { flightInput } from './input.mjs';
import { LIMITS, completed, overLimit } from './flight.mjs';
import { MISSIONS, missionFlight } from './missions.mjs';
import { ORBIT_ALTITUDE, ORBIT_SPEED } from './departure.mjs';
import { inEntryCorridor } from './return.mjs';
import { LAUNCH_BUDGET, earthEntry } from './odyssey-flight.mjs';
import { matches, matchesShape } from './snapshot.mjs';
export { matches };

const RUNWAY = MISSIONS.find(mission => mission.id === 'runway');
const VERSION = 1;

export function journeyFlight() {
  return { ...missionFlight(RUNWAY), odyssey: true, goal: 'Landed', missionTime: 0,
    propellant: LAUNCH_BUDGET, condition: 100, kit: false };
}

export function docked(flight) {
  return matches(flight, { range: 0, closing: 0, vx: 0, vy: 0 }) &&
    !overLimit(Math.hypot(flight.x, flight.y), LIMITS.offset);
}

/** Check the flat fields and shared launch and docking constraints. */
export function validSnapshot(flight, shape, capacity) {
  const { stage, elapsed, missionTime, propellant, condition, gateIndex } = flight;
  if (!matchesShape(flight, shape)) return false;
  if (stage === 'runway') return matches(flight, shape);
  if (flight.odyssey !== true || flight.goal !== 'Landed' || flight.result !== null ||
      condition <= 0 || condition > 100 || propellant < 0 || propellant > capacity ||
      flight.orbitTime <= 0 || elapsed < flight.orbitTime || missionTime <= 0 ||
      flight.destination !== shape.destination) return false;
  if (stage === 'orbit') {
    // The usual approach takes 30 m/s. Leave room for steering and braking.
    return propellant >= 50 && gateIndex === 0 && flight.range === RUNWAY.start.range &&
      flight.altitude >= ORBIT_ALTITUDE && flight.speed >= ORBIT_SPEED &&
      matches(flight, { x: shape.x, y: shape.y, closing: 0, vx: 0, vy: 0 });
  }
  if (gateIndex !== RUNWAY.gates.length) return false;
  return stage !== 'service' || (propellant > 0 && docked(flight));
}

export function safeEntry(flight) {
  if (!inEntryCorridor(flight.entryBurn)) return false;
  const entry = { orbitTime: flight.orbitTime, entryBurn: flight.entryBurn };
  earthEntry(entry);
  return matches(flight, entry);
}

/** One official save slot. Pilot practice and recorder playback cannot write it. */
export function journey(key, initial, safe, storage = () => globalThis.localStorage, { openEnded, prepare, onResume } = {}) {
  let active, persisted, checkpoint = null, saved = false, status = 'new';
  try {
    persisted = storage().getItem(key);
    const data = JSON.parse(persisted);
    if (data?.version === VERSION) {
      if (!openEnded && data.status === 'complete' && !Object.hasOwn(data, 'flight')) status = 'complete';
      if (data.status === 'active') {
        const flight = { ...data.flight, gates: RUNWAY.gates };
        if (safe(flight)) {
          checkpoint = Object.freeze(flight);
          status = 'active';
        }
      }
      saved = status !== 'new';
    }
  } catch { /* Missing or corrupt saves leave the runway available. */ }

  function save(flight, restart = false) {
    // A second tab may have continued the survey. Check before updating
    // either its atlas or its checkpoint. An explicit restart still wins.
    if ((prepare || openEnded) && !restart) {
      try {
        const current = storage().getItem(key);
        if (current && current !== persisted) {
          saved = false;
          return;
        }
      } catch { /* Continue with the in-memory checkpoint. */ }
    }
    if (flight.result) {
      if (openEnded || flight.stage !== 'rollout' || !completed(flight) || flight.speed !== 0) return;
      checkpoint = null;
      status = 'complete';
    } else {
      prepare?.(flight);
      if (!safe(flight)) return;
      checkpoint = Object.freeze({ ...flight });
      status = 'active';
    }
    try {
      const data = { version: VERSION, status };
      // The immutable gates always come from the mission, never from storage.
      if (checkpoint) data.flight = { ...checkpoint, gates: undefined };
      const text = JSON.stringify(data);
      if (saved && !restart && text === persisted) return;
      storage().setItem(key, text);
      persisted = text;
      saved = true;
    } catch { saved = false; }
  }

  function resume(onTransition) {
    if (!checkpoint) return null;
    const flight = { ...checkpoint };
    prepare?.(flight);
    active = flight;
    const input = flightInput(flight, () => {
      if (flight !== active) return;
      // A voyage commits this handoff and its ship costs in the same transaction.
      if (onTransition) onTransition(flight, () => save(flight));
      else save(flight);
    });
    onResume?.(input);
    return { flight, input };
  }

  return {
    start(onTransition) { save(initial(), true); return resume(onTransition); },
    resume,
    get checkpoint() { return checkpoint; },
    get status() { return status; },
    get saved() { return saved; },
  };
}
