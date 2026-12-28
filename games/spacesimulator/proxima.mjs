import { LIMITS } from './flight.mjs';
import { docked, journey, journeyFlight, validSnapshot } from './journey.mjs';
import { CAPACITY, LAUNCH_BUDGET, dockingWear } from './odyssey-flight.mjs';
import { proximaTransferFields, proximaTransferring, safeProximaTransfer } from './proxima-transfer.mjs';
import { proximaSurface, proximaSurfaceFields, safeProximaSurface } from './proxima-surface.mjs';

const KEY = 'schu-space-simulator/proxima';
const initial = () => ({ ...journeyFlight(), destination: 'proxima' });
const maxDockWear = dockingWear(LIMITS.closing, LIMITS.drift);

function safe(f) {
  const shape = initial();
  const { stage, condition } = f;
  const wear = stage === 'runway' || stage === 'orbit' ? 0 : maxDockWear;
  if (!Number.isInteger(condition) || condition < 100 - wear) return false;
  if (['runway', 'orbit', 'service'].includes(stage)) {
    return !f.kit && validSnapshot(f, shape, LAUNCH_BUDGET);
  }
  const local = proximaSurface(f);
  if (!local && !proximaTransferring(f)) return false;
  Object.assign(shape, proximaTransferFields());
  if (local) Object.assign(shape, proximaSurfaceFields());
  // The launch tanks stay full after service. Deploy the surface kit on touchdown.
  if (!validSnapshot(f, shape, CAPACITY) || f.propellant !== CAPACITY ||
      f.kit !== (!local || stage === 'proximaDescent') || !safeProximaTransfer(f)) return false;
  return local ? f.range === 0 && f.closing === 0 && safeProximaSurface(f) : docked(f);
}

/** Keep the airfield, samples and reports available for subsequent flights. */
export function proximaJourney(storage) {
  return journey(KEY, initial, safe, storage, { openEnded: true });
}
