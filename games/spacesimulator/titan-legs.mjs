import { ODYSSEY_LEGS, SERVICE_LABELS, odysseyLeg } from './odyssey-guidance.mjs';
import { titanTransferTap, titanTransferring } from './titan-transfer.mjs';
import { titanTransferLabels } from './titan-transfer-guidance.mjs';
import { titanFlightTap, titanFlying } from './titan-flight.mjs';
import { titanFlightLabels } from './titan-flight-guidance.mjs';
import { titanDiving, titanSubTap } from './titan-sub.mjs';
import { titanSubLabels } from './titan-sub-guidance.mjs';

// The sortie can alternate between all three vehicles any number of times.
const sortie = { titanFlight: 'Floatplane', titanSail: 'Sailing', titanDive: 'Sub dive' };
export const TITAN_LEGS = [
  ODYSSEY_LEGS[0],
  ODYSSEY_LEGS[1],
  ['Cross Saturn’s rings', { saturnBurn: 'Saturn transfer', saturnCoast: 'Coast to Saturn', cassiniPass: 'Cassini Division' }],
  ['Descend through the haze', { titanCoast: 'Coast to Titan', titanShield: 'Titan entry', titanCanopy: 'Parachute descent' }],
  ['Survey Kraken Mare and deliver a sonar profile', sortie],
  ['Launch and fly past Titan', { titanLaunch: 'Carrier launch', titanClimb: 'Climb to orbit', titanBoost: 'Titan flyby' }],
  ['Return to Earth', { titanHome: 'Coast to Earth', titanEarth: 'Earth approach' }],
  ODYSSEY_LEGS.at(-1),
];

export function titanLeg(stage, flight) {
  const leg = odysseyLeg(stage, TITAN_LEGS);
  if (!flight || !Object.hasOwn(sortie, stage)) return leg;
  const { titanLandings, titanDives, titanEvidence, titanFree } = flight;
  const visit = stage === 'titanDive' ? titanDives : stage === 'titanFlight' ? titanLandings + 1 : titanLandings;
  const name = !titanFree && titanEvidence && stage === 'titanFlight' ? 'Carrier rendezvous' :
    leg.name + (visit > 1 ? ' ' + visit : '');
  return { index: leg.index, name, title: (titanFree ? 'Explore' : (leg.index + 1) + '/' + TITAN_LEGS.length) + ' · ' + name };
}

export const titanTap = (f, code) => titanTransferTap(f, code) || titanFlightTap(f, code) || titanSubTap(f, code);

export function titanLabels(f) {
  if (f.stage === 'service') return SERVICE_LABELS;
  if (titanTransferring(f)) return titanTransferLabels(f);
  if (titanFlying(f)) return titanFlightLabels(f);
  if (titanDiving(f)) return titanSubLabels(f);
  return null;
}
