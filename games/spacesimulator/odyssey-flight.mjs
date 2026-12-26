import { departing, flyDeparture } from './departure.mjs';
import { enterAtmosphere, flyReturn, returnFlight, returning } from './return.mjs';
import { flyTransfer, transferFields, transferring } from './odyssey-transfer.mjs';
import { MIN_LUNAR, flyLunarVisit, lunarOrbitFields, lunarVisit } from './odyssey-lunar.mjs';
import { MARS_TRANSFER_CAPACITY, flyMarsTransfer, marsTransferFields, marsTransferPlan, marsTransferring } from './mars-transfer.mjs';
import { flyMarsFlight, marsEntryFields, marsFlying, marsLaunchFields } from './mars-flight.mjs';
import { flyMarsDrone, marsDroneFields, marsDroning, sampleAboard } from './mars-drone.mjs';
import { EUROPA_TRANSFER_CAPACITY, europaTransferFields, europaTransferring, flyEuropaTransfer } from './europa-transfer.mjs';
import { europaDescentFields, europaOnIce, europaWinchFields, flyEuropaIce } from './europa-ice.mjs';
import { europaDiving, europaSubFields, flyEuropaSub, subVialDelivered } from './europa-sub.mjs';
import { TITAN_TRANSFER_CAPACITY, flyTitanTransfer, titanTransferFields, titanTransferring } from './titan-transfer.mjs';
import { flyTitanFlight, titanFlightFields, titanFlying, titanSailFields } from './titan-flight.mjs';
import { flyTitanSub, safeTitanSub, titanDiving, titanSubFields } from './titan-sub.mjs';
import { flyProximaTransfer, proximaTransferFields, proximaTransferring } from './proxima-transfer.mjs';
import { flyProximaSurface, proximaSurface, proximaSurfaceFields } from './proxima-surface.mjs';

// The launch budget includes expendable boosters. At Kestrel only the
// remaining vehicle's tanks can be refilled. Both budgets are delta-v in m/s.
export const LAUNCH_BUDGET = 11000;
export const CAPACITY = 8600;
const APPROACH = { x: 3, y: -1.5, range: 20, closing: 0, vx: 0, vy: 0 };
export const MARS_DOCK = { stage: 'marsDock', ...APPROACH };
export const EUROPA_DOCK = { stage: 'europaDock', ...APPROACH };
export const landerDocking = ({ stage }) => stage === MARS_DOCK.stage || stage === EUROPA_DOCK.stage;

export function journeyCapacity({ destination }) {
  if (destination === 'titan') return TITAN_TRANSFER_CAPACITY;
  if (destination === 'europa') return EUROPA_TRANSFER_CAPACITY;
  return destination === 'mars' ? MARS_TRANSFER_CAPACITY : CAPACITY;
}

export function returnedSample(flight) {
  if (flight.destination === 'titan') {
    return flight.titanFree === false && flight.titanRecovered === true && flight.homebound === true &&
      flight.titanEvidence === true && flight.subDocked === true && safeTitanSub({ ...flight, result: null });
  }
  if (flight.destination === 'mars') return sampleAboard(flight);
  if (flight.destination !== 'europa') return true;
  return subVialDelivered(flight) && flight.vialAttached === true && flight.vialRecovered === true &&
    flight.breakthrough === true && flight.iceDepth === 0 && flight.europaOrbitReached === true && flight.homebound === true;
}

export function dockingWear(closing, drift) {
  return Math.round(12 * Math.max(0, closing - 0.2) + 20 * drift);
}

function dock(flight) {
  flight.condition -= dockingWear(flight.closing, Math.hypot(flight.vx, flight.vy));
  Object.assign(flight, { result: null, closing: 0, vx: 0, vy: 0 });
  if (flight.stage === 'europaDock') {
    Object.assign(flight, europaTransferFields(true));
  } else if (flight.stage === 'marsDock') {
    Object.assign(flight, marsTransferFields(true), { homeFuel: flight.propellant });
  } else flight.stage = 'service';
}

function service(flight, { forward, brake }, dt) {
  const capacity = journeyCapacity(flight);
  flight.elapsed += dt;
  flight.missionTime += dt;
  if (forward > 0) {
    flight.propellant = Math.min(capacity, flight.propellant + capacity / 4 * dt);
    flight.kit = flight.propellant === capacity;
  }
  if (flight.kit && brake) {
    if (flight.destination === 'proxima') Object.assign(flight, proximaTransferFields());
    else if (flight.destination === 'titan') Object.assign(flight, titanTransferFields(false));
    else if (flight.destination === 'europa') Object.assign(flight, europaTransferFields(false));
    else if (flight.destination === 'mars') Object.assign(flight, marsTransferFields(false));
    else Object.assign(flight, transferFields(false, MIN_LUNAR));
  }
}

/** The Earth transfer ends at the entry interface. No second departure from Kestrel. */
export function earthEntry(flight) {
  Object.assign(flight, returnFlight(), {
    orbitTime: flight.orbitTime, burn: flight.entryBurn, vx: 0, vy: 0,
  });
  enterAtmosphere(flight);
}

/** Advance one continuous journey. Earth returns end at rollout. Proxima stays open. */
export function flyOdyssey(flight, controls, dt, approach, onGate) {
  if (departing(flight)) {
    flyDeparture(flight, controls, dt);
  } else if (flight.stage === 'orbit' || landerDocking(flight)) {
    approach(flight, controls, dt, onGate);
    if (flight.result === 'Docked') dock(flight);
  } else if (flight.stage === 'service') {
    service(flight, controls, dt);
  } else if (proximaTransferring(flight)) {
    if (flyProximaTransfer(flight, controls, dt) === 'arrival') Object.assign(flight, proximaSurfaceFields(flight));
  } else if (proximaSurface(flight)) {
    if (flyProximaSurface(flight, controls, dt) === 'settled') flight.kit = false;
  } else if (titanTransferring(flight)) {
    const event = flyTitanTransfer(flight, controls, dt);
    if (event === 'deploy') Object.assign(flight, titanFlightFields(flight), { kit: false });
    if (event === 'entry') earthEntry(flight);
  } else if (titanFlying(flight)) {
    const event = flyTitanFlight(flight, controls, dt);
    if (event === 'dive') Object.assign(flight, titanSubFields(flight));
    if (event === 'pickup') Object.assign(flight, titanTransferFields(true));
  } else if (titanDiving(flight)) {
    const event = flyTitanSub(flight, controls, dt);
    if (event === 'delivered' || event === 'surfaced') Object.assign(flight, titanSailFields(flight, event === 'delivered'));
  } else if (europaTransferring(flight)) {
    const event = flyEuropaTransfer(flight, controls, dt);
    if (event === 'captured') Object.assign(flight, europaDescentFields());
    if (event === 'entry') earthEntry(flight);
  } else if (europaOnIce(flight)) {
    const event = flyEuropaIce(flight, controls, dt);
    if (flight.stage === 'iceMelt') flight.kit = false;
    if (event === 'dive') Object.assign(flight, europaSubFields(flight));
    if (event === 'rendezvous') Object.assign(flight, EUROPA_DOCK);
  } else if (europaDiving(flight)) {
    if (flyEuropaSub(flight, controls, dt) === 'delivered') Object.assign(flight, europaWinchFields());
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
    if (flight.result === 'Landed' && !returnedSample(flight)) flight.result = 'Sample missing';
  }
  if (flight.condition <= 0) {
    flight.condition = 0;
    flight.result = 'Vehicle damaged';
  } else if (flight.propellant <= 0 && !flight.homebound && !flight.titanFree) {
    flight.propellant = 0;
    flight.result = 'Propellant depleted';
  }
}
