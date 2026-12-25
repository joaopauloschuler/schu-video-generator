import { docked, journey, journeyFlight, matches, safeEntry, validSnapshot } from './journey.mjs';
import { MARS_DOCK } from './odyssey-flight.mjs';
import { returnFlight } from './return.mjs';
import { MARS_TRANSFER_CAPACITY, marsTransferFields, safeMarsTransfer } from './mars-transfer.mjs';
import {
  SITE, descentFuel, marsEntryFields, marsLanding, marsLaunchFields, safeMarsDescent, safeMarsOrbit,
} from './mars-flight.mjs';
import {
  DRONE_STAGES, SCAN_TIME, marsDroneFields, marsDroning, safeDroneCheckpoint, sampleAboard,
} from './mars-drone.mjs';

const KEY = 'schu-space-simulator/mars';
// Keep the last safe handoff during the parachute ride, ascent and final glide.
const STAGES = [
  'runway', 'orbit', 'service', 'marsNode', 'marsCoast', 'marsTrim', 'marsFinal', 'marsApproach',
  'marsEntry', 'marsDescent', ...DRONE_STAGES, 'marsLift', 'marsOrbit', 'marsDock',
  'homeNode', 'homeCoast', 'homeTrim', 'homeFinal', 'homeApproach', 'entry',
];

const initial = () => ({ ...journeyFlight(), destination: 'mars' });

function safeSurface(flight) {
  const { offset, sink, drift } = marsLanding(flight);
  if (!flight.marsLanded || flight.altitude !== 0 || flight.throttle !== 0 ||
      offset > SITE.offset || sink > SITE.sink || drift > SITE.drift || descentFuel(flight) < -1e-8) return false;
  if (marsDroning(flight)) return safeDroneCheckpoint(flight);
  return matches(flight, marsLaunchFields());
}

function delivered(flight) {
  if (!flight.marsOrbitReached && Math.hypot(flight.droneX - flight.x, flight.droneY - flight.y) > 1e-8) return false;
  return sampleAboard(flight) && !flight.droneLanding && !flight.drilling && !flight.drillLocked &&
    flight.drillHeat === 0 && flight.droneScan === SCAN_TIME && flight.droneVx === 0 && flight.droneVy === 0 &&
    Math.hypot(flight.droneX, flight.droneY) <= SITE.offset;
}

function safe(flight) {
  const { stage } = flight;
  if (!STAGES.includes(stage)) return false;
  const reached = name => STAGES.indexOf(stage) >= STAGES.indexOf(name);
  const homebound = reached('homeNode');
  const shape = initial();
  if (reached('marsNode')) Object.assign(shape, marsTransferFields(homebound));
  if (reached('marsEntry')) Object.assign(shape, marsEntryFields());
  if (reached('droneOut')) Object.assign(shape, marsDroneFields(flight));
  if (reached('marsLift')) Object.assign(shape, marsLaunchFields());
  if (homebound) shape.homeFuel = 0;
  if (stage === 'entry') Object.assign(shape, returnFlight());
  if (!validSnapshot(flight, shape, MARS_TRANSFER_CAPACITY) ||
      flight.kit !== (reached('marsNode') && !reached('droneOut'))) return false;
  if (!reached('marsNode')) return true;
  if (flight.homebound !== homebound || !safeMarsTransfer(flight)) return false;
  if (!reached('marsEntry')) return docked(flight);
  if (stage !== 'marsDock' && (flight.range !== 0 || flight.closing !== 0)) return false;
  const entry = marsEntryFields(flight.entryPass);
  if (stage === 'marsEntry') return matches(flight, entry);
  if (!flight.entryStarted || flight.chuteTime <= 0 || flight.bank !== 0 || flight.heat !== 0 ||
      flight.landerFuel > entry.landerFuel || ![40, 45, 50].includes(flight.entryPass)) return false;
  if (stage === 'marsDescent') return safeMarsDescent(flight);
  if (!flight.descending || flight.ax !== 0 || flight.ay !== 0) return false;
  if (reached('marsLift') && (!delivered(flight) || flight.marsOrbitReached !== reached('marsDock'))) return false;
  if (!reached('marsOrbit')) return safeSurface(flight);
  if (!safeMarsOrbit(flight)) return false;
  if (stage === 'marsOrbit') return Math.hypot(flight.x, flight.y) <= SITE.offset && flight.vx === 0 && flight.vy === 0;
  if (stage === 'marsDock') return matches(flight, MARS_DOCK);
  return docked(flight) && (stage !== 'entry' || safeEntry(flight));
}

/** Mars Sample Return has its own official save, separate from the lunar Odyssey. */
export function marsJourney(storage) {
  return journey(KEY, initial, safe, storage);
}
