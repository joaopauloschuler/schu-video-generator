import { RESCUE_ROUTE, rescueFlight } from './rescue.mjs';
import { RETURN_ROUTE, returnFlight } from './return.mjs';
import { departure } from './departure.mjs';
import { completed, newFlight } from './flight.mjs';

// Flight snapshots share the route and keep only their own progress.
function course(...gates) {
  return Object.freeze(gates.map(Object.freeze));
}

const HALO = course(
  { x: -0.75, y: 0.4, range: 16, radius: 2.2 },
  { x: 0.9, y: -0.35, range: 9, radius: 1.65 },
);

export const MISSIONS = [
  {
    id: 'runway', name: 'Runway to Kestrel', gold: 80, silver: 130,
    start: { ...departure(), range: 124 }, gates: HALO,
    route: ['runway', 'climb', 'insertion', 'orbit', 'docking'],
    conditions: 'Runway 36 · 150 km orbit', featured: true,
    objective: 'Take off, climb above the clouds and enter orbit. Fly through two gates to dock at Port 03.',
  },
  {
    id: 'return', name: 'Kestrel to Runway 36', gold: 80, silver: 110,
    start: returnFlight(), route: RETURN_ROUTE, conditions: '150 km orbit · Unpowered landing',
    objective: 'Undock, burn retrograde and bank through reentry. Flare over Runway 36 and brake to a stop.',
  },
  {
    id: 'rescue', name: 'Orbital Rescue', gold: 55, silver: 80,
    start: rescueFlight(), route: RESCUE_ROUTE, conditions: 'Half an orbit behind · Limited oxygen',
    objective: 'Drop into a faster orbit, intercept the disabled Lark and match velocity. Dock to save the crew.',
  },
  {
    id: 'kestrel', name: 'Kestrel', gold: 16, silver: 26, start: {},
    objective: 'Line up from below the port, then close the gap for a soft capture.',
  },
  {
    id: 'final', name: 'Final approach', gold: 6, silver: 12, start: { x: 0, y: 0, range: 2.5 },
    objective: 'Start on axis. Pulse forward and brake gently over the last few metres.',
  },
  {
    id: 'drift', name: 'Cross-drift recovery', gold: 12, silver: 20,
    start: { x: -2.25, y: 0.75, vx: 1.5, vy: -1.5, range: 7, closing: 2 },
    objective: 'Arrest a diagonal slide before it carries you past the port.',
  },
  {
    id: 'rendezvous', name: 'Fast rendezvous', gold: 16, silver: 28,
    start: { x: 6, y: -6, range: 49, closing: 8 },
    objective: 'Intercept from the lower right. Save enough distance to slow down.',
  },
  {
    id: 'halo', name: 'Halo run', gold: 15, silver: 30,
    start: { x: 0, y: 0, range: 24 },
    objective: 'Thread two wide gates. Hold a steady line for the final approach.',
    gates: HALO,
  },
  {
    id: 'slalom', name: 'Orbital slalom', gold: 24, silver: 45,
    start: { x: 0, y: 0, range: 40, closing: 2.5 },
    objective: 'Weave through three narrowing gates, then brake for capture.',
    gates: course(
      { x: -3, y: 1.5, range: 30, radius: 1.5 },
      { x: 1.5, y: -1.5, range: 20, radius: 1.25 },
      { x: -1.5, y: 1.5, range: 10, radius: 1 },
    ),
  },
];

/** Create a fresh attempt. The clock starts on the first flight input, even at speed. */
export function missionFlight(mission) {
  const flight = { ...newFlight(), ...mission.start };
  if (mission.gates) Object.assign(flight, { gates: mission.gates, gateIndex: 0 });
  return flight;
}

export function nextMission(mission) {
  return MISSIONS[MISSIONS.indexOf(mission) + 1];
}

/** Use the same hundredth of a second for the debrief, medals and records. */
export function missionTime(flight) {
  return Math.round(flight.elapsed * 100) / 100;
}

export function medal(mission, seconds) {
  if (seconds <= mission.gold) return 'Gold';
  return seconds <= mission.silver ? 'Silver' : 'Bronze';
}

/** Keep personal bests in simulated centiseconds, even when browser storage is blocked. */
export function pilotLog(storage = () => globalThis.localStorage) {
  const memory = new Map();
  const key = mission => 'schu-space-simulator/v1/' + mission.id;

  function best(mission) {
    let time = memory.get(mission.id) ?? Infinity;
    try {
      const saved = JSON.parse(storage().getItem(key(mission)));
      if (Number.isFinite(saved) && saved > 0 && saved < time) {
        time = saved;
        memory.set(mission.id, saved);
      }
    } catch { /* Missing or corrupt storage leaves the session record intact. */ }
    return Number.isFinite(time) ? time : null;
  }

  function record(mission, flight, retried) {
    if (retried || !completed(flight)) return null;
    const time = missionTime(flight);
    const previous = best(mission);
    const improved = previous === null || time < previous;
    if (improved) {
      memory.set(mission.id, time);
      try {
        storage().setItem(key(mission), String(time));
      } catch { /* Storage may be read-only or full. */ }
    }
    return { time, medal: medal(mission, time), improved, best: improved ? time : previous };
  }

  return { best, record };
}
