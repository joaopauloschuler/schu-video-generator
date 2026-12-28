import { docked, journey, journeyFlight, matches, safeEntry, validSnapshot } from './journey.mjs';
import { LIMITS } from './flight.mjs';
import { EUROPA_DOCK, LAUNCH_BUDGET, dockingWear } from './odyssey-flight.mjs';
import { returnFlight } from './return.mjs';
import { EUROPA_TRANSFER_CAPACITY, europaTransferFields, europaTransferring, safeEuropaTransfer } from './europa-transfer.mjs';
import { europaDescentFields, europaOnIce, safeEuropaIce } from './europa-ice.mjs';
import { europaDiving, europaSubFields, safeEuropaSub } from './europa-sub.mjs';

const KEY = 'schu-space-simulator/europa';
const maxDockWear = dockingWear(LIMITS.closing, LIMITS.drift);
const initial = () => ({ ...journeyFlight(), destination: 'europa' });

/** Rebuild the expected fields at each handoff. The return keeps the full
 * outbound history, including the bore, sonar pings and recovered vial. */
function safe(flight) {
  const { stage } = flight;
  const shape = initial();
  if (!Number.isInteger(flight.condition)) return false;
  if (['runway', 'orbit', 'service'].includes(stage)) {
    const wear = stage === 'service' ? maxDockWear : 0;
    return !flight.kit && flight.condition >= shape.condition - wear && validSnapshot(flight, shape, LAUNCH_BUDGET);
  }
  const entry = stage === 'entry';
  const approach = stage === EUROPA_DOCK.stage;
  const local = europaOnIce(flight) || europaDiving(flight) || approach;
  if (stage === 'europaClimb' || !(local || entry || europaTransferring(flight))) return false;
  const visited = local || flight.homebound;
  const deployed = visited && stage !== 'europaDescent' && stage !== 'europaLanded';
  const launchedSub = deployed && stage !== 'iceMelt';
  Object.assign(shape, europaTransferFields(false));
  if (visited) Object.assign(shape, europaDescentFields());
  if (launchedSub) Object.assign(shape, europaSubFields(shape));
  if (entry) Object.assign(shape, returnFlight());
  if (!validSnapshot(flight, shape, EUROPA_TRANSFER_CAPACITY) || flight.kit !== !deployed ||
      !safeEuropaTransfer(flight, { maxDockWear })) return false;
  if (visited && !safeEuropaIce(flight)) return false;
  if (launchedSub && !safeEuropaSub(flight)) return false;
  if (approach) return matches(flight, EUROPA_DOCK);
  if (local) return flight.range === 0 && flight.closing === 0;
  return docked(flight) && (!entry || safeEntry(flight));
}

/** Europa — Beneath the Ice has its own persistent checkpoint. */
export function europaJourney(storage) {
  return journey(KEY, initial, safe, storage);
}
