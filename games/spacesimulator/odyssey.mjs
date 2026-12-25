import { flightInput } from './input.mjs';
import { LIMITS, overLimit } from './flight.mjs';
import { MISSIONS, missionFlight } from './missions.mjs';
import { ORBIT_ALTITUDE, ORBIT_SPEED } from './departure.mjs';
import { FUEL, PAD, cargoMetrics, lunarFlight } from './lunar.mjs';
import { inEntryCorridor, returnFlight } from './return.mjs';
import { CAPACITY, LAUNCH_BUDGET, earthEntry } from './odyssey-flight.mjs';
import { MIN_INBOUND, transferFields, transferPlan } from './odyssey-transfer.mjs';
import { CIRCULARIZE, LUNAR_SITES, MIN_LUNAR, SURVEY_RADIUS, lunarOrbitFields, roverTarget } from './odyssey-lunar.mjs';

export { CAPACITY, LAUNCH_BUDGET };
const RUNWAY = MISSIONS.find(mission => mission.id === 'runway');
const KEY = 'schu-space-simulator/odyssey';
const VERSION = 1;
// Save only the handoff to each controllable leg. A bad approach, failed
// launch or overspeed glide must never replace a recoverable checkpoint.
const STAGES = [
  'runway', 'orbit', 'service', 'moonNode', 'moonCoast', 'moonCapture', 'moonSite', 'lunar',
  'moonLanded', 'roverOut', 'roverBack', 'moonLift', 'moonOrbit', 'earthNode', 'earthCoast',
  'earthApproach', 'entry',
];

function initial() {
  return { ...missionFlight(RUNWAY), odyssey: true, goal: 'Landed', missionTime: 0,
    propellant: LAUNCH_BUDGET, condition: 100, kit: false };
}

const matches = (flight, fields) => Object.entries(fields).every(([key, value]) => flight[key] === value);

function safeTransfer(flight, homebound) {
  const { stage, burnIndex, nodeStep, warpIndex, transferTime, injectionTime, injectionPilotTime } = flight;
  const start = transferFields(homebound, homebound ? 0 : MIN_LUNAR);
  if (stage === start.stage) return matches(flight, start);
  if (flight.transferReserve !== start.transferReserve ||
      !Number.isInteger(burnIndex) || burnIndex < 0 || burnIndex > 6 ||
      !Number.isInteger(nodeStep) || nodeStep < 0 || nodeStep > (homebound ? 25 : 32) ||
      !Number.isInteger(warpIndex) || warpIndex < 0 || warpIndex > start.warpIndex) return false;
  const plan = transferPlan(flight);
  const coast = stage === 'moonCoast' || stage === 'earthCoast';
  if (!plan.aligned || transferTime !== (coast ? 0 : plan.duration) ||
      injectionTime < plan.delay || injectionPilotTime < flight.orbitTime ||
      injectionPilotTime > flight.elapsed || injectionTime + transferTime > flight.missionTime) return false;
  // The checkpoint is taken at the handoff itself, before the next controls
  // can change the warp, run down the clock or spend more propellant.
  if (coast && (injectionPilotTime !== flight.elapsed || warpIndex !== start.warpIndex ||
      flight.showTrajectory)) return false;
  if (homebound || coast || stage === 'moonCapture' || stage === 'moonSite') {
    if (flight.missionTime !== injectionTime + transferTime) return false;
  }
  if (homebound) return true;
  const atMoon = CAPACITY - plan.cost;
  if (coast || stage === 'moonCapture') return plan.affordable && flight.propellant === atMoon + plan.capture;
  if (stage === 'moonSite') return flight.propellant === atMoon;
  if (stage === 'moonOrbit') return true;
  const site = LUNAR_SITES[flight.lunarSite];
  return site && Math.abs(flight.propellant - (atMoon - site.burn - (FUEL - flight.fuel))) < 1e-7;
}

function safeLanding(flight) {
  const { stage, fuel, lunarSite, propellant } = flight;
  const site = LUNAR_SITES[lunarSite];
  const reserve = MIN_LUNAR - LUNAR_SITES[0].burn - FUEL;
  if (fuel < 0 || fuel > FUEL || propellant < reserve + fuel - 1e-7 ||
      flight.boostBurn !== 0 || flight.climb !== 0 || flight.climbTime !== 0) return false;
  if (stage === 'lunar') {
    return matches(flight, { ...lunarFlight(), ...site.approach, goal: 'Landed', descending: false });
  }
  const { offset, sink, drift } = cargoMetrics(flight);
  if (!flight.descending || flight.altitude !== 0 || offset > PAD.offset + 1e-10 ||
      sink > PAD.sink + 1e-10 || drift > PAD.drift + 1e-10 || flight.roverSpeed !== 0) return false;
  if (stage === 'moonLanded') return true;
  if (stage === 'roverOut') return flight.deployedAt === flight.elapsed &&
    flight.roverX === flight.x && flight.roverY === flight.y + 5.6;
  if (stage === 'roverBack') return flight.installedAt === flight.elapsed &&
    Math.hypot(flight.roverX - site.x, flight.roverY - site.y) <= SURVEY_RADIUS;
  return roverTarget(flight).inside;
}

/** Validate the flat snapshot against the fields and reserves for this handoff. */
function safe(flight) {
  const { stage, elapsed, missionTime, propellant, condition, gateIndex, lunarSite } = flight;
  if (!STAGES.includes(stage)) return false;
  const reached = name => STAGES.indexOf(stage) >= STAGES.indexOf(name);
  const homebound = reached('earthNode');
  const shape = initial();
  if (reached('moonNode')) Object.assign(shape, transferFields(homebound));
  if (reached('moonSite')) Object.assign(shape, lunarOrbitFields());
  if (reached('lunar')) Object.assign(shape, lunarFlight());
  if (stage === 'entry') Object.assign(shape, returnFlight());
  if (Object.keys(flight).length !== Object.keys(shape).length ||
      !Object.entries(shape).every(([key, sample]) => typeof sample === 'number'
        ? Number.isFinite(flight[key]) && Math.abs(flight[key]) < 1e12
        : typeof flight[key] === typeof sample)) return false;
  if (stage === 'runway') return matches(flight, shape);
  if (flight.odyssey !== true || flight.goal !== 'Landed' || flight.result !== null ||
      condition <= 0 || condition > 100 || propellant < 0 || propellant > CAPACITY ||
      flight.orbitTime <= 0 || elapsed < flight.orbitTime || missionTime <= 0 ||
      flight.kit !== (reached('moonNode') && !reached('roverBack'))) return false;
  if (stage === 'orbit') {
    // The usual approach takes 30 m/s. Leave room for steering and braking.
    return propellant >= 50 && gateIndex === 0 && flight.range === RUNWAY.start.range &&
      flight.altitude >= ORBIT_ALTITUDE && flight.speed >= ORBIT_SPEED &&
      matches(flight, { x: shape.x, y: shape.y, closing: 0, vx: 0, vy: 0 });
  }
  if (gateIndex !== RUNWAY.gates.length || flight.range !== 0 || flight.closing !== 0) return false;
  if (!reached('lunar') && (flight.vx !== 0 || flight.vy !== 0 ||
      overLimit(Math.hypot(flight.x, flight.y), LIMITS.offset))) return false;
  if (stage === 'service') return propellant > 0;
  if (flight.homebound !== homebound || !safeTransfer(flight, homebound)) return false;
  if (stage === 'moonNode') return propellant === CAPACITY;
  if (!reached('moonSite')) return true;
  if ((lunarSite !== 0 && lunarSite !== 1) || flight.stationInstalled !== reached('roverBack') ||
      flight.lunarOrbitReached !== homebound) return false;
  if (stage === 'moonSite') return matches(flight, lunarOrbitFields()) && propellant >= MIN_LUNAR;
  if (flight.stationInstalled) {
    const site = LUNAR_SITES[lunarSite];
    if (Math.hypot(flight.stationX - site.x, flight.stationY - site.y) > SURVEY_RADIUS ||
        flight.installedAt < flight.deployedAt || flight.installedAt > elapsed) return false;
  }
  if (!reached('moonOrbit')) return safeLanding(flight);
  if (stage === 'moonOrbit') return flight.altitude === 100000 && propellant >= MIN_INBOUND + CIRCULARIZE - 1e-7;
  if (stage === 'earthNode') return propellant >= MIN_INBOUND;
  if (stage !== 'entry') return true;
  if (!inEntryCorridor(flight.entryBurn)) return false;
  const entry = { orbitTime: flight.orbitTime, entryBurn: flight.entryBurn };
  earthEntry(entry);
  return matches(flight, entry);
}

/** One official save slot. Pilot practice and recorder playback cannot write it. */
export function odyssey(storage = () => globalThis.localStorage) {
  let active, checkpoint = null, saved = false, status = 'new';
  try {
    const data = JSON.parse(storage().getItem(KEY));
    if (data?.version === VERSION) {
      if (data.status === 'complete') status = 'complete';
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

  function save(flight) {
    if (flight.result) {
      if (flight.stage !== 'rollout' || flight.result !== flight.goal || flight.speed !== 0) return;
      checkpoint = null;
      status = 'complete';
    } else {
      if (!safe(flight)) return;
      checkpoint = Object.freeze({ ...flight });
      status = 'active';
    }
    try {
      const data = { version: VERSION, status };
      // The immutable gates always come from the mission, never from storage.
      if (checkpoint) data.flight = { ...checkpoint, gates: undefined };
      storage().setItem(KEY, JSON.stringify(data));
      saved = true;
    } catch { saved = false; }
  }

  function resume() {
    if (!checkpoint) return null;
    const flight = { ...checkpoint };
    active = flight;
    const input = flightInput(flight, () => {
      if (flight === active) save(flight);
    });
    return { flight, input };
  }

  return {
    start() { save(initial()); return resume(); },
    resume,
    get checkpoint() { return checkpoint; },
    get status() { return status; },
    get saved() { return saved; },
  };
}
