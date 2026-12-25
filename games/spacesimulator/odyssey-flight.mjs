import { departing, flyDeparture } from './departure.mjs';
import { enterAtmosphere, flyReturn, returnFlight, returning } from './return.mjs';
import { flyTransfer, transferFields, transferring } from './odyssey-transfer.mjs';
import { MIN_LUNAR, flyLunarVisit, lunarOrbitFields, lunarVisit } from './odyssey-lunar.mjs';

// The launch budget includes expendable boosters. At Kestrel only the
// remaining vehicle's tanks can be refilled. Both budgets are delta-v in m/s.
export const LAUNCH_BUDGET = 11000;
export const CAPACITY = 8600;
const SERVICE_RATE = CAPACITY / 4;

function dock(flight) {
  const wear = 12 * Math.max(0, flight.closing - 0.2) + 20 * Math.hypot(flight.vx, flight.vy);
  flight.condition -= Math.round(wear);
  Object.assign(flight, { result: null, stage: 'service', closing: 0, vx: 0, vy: 0 });
}

function service(flight, { forward, brake }, dt) {
  flight.elapsed += dt;
  flight.missionTime += dt;
  if (forward > 0) {
    flight.propellant = Math.min(CAPACITY, flight.propellant + SERVICE_RATE * dt);
    flight.kit = flight.propellant === CAPACITY;
  }
  if (flight.kit && brake) Object.assign(flight, transferFields(false, MIN_LUNAR));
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
  } else if (flight.stage === 'orbit') {
    approach(flight, controls, dt, onGate);
    if (flight.result === 'Docked') dock(flight);
  } else if (flight.stage === 'service') {
    service(flight, controls, dt);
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
  }
  if (flight.condition <= 0) {
    flight.condition = 0;
    flight.result = 'Vehicle damaged';
  } else if (flight.propellant <= 0 && !flight.homebound) {
    flight.propellant = 0;
    flight.result = 'Propellant depleted';
  }
}
