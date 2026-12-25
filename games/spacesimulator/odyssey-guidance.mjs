import { CAPACITY } from './odyssey-flight.mjs';
import { LUNAR_SITES, lunarVisit } from './odyssey-lunar.mjs';
import { lunarVisitHelp, lunarVisitInstruments, lunarVisitLabels, lunarVisitReport } from './odyssey-lunar-guidance.mjs';
import { transferring, transferCoast, transferNode } from './odyssey-transfer.mjs';
import { transferHelp, transferInstruments, transferLabels } from './odyssey-transfer-guidance.mjs';

export const ODYSSEY_LEGS = [
  ['Launch into Earth orbit', { runway: 'Runway 36', climb: 'Climb', insertion: 'Orbit insertion' }],
  ['Dock and refuel at Kestrel', { orbit: 'Kestrel approach', docking: 'Port 03', service: 'Service' }],
  ['Transfer to the Moon', { moonNode: 'Moon transfer', moonCoast: 'Coast to Moon', moonCapture: 'Lunar capture' }],
  ['Choose a site and land', { moonSite: 'Landing site', lunar: 'Lunar descent', moonLanded: 'Touchdown' }],
  ['Install the seismic station', { roverOut: 'Rover survey', roverBack: 'Rover return' }],
  ['Launch into lunar orbit', { moonLift: 'Lunar launch', moonClimb: 'Guided climb', moonOrbit: 'Lunar orbit' }],
  ['Transfer to Earth', { earthNode: 'Earth transfer', earthCoast: 'Coast to Earth', earthApproach: 'Earth approach' }],
  ['Land on Runway 36', { entry: 'Reentry', glide: 'Final approach', rollout: 'Rollout' }],
];

export function odysseyLeg(stage, legs = ODYSSEY_LEGS) {
  const index = legs.findIndex(([, stages]) => Object.hasOwn(stages, stage));
  const name = legs[index][1][stage];
  return { index, name, title: `${index + 1}/${legs.length} · ${name}` };
}

export function missionClock(seconds) {
  const days = Math.floor(seconds / 86400);
  const two = n => String(Math.floor(n)).padStart(2, '0');
  return (days ? days + 'd ' : '') + two(seconds / 3600 % 24) + ':' + two(seconds / 60 % 60) + ':' + two(seconds % 60);
}

export const kitStatus = flight => flight.stationInstalled ? 'Kit installed' : flight.kit ? 'Kit aboard' : 'No kit';
export const SERVICE_LABELS = Object.freeze({ KeyE: 'Refuel', Space: 'Depart' });

/** Only replace the standard flight controls where the pilot has a different job. */
export function odysseyLabels(flight) {
  if (flight.stage === 'service') return SERVICE_LABELS;
  if (transferring(flight)) {
    const { KeyA, KeyD, KeyW, KeyS, KeyE, KeyQ, Space } = transferLabels(flight);
    if (transferNode(flight)) return { KeyA, KeyD, KeyW, KeyS, Space };
    return transferCoast(flight) ? { KeyE, KeyQ, Space } : { Space };
  }
  if (flight.stage === 'moonClimb') return { Space: 'Resume' };
  if (lunarVisit(flight)) return lunarVisitLabels(flight);
  return null;
}

export function odysseyInstruments(flight, projection) {
  if (transferring(flight)) return transferInstruments(flight);
  if (lunarVisit(flight)) {
    const cue = lunarVisitInstruments(flight, projection);
    if (flight.stage === 'lunar') cue.metrics[3][0] = 'Descent';
    return cue;
  }
  if (flight.stage !== 'service') return null;
  const { kit, propellant } = flight;
  return {
    message: kit ? 'Seismic kit aboard · Space to depart' : 'Docked · Hold E to refuel and load the kit',
    metrics: [
      ['Port', '03', '', 'Kestrel'],
      ['Tank', Math.floor(100 * propellant / CAPACITY), '%', CAPACITY + ' m/s'],
      ['Kit', kit ? 'Ready' : 'Wait', '', 'Seismic'],
      ['Next', 'Moon', '', kit ? 'Space' : 'Hold E'],
    ],
  };
}

/** Return null for the standard runway, docking and landing instructions. */
export function odysseyDetail(flight) {
  const { result, stage } = flight;
  if (result === 'Propellant depleted') return 'Keep full power through the climb and level at 150 km. At Kestrel, coast between short thrust pulses. Braking also uses fuel.';
  if (result === 'Vehicle damaged') return 'Gentle docking and soft landings protect the hull. Slow the rover below 5 m/s on steep ground.';
  if (result === 'Landed') return 'The seismic station is transmitting from ' + LUNAR_SITES[flight.lunarSite].name + '. Your crew is back on Runway 36.';
  if (result === 'Short of runway') return 'Raise the nose with W to extend your glide. Release Q near 90 m/s.';
  if (stage === 'service') return 'Hold E for up to four seconds to refill the tanks and load the seismic kit. This is your only fuel stop. Press Space to plan the Moon transfer.';
  if (transferNode(flight)) return transferHelp;
  if (transferCoast(flight)) return 'Tap Q for slower time warp or E for faster. Space switches between the map and the ship. Time stops automatically on arrival.';
  if (stage === 'moonCapture') return 'Press Space to brake into lunar orbit. Choose a landing site with A or D.';
  if (stage === 'earthApproach') return 'Press Space to enter the atmosphere. Immediately hold A or D to limit heating until you reach 15 km.';
  if (lunarVisit(flight)) return result ? lunarVisitReport(flight) : lunarVisitHelp(flight);
  if (!result && stage === 'entry') return 'Hold A or D to bank until 15 km. W and S adjust pitch. Space levels the wings and resets trim. At 225 m use Q to slow to 90 m/s.';
  if (!result && stage === 'glide') return 'Use Q to slow to 90 m/s. Tap A or D to line up, then hold W at 12 m to flare. Use Space to brake after touchdown.';
  if (!result && stage === 'rollout') return 'Steer along the centerline with A or D. Hold Space to stop on the runway and finish the Odyssey.';
  return null;
}
