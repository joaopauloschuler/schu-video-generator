import { ODYSSEY_LEGS, SERVICE_LABELS, odysseyLeg } from './odyssey-guidance.mjs';
import { europaTransferTap, europaTransferring } from './europa-transfer.mjs';
import { europaTransferLabels } from './europa-transfer-guidance.mjs';
import { europaIceTap, europaOnIce } from './europa-ice.mjs';
import { europaIceLabels } from './europa-ice-guidance.mjs';
import { europaDiving, europaSubTap } from './europa-sub.mjs';
import { europaSubLabels } from './europa-sub-guidance.mjs';

export const EUROPA_LEGS = [
  ODYSSEY_LEGS[0],
  ODYSSEY_LEGS[1],
  ['Fly past Venus and Earth', { venusAim: 'Venus transfer', venusFlyby: 'Venus flyby',
    earthAim: 'Earth assist', earthFlyby: 'Earth flyby', jupiterCruise: 'Cruise to Jupiter' }],
  ['Brake into Europa orbit', { ganymedeBrake: 'Ganymede braking', approachBelt: 'Radiation belts',
    europaCoast: 'Coast to Europa', europaCapture: 'Europa capture' }],
  ['Land and melt through the ice', { europaDescent: 'Ice descent', europaLanded: 'Ice landing',
    iceMelt: 'Cryobot descent' }],
  ['Sample a hydrothermal vent', { subDive: 'Sub dive', subArm: 'Vent sampling', subBack: 'Sub return' }],
  ['Recover the vial and dock', { iceWinch: 'Vial recovery', europaLift: 'Europa launch',
    europaClimb: 'Guided climb', europaOrbit: 'Europa orbit', europaDock: 'Orbiter docking' }],
  ['Return to Earth', { escapeBelt: 'Escape route', escapeCoast: 'Coast to Ganymede',
    ganymedeBoost: 'Ganymede boost', terraCoast: 'Coast to Earth', terraAim: 'Earth approach' }],
  ODYSSEY_LEGS.at(-1),
];

export const europaLeg = stage => odysseyLeg(stage, EUROPA_LEGS);
export const europaTap = (flight, code) => europaTransferTap(flight) ||
  europaIceTap(flight, code) || europaSubTap(flight, code);

/** Leave the standard launch, docking and runway controls in place. */
export function europaLabels(flight) {
  if (flight.stage === 'service') return SERVICE_LABELS;
  if (flight.stage === 'europaClimb') return { Space: 'Resume' };
  if (europaTransferring(flight)) return europaTransferLabels(flight);
  if (europaOnIce(flight)) return europaIceLabels(flight);
  if (europaDiving(flight)) return europaSubLabels(flight);
  return null;
}
