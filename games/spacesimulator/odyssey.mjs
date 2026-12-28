import { docked, journey, journeyFlight, matches, safeEntry, validSnapshot } from './journey.mjs';
import { FUEL, PAD, cargoMetrics, lunarFlight } from './lunar.mjs';
import { returnFlight } from './return.mjs';
import { CAPACITY, LAUNCH_BUDGET } from './odyssey-flight.mjs';
import { MIN_INBOUND, transferFields, transferPlan } from './odyssey-transfer.mjs';
import { CIRCULARIZE, LUNAR_SITES, MIN_LUNAR, SURVEY_RADIUS, lunarOrbitFields, roverTarget } from './odyssey-lunar.mjs';

export { CAPACITY, LAUNCH_BUDGET };
const KEY = 'schu-space-simulator/odyssey';
// Save only the handoff to each controllable leg. A bad approach, failed
// launch or overspeed glide must never replace a recoverable checkpoint.
const STAGES = [
  'runway', 'orbit', 'service', 'moonNode', 'moonCoast', 'moonCapture', 'moonSite', 'lunar',
  'moonLanded', 'roverOut', 'roverBack', 'moonLift', 'moonOrbit', 'earthNode', 'earthCoast',
  'earthApproach', 'entry',
];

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
  const { stage, elapsed, propellant, lunarSite } = flight;
  if (!STAGES.includes(stage)) return false;
  const reached = name => STAGES.indexOf(stage) >= STAGES.indexOf(name);
  const homebound = reached('earthNode');
  const shape = journeyFlight();
  if (reached('moonNode')) Object.assign(shape, transferFields(homebound));
  if (reached('moonSite')) Object.assign(shape, lunarOrbitFields());
  if (reached('lunar')) Object.assign(shape, lunarFlight());
  if (stage === 'entry') Object.assign(shape, returnFlight());
  if (!validSnapshot(flight, shape, CAPACITY) ||
      flight.kit !== (reached('moonNode') && !reached('roverBack'))) return false;
  if (!reached('moonNode')) return true;
  if (flight.range !== 0 || flight.closing !== 0 || (!reached('lunar') && !docked(flight))) return false;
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
  return stage !== 'entry' || safeEntry(flight);
}

/** Earth–Moon Odyssey, with its original version 1 save slot. */
export function odyssey(storage) {
  return journey(KEY, journeyFlight, safe, storage);
}
