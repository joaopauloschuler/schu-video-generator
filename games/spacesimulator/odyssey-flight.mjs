import { departing, flyDeparture } from './departure.mjs';
import { enterAtmosphere, flyReturn, returnFlight, returning } from './return.mjs';
import { flyTransfer, transferFields, transferring } from './odyssey-transfer.mjs';
import { MIN_LUNAR, flyLunarVisit, lunarOrbitFields, lunarVisit } from './odyssey-lunar.mjs';
import { MARS_TRANSFER_CAPACITY, flyMarsTransfer, marsTransferFields, marsTransferPlan, marsTransferring } from './mars-transfer.mjs';
import { flyMarsFlight, marsEntryFields, marsFlying, marsLaunchFields } from './mars-flight.mjs';
import { flyMarsDrone, marsDroneFields, marsDroning, sampleAboard } from './mars-drone.mjs';

// The launch budget includes expendable boosters. At Kestrel only the
// remaining vehicle's tanks can be refilled. Both budgets are delta-v in m/s.
export const LAUNCH_BUDGET = 11000;
export const CAPACITY = 8600;
export const MARS_DOCK = { stage: 'marsDock', x: 3, y: -1.5, range: 20, closing: 0, vx: 0, vy: 0 };

function dock(flight) {
  const wear = 12 * Math.max(0, flight.closing - 0.2) + 20 * Math.hypot(flight.vx, flight.vy);
  flight.condition -= Math.round(wear);
  Object.assign(flight, { result: null, closing: 0, vx: 0, vy: 0 });
  if (flight.stage === 'marsDock') {
    Object.assign(flight, marsTransferFields(true), { homeFuel: flight.propellant });
  } else flight.stage = 'service';
}

function service(flight, { forward, brake }, dt) {
  const mars = flight.destination === 'mars';
  const capacity = mars ? MARS_TRANSFER_CAPACITY : CAPACITY;
  flight.elapsed += dt;
  flight.missionTime += dt;
  if (forward > 0) {
    flight.propellant = Math.min(capacity, flight.propellant + capacity / 4 * dt);
    flight.kit = flight.propellant === capacity;
  }
  if (flight.kit && brake) {
    Object.assign(flight, mars ? marsTransferFields(false) : transferFields(false, MIN_LUNAR));
  }
}

/** The Earth transfer ends at the entry interface. No second departure from Kestrel. */
export function earthEntry(flight) {
  Object.assign(flight, returnFlight(), {
    orbitTime: flight.orbitTime, burn: flight.entryBurn, vx: 0, vy: 0,
  });
  enterAtmosphere(flight);
}

/** Advance one continuous journey. Only the stopped rollout completes its goal. */
export function flyOdyssey(flight, controls, dt, approach, onGate) {
  if (departing(flight)) {
    flyDeparture(flight, controls, dt);
  } else if (flight.stage === 'orbit' || flight.stage === 'marsDock') {
    approach(flight, controls, dt, onGate);
    if (flight.result === 'Docked') dock(flight);
  } else if (flight.stage === 'service') {
    service(flight, controls, dt);
  } else if (marsTransferring(flight)) {
    const event = flyMarsTransfer(flight, controls, dt);
    if (event === 'mars') Object.assign(flight, marsEntryFields(marsTransferPlan(flight).periapsis));
    if (event === 'entry') earthEntry(flight);
  } else if (marsFlying(flight)) {
    const event = flyMarsFlight(flight, controls, dt);
    if (event === 'landed') Object.assign(flight, marsDroneFields(flight), { kit: false });
    if (event === 'rendezvous') Object.assign(flight, MARS_DOCK);
  } else if (marsDroning(flight)) {
    if (flyMarsDrone(flight, controls, dt) === 'delivered') Object.assign(flight, marsLaunchFields());
  } else if (transferring(flight)) {
    const event = flyTransfer(flight, controls, dt);
    if (event === 'captured') Object.assign(flight, lunarOrbitFields());
    if (event === 'entry') earthEntry(flight);
  } else if (lunarVisit(flight)) {
    if (flyLunarVisit(flight, controls, dt) === 'ascent') Object.assign(flight, transferFields(true));
  } else if (returning(flight)) {
    const before = flight.stage;
    flyReturn(flight, controls, dt);
    if (before === 'glide' && flight.stage === 'rollout') {
      flight.condition -= Math.round(3 * Math.max(0, flight.sink - 2) + flight.touchdownBank / 2);
    }
    if (flight.destination === 'mars' && flight.result === 'Landed' && !sampleAboard(flight)) {
      flight.result = 'Sample missing';
    }
  }
  if (flight.condition <= 0) {
    flight.condition = 0;
    flight.result = 'Vehicle damaged';
  } else if (flight.propellant <= 0 && !flight.homebound) {
    flight.propellant = 0;
    flight.result = 'Propellant depleted';
  }
}
