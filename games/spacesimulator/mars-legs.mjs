import { ODYSSEY_LEGS, SERVICE_LABELS, odysseyLeg } from './odyssey-guidance.mjs';
import { marsTransferring } from './mars-transfer.mjs';
import { marsTransferLabels } from './mars-transfer-guidance.mjs';
import { marsFlying } from './mars-flight.mjs';
import { marsFlightLabels } from './mars-flight-guidance.mjs';
import { marsDroning } from './mars-drone.mjs';
import { marsDroneLabels } from './mars-drone-guidance.mjs';

export const MARS_LEGS = [
  ODYSSEY_LEGS[0],
  ODYSSEY_LEGS[1],
  ['Transfer to Mars', { marsNode: 'Mars transfer', marsCoast: 'Coast to Mars', marsTrim: 'Mars correction',
    marsFinal: 'Final coast to Mars', marsApproach: 'Mars approach' }],
  ['Land on the lakebed', { marsEntry: 'Mars entry', marsChute: 'Parachute', marsDescent: 'Powered descent' }],
  ['Collect a clay core', { droneOut: 'Drone survey', droneLand: 'Drone landing', droneDrill: 'Core drilling',
    droneBack: 'Drone return' }],
  ['Return to the orbiter', { marsLift: 'Mars launch', marsClimb: 'Guided climb', marsOrbit: 'Mars orbit',
    marsDock: 'Orbiter docking' }],
  ['Transfer to Earth', { homeNode: 'Earth transfer', homeCoast: 'Coast to Earth', homeTrim: 'Earth correction',
    homeFinal: 'Final coast to Earth', homeApproach: 'Earth approach' }],
  ODYSSEY_LEGS.at(-1),
];

export const marsLeg = stage => odysseyLeg(stage, MARS_LEGS);

/** Mars-specific commands. The runway, docking and Earth return use standard controls. */
export function marsLabels(flight) {
  if (flight.stage === 'service') return SERVICE_LABELS;
  if (marsTransferring(flight)) return marsTransferLabels(flight);
  if (marsFlying(flight)) {
    if (flight.stage === 'marsChute' || flight.stage === 'marsClimb') return { Space: 'Resume' };
    return marsFlightLabels(flight);
  }
  if (marsDroning(flight)) return marsDroneLabels(flight);
  return null;
}
