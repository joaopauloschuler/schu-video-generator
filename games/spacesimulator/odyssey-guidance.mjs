import { journeyCapacity, landerDocking } from './odyssey-flight.mjs';
import { LUNAR_SITES, lunarVisit } from './odyssey-lunar.mjs';
import { lunarVisitHelp, lunarVisitInstruments, lunarVisitLabels, lunarVisitReport } from './odyssey-lunar-guidance.mjs';
import { transferring, transferCoast, transferNode } from './odyssey-transfer.mjs';
import { transferHelp, transferInstruments, transferLabels } from './odyssey-transfer-guidance.mjs';
import { marsTransferring } from './mars-transfer.mjs';
import { marsTransferHelp, marsTransferInstruments } from './mars-transfer-guidance.mjs';
import { marsFlying } from './mars-flight.mjs';
import { marsFlightHelp, marsFlightInstruments, marsFlightReport } from './mars-flight-guidance.mjs';
import { CORE_DEPTH, marsDroning, sampleAboard } from './mars-drone.mjs';
import { marsDroneHelp, marsDroneInstruments, marsDroneReport } from './mars-drone-guidance.mjs';
import { europaTransferring } from './europa-transfer.mjs';
import { europaTransferHelp, europaTransferInstruments } from './europa-transfer-guidance.mjs';
import { europaOnIce } from './europa-ice.mjs';
import { europaIceHelp, europaIceInstruments } from './europa-ice-guidance.mjs';
import { europaDiving } from './europa-sub.mjs';
import { europaSubInstruments, europaSubReport } from './europa-sub-guidance.mjs';
import { titanTransferring } from './titan-transfer.mjs';
import { titanTransferHelp, titanTransferInstruments } from './titan-transfer-guidance.mjs';
import { titanFlying } from './titan-flight.mjs';
import { titanFlightHelp, titanFlightInstruments } from './titan-flight-guidance.mjs';
import { titanDiving } from './titan-sub.mjs';
import { titanSubHelp, titanSubInstruments } from './titan-sub-guidance.mjs';
import { titanSiteCount } from './titan-survey.mjs';
import { proximaTransferring } from './proxima-transfer.mjs';
import { proximaTransferHelp, proximaTransferInstruments } from './proxima-transfer-guidance.mjs';
import { proximaSurface } from './proxima-surface.mjs';
import { proximaSurfaceHelp, proximaSurfaceInstruments } from './proxima-surface-guidance.mjs';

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

export function sampleStatus(flight) {
  if (flight.result === 'Sample missing') return 'Core missing';
  if (sampleAboard(flight)) return 'Core aboard';
  if (flight.sampleSealed) return 'Core sealed';
  if (flight.stage === 'droneDrill') return 'Core ' + Math.floor(flight.coreDepth) + ' cm';
  if (marsDroning(flight)) return 'Survey';
  return flight.kit ? 'Drone aboard' : 'No core';
}

export function vialStatus(flight) {
  if (flight.result === 'Sample missing') return 'Vial missing';
  if (flight.vialRecovered) return 'Vial aboard';
  if (flight.vialAttached) return 'Vial on cable';
  if (flight.subSealed) return 'Vial sealed';
  if (flight.stage === 'subArm') return 'Sampling';
  if (europaDiving(flight)) return 'Sub deployed';
  if (flight.stage === 'iceMelt') return 'Cryobot down';
  return flight.kit ? 'Kit aboard' : 'No kit';
}

export function profileStatus(flight) {
  if (flight.result === 'Sample missing') return 'Profile missing';
  if (!flight.titanRadar) return flight.kit ? 'Plane + sub' : 'No kit';
  const status = flight.titanEvidence ? 'Profile aboard' : flight.subSecond ? 'Profile on sub' :
    titanDiving(flight) ? 'Echo ' + (flight.subFirst ? '1' : '0') + '/2' : 'Sites';
  return status + ' · ' + titanSiteCount(flight);
}

/** The orbiter keeps its own fuel during the entire surface sortie. */
export const usingLander = flight => marsFlying(flight) || marsDroning(flight) || landerDocking(flight) ||
  europaOnIce(flight) || europaDiving(flight);

export function journeyFuel(flight) {
  return Math.floor(usingLander(flight) ? flight.landerFuel : flight.propellant) + ' m/s';
}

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
  if (proximaTransferring(flight)) return proximaTransferInstruments(flight);
  if (proximaSurface(flight)) return proximaSurfaceInstruments(flight);
  if (titanTransferring(flight)) return titanTransferInstruments(flight);
  if (titanFlying(flight)) return titanFlightInstruments(flight);
  if (titanDiving(flight)) return titanSubInstruments(flight);
  if (europaTransferring(flight)) return europaTransferInstruments(flight);
  if (europaOnIce(flight)) return europaIceInstruments(flight);
  if (europaDiving(flight)) return europaSubInstruments(flight);
  if (marsTransferring(flight)) return marsTransferInstruments(flight);
  if (marsFlying(flight)) return marsFlightInstruments(flight);
  if (marsDroning(flight)) return marsDroneInstruments(flight);
  if (transferring(flight)) return transferInstruments(flight);
  if (lunarVisit(flight)) {
    const cue = lunarVisitInstruments(flight, projection);
    if (flight.stage === 'lunar') cue.metrics[3][0] = 'Descent';
    return cue;
  }
  if (flight.stage !== 'service') return null;
  const { kit, propellant } = flight;
  const capacity = journeyCapacity(flight);
  const [cargo, payload, next] = flight.destination === 'proxima' ? ['Outpost kit', 'Rover', 'Assembly'] :
    flight.destination === 'titan' ? ['Floatplane', 'Survey sub', 'Saturn'] :
    flight.destination === 'europa' ? ['Cryobot', 'Sub + vial', 'Venus'] :
    flight.destination === 'mars' ? ['Drone', 'Core drill', 'Mars'] : ['Kit', 'Seismic', 'Moon'];
  return {
    message: kit ? (cargo === 'Kit' ? 'Seismic kit' : cargo) + ' aboard · Space to depart' :
      'Docked · Hold E to refuel and load the ' + cargo.toLowerCase(),
    metrics: [
      ['Port', '03', '', 'Kestrel'],
      ['Tank', Math.floor(100 * propellant / capacity), '%', capacity + ' m/s'],
      [cargo, kit ? 'Ready' : 'Wait', '', payload],
      ['Next', next, '', kit ? 'Space' : 'Hold E'],
    ],
  };
}

/** Return null for the standard runway, docking and landing instructions. */
export function odysseyDetail(flight) {
  const { result, stage } = flight;
  if (flight.destination === 'proxima') {
    if (stage === 'service') return 'Hold E to refuel and load the rover and outpost kit. Tap Space to start assembling the interstellar ship in orbit.';
    if (proximaTransferring(flight)) return proximaTransferHelp(flight);
    if (proximaSurface(flight)) return proximaSurfaceHelp(flight);
  }
  if (flight.destination === 'titan') {
    if (result === 'Sample missing') return 'The sonar profile never reached Earth. Return the sub to the floatplane with both echoes and rendezvous with the carrier.';
    if (result === 'Landed') return 'The crew delivered a sonar profile of Kraken Mare to Runway 36. Open the Titan atlas to review your survey.';
    if (result === 'Vehicle damaged') return 'Center the ship in the Cassini Division and steepen the crossing to protect the hull. Flare gently over the runway.';
    if (stage === 'service') return 'Hold E to refuel and load the floatplane and survey sub. Save enough fuel to launch from Titan and return to Earth. Press Space to plan the Saturn transfer.';
    if (titanTransferring(flight)) return titanTransferHelp(flight);
    if (titanFlying(flight)) return titanFlightHelp(flight) + ' Open the atlas with M to set a waypoint.';
    if (titanDiving(flight)) return titanSubHelp(flight);
    if (!result && stage === 'rollout') return 'Steer along the centerline with Q or E. Hold B to stop and deliver the sonar profile.';
  }
  if (landerDocking(flight)) {
    if (result === 'Propellant depleted') return 'The lander ran out of fuel. Coast between short thrust pulses. Save fuel for braking.';
    const cargo = flight.destination === 'europa' ? 'sealed vial' : 'core';
    if (!result) return 'Dock the lander with the orbiter to bring the ' + cargo + ' home. Press Z for Translate. Center the diamond with A/D and R/F. Approach with W, reverse with S and brake with B. Hold Space to align with the port.';
  }
  if (flight.destination === 'europa') {
    if (result === 'Sample missing') return 'The sealed vial never reached Earth. Restore the checkpoint to bring it home.';
    if (result === 'Landed') return 'The crew delivered a sealed vial of water from a hydrothermal vent beneath Europa’s ice to Runway 36.';
    if (result === 'Vehicle damaged') return 'Choose a route with less radiation at Jupiter. Brake early at both ports and flare gently over the runway.';
    if (stage === 'service') return 'Hold E to fill the tanks and load the cryobot, sub and sample vial. This fuel must last all the way home. Press Space to plan the Venus flyby.';
    if (europaTransferring(flight)) return europaTransferHelp(flight);
    if (europaOnIce(flight)) return europaIceHelp(flight);
    if (europaDiving(flight)) return europaSubReport(flight);
    if (!result && stage === 'rollout') return 'Steer along the centerline with Q or E. Hold B to stop and deliver the sealed vial.';
  }
  if (flight.destination === 'mars') {
    if (result === 'Sample missing') return 'The crew reached Earth without the sealed core. Restore the checkpoint to bring the sample home.';
    if (result === 'Landed') return 'The crew is back on Runway 36. The sealed ' + CORE_DEPTH + ' cm core from the Martian lakebed is ready for analysis.';
    if (result === 'Vehicle damaged') return 'Brake early at the docking ports and flare gently over the lakebed and runway to protect the hull.';
    if (stage === 'service') return 'Hold E to fill the orbiter tanks and load the drilling drone. Save enough fuel for both transfers. Press Space to plan the flight to Mars.';
    if (marsTransferring(flight)) return marsTransferHelp(flight);
    if (marsFlying(flight)) return result ? marsFlightReport(flight) : marsFlightHelp(flight);
    if (marsDroning(flight)) return result || flight.drillLocked ? marsDroneReport(flight) : marsDroneHelp(flight);
    if (!result && stage === 'rollout') return 'Steer along the centerline with Q or E. Hold B to stop on the runway and deliver the sealed core.';
  }
  if (result === 'Propellant depleted') return 'Keep full power through the climb and level at 150 km. At Kestrel, coast between short thrust pulses. Braking also uses fuel.';
  if (result === 'Vehicle damaged') return 'Gentle docking and soft landings protect the hull. Slow the rover below 5 m/s on steep ground.';
  if (result === 'Landed') return 'The seismic station is transmitting from ' + LUNAR_SITES[flight.lunarSite].name + '. Your crew is back on Runway 36.';
  if (result === 'Short of runway') return 'Raise the nose with S to extend your glide. Release B near 90 m/s.';
  if (stage === 'service') return 'Hold E for up to four seconds to refill the tanks and load the seismic kit. This is your only fuel stop. Press Space to plan the Moon transfer.';
  if (transferNode(flight)) return transferHelp;
  if (transferCoast(flight)) return 'Tap Q for slower time warp or E for faster. Space switches between the map and the ship. Time stops automatically on arrival.';
  if (stage === 'moonCapture') return 'Press Space to brake into lunar orbit. Choose a landing site with A or D.';
  if (stage === 'earthApproach') return 'Press Space to enter the atmosphere. Immediately hold A or D to limit heating until you reach 15 km.';
  if (lunarVisit(flight)) return result ? lunarVisitReport(flight) : lunarVisitHelp(flight);
  if (!result && stage === 'entry') return 'Hold A or D to bank until 15 km. W lowers the nose and S raises it. Space levels the wings and resets trim. At 225 m use B to slow to 90 m/s.';
  if (!result && stage === 'glide') return 'Use B to slow to 90 m/s. Tap A or D to line up, then hold S at 12 m to flare. Use B to brake after touchdown.';
  if (!result && stage === 'rollout') return 'Steer along the centerline with Q or E. Hold B to stop on the runway and finish the Odyssey.';
  return null;
}
