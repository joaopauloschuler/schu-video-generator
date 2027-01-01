import { RUNWAY } from './departure.mjs';
import { BRAKING, BURN, BURN_MARGIN, CLEARANCE, LANDING, inEntryCorridor } from './return.mjs';

export const returnHelp = 'Press Z for Translate and back away with S. Then hold + for a 90 m/s retrograde burn. Bank with A or D to limit heat. ' +
  'W lowers the nose. S raises it. Space levels the wings and resets trim. At 225 m use B to slow to 90 m/s. ' +
  'At 12 m flare with S. Steer with Q/E after landing and hold B to stop.';

export const returnResults = {
  'Out of range': 'Hold B to stop sideways drift. Hold Align (Space) to face the port, then use Translate (Z) and back away with S.',
  'Missed burn': 'The burn window closed. Hold + as soon as you clear Kestrel and release at 90 m/s.',
  'Burn too long': 'That burn would take you too deep into the atmosphere. Release + at 90 m/s.',
  'Heat shield lost': 'Bank fully with A or D from the start of entry to 15 km. The extra drag limits peak heating.',
  'Short of runway': 'Raise the nose with S to extend your glide. Aim for 90 m/s on the retrograde burn.',
  'Missed runway': 'Use short A and D inputs to line up with the centerline. Let the wings level before touchdown.',
  'Fast landing': 'Use the B airbrake as soon as you enter the glide. Release near 90 m/s.',
  'Hard landing': 'Level the wings. At about 12 m above the runway hold S to soften the descent.',
  'Stall': 'Release the airbrake near 90 m/s and keep the nose down until the flare.',
  'Runway overrun': 'Flare only in the last 12 m of descent. Hold B from touchdown until you stop.',
  'Left runway': 'Use light taps of Q or E to stay on the centerline and hold B to brake.',
  'Landed': 'Wheels stopped on Runway 36. Welcome back to Earth.',
};

// Each readout gives the label, value, units, target or context and optional alert.
export function returnInstruments(flight) {
  const { stage, range, closing, altitude, speed, burn, bank, pitch, heat, sink, distance, crossTrack } = flight;
  const orbit = [
    ['Altitude', altitude / 1000, 'km', 'Kestrel'],
    ['Speed', (speed / 1000).toFixed(2), 'km/s', 'Orbital'],
  ];
  if (stage === 'undock') return {
    message: `Hold S to back ${CLEARANCE} m clear of Kestrel`,
    metrics: [
      ['Port', range.toFixed(1), 'm', `↑ ${CLEARANCE} m`],
      ['Reverse', (-closing).toFixed(1), 'm/s', 'Translate'],
      ...orbit,
    ],
  };
  if (stage === 'burn') return {
    message: inEntryCorridor(burn) ? 'Release + now · Entry corridor reached' :
      `Hold + to burn retrograde · Aim for ${BURN} m/s`,
    warning: burn > BURN || flight.window < 2,
    metrics: [
      ['Burn', Math.floor(burn), 'm/s', `${BURN - BURN_MARGIN}–${BURN + BURN_MARGIN}`, burn > BURN],
      ['Window', Math.max(0, flight.window).toFixed(1), 's', 'Remaining', flight.window < 2],
      ...orbit,
    ],
  };
  if (stage === 'entry') {
    const hot = altitude > 15000;
    return {
      message: hot ? 'Hold A or D to bank until 15 km · Limit heat' :
        bank || flight.trim ? 'Hold Space to level and reset pitch trim' : 'Wings level · Prepare for B airbrake at 225 m',
      warning: heat > 0.8,
      metrics: [
        ['Altitude', (altitude / 1000).toFixed(2), 'km', `${Math.ceil(-distance / 1000)} km out`],
        ['Speed', Math.round(speed), 'm/s', 'Unpowered'],
        ['Bank', Math.round(bank), '°', `${Math.round(pitch)}° pitch`],
        ['Heat', Math.floor(heat * 100), '%', 'Max 100%', heat > 0.8],
      ],
    };
  }
  const rolling = stage === 'rollout';
  const runway = distance >= 0;
  const offCenter = Math.abs(crossTrack) > LANDING.offset / 2;
  let message;
  if (rolling) message = 'Touchdown · Hold B to brake to a stop';
  else if (altitude <= 12) message = pitch < 5 ? 'Flare now · Hold S to soften touchdown' : 'Hold pitch · B brakes after touchdown';
  else if (offCenter) message = `Tap ${crossTrack < 0 ? 'D' : 'A'} toward the centerline · Release to level`;
  else if (speed > 92) message = 'Hold B for airbrake · Slow to 90 m/s';
  else if (flight.airbrake) message = 'Release B · Glide toward Runway 36';
  else message = 'Coast · Prepare to flare with S at 12 m';
  const offset = ['Offset', Math.round(crossTrack), 'm', `±${LANDING.offset} m`, offCenter];
  return {
    message, warning: offCenter || (!rolling && altitude <= 12 && sink > LANDING.sink),
    metrics: [
      ['Speed', Math.round(speed), 'm/s', rolling ? 'Stop' : `≤ ${LANDING.speed} m/s`, !rolling && speed > LANDING.speed],
      rolling ? offset : ['Height', altitude.toFixed(1), 'm', `${pitch.toFixed(1)}° pitch`],
      rolling ? ['Brake', Math.ceil(speed ** 2 / (2 * BRAKING)), 'm', 'To stop'] :
        ['Sink', sink.toFixed(1), 'm/s', `≤ ${LANDING.sink} m/s`, altitude <= 12 && sink > LANDING.sink],
      ['Runway', Math.max(0, Math.ceil(runway ? RUNWAY - distance : -distance)), 'm', runway ? 'Remaining' : 'Ahead'],
    ],
  };
}
