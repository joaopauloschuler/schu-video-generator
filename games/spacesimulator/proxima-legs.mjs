import { ODYSSEY_LEGS, SERVICE_LABELS, odysseyLeg } from './odyssey-guidance.mjs';
import { proximaTransferTap, proximaTransferring } from './proxima-transfer.mjs';
import { proximaTransferLabels } from './proxima-transfer-guidance.mjs';
import { proximaSurface, proximaSurfaceTap } from './proxima-surface.mjs';
import { proximaSurfaceLabels } from './proxima-surface-guidance.mjs';
import { PROXIMA_BUILD, PROXIMA_SITES } from './proxima-world.mjs';

export const PROXIMA_LEGS = [
  ODYSSEY_LEGS[0],
  ODYSSEY_LEGS[1],
  ['Dock three modules in orbit', { proximaDrive: 'Propulsion', proximaHab: 'Habitat', proximaLab: 'Research lab' }],
  ['Ride the laser to 0.8 c', { proximaSail: 'Light sail', proximaBeam: 'Laser boost' }],
  ['Deflect dust and repair the ship', { proximaCruise: 'Dust shield', proximaEva: 'Coolant leak', proximaReturn: 'Airlock' }],
  ['Brake at Proxima Centauri', { proximaCoast: 'Outer dust belt', proximaBrake: 'Fusion brake' }],
  ['Land on Proxima b', { proximaDescent: 'Dusk descent' }],
  ['Build an outpost and runway', { proximaRover: 'Rover', proximaRadio: 'Earth signal',
    proximaStrip: 'Runway 18', proximaFlight: 'Survey flight' }],
];

/** A paved runway marks all legs done. Subsequent surveys keep the same save slot. */
export function proximaLeg(stage, f) {
  const leg = odysseyLeg(stage, PROXIMA_LEGS);
  if (f?.base !== PROXIMA_BUILD.length) return leg;
  const name = stage === 'proximaFlight' ? leg.name + ' ' + (f.landings + 1) : leg.name;
  return { index: PROXIMA_LEGS.length, name, title: 'Explore · ' + name };
}

/** Same-stage chapters keep the fieldwork visible in the recorder. */
export function proximaChapter(f, previous) {
  if (f.base !== previous.base) return f.base === PROXIMA_BUILD.length ? 'Airfield open' : PROXIMA_BUILD[f.base - 1].name;
  if (f.reports !== previous.reports) return 'Field report ' + f.reports;
  if (f.samples !== previous.samples) return PROXIMA_SITES.find(site => (f.samples ^ previous.samples) & site.bit)?.name;
}

export const proximaTap = (f, code) => proximaTransferTap(f, code) || proximaSurfaceTap(f, code);

export function proximaLabels(f) {
  if (f.stage === 'service') return SERVICE_LABELS;
  if (f.stage === 'proximaBrake' && f.brakeRange) return { Space: 'Resume' };
  if (proximaTransferring(f)) return proximaTransferLabels(f);
  if (proximaSurface(f)) return proximaSurfaceLabels(f);
  return null;
}
