import { APERTURE, DEPARTURE, LINK_DIVE, MAX_DIVE, MIN_DATA, dilation, images,
  offset, radius, relayTargets, reserve } from './signal.mjs';

export const signalHelp = 'Steer with A/D and R/F. Press Space in each ring to drop a relay. Wider spacing improves reception. Hold Space on the image with the shorter delay. F dives and R climbs out. Inside 4 horizon radii, hold Space for at least 50% data. Closer passes recover more detail. Leave before the return margin hits zero.';

const percent = value => Math.floor(value * 100) + '%';

export function signalReport(flight) {
  const messages = {
    'Signal saved': 'The relays delivered the observatory’s final transmission.',
    'Delayed echo': 'That was an older echo. Choose the shorter delay and hold Space on that image.',
    'Orbit lost': 'The plunge overwhelmed the engines. Release F earlier and use R to pull out.',
    'Missed escape': 'The return burn would take too long. Rewind and hold R before your margin runs out.',
    'Ship departed': 'The mothership left. Hold R earlier or escape with a partial transmission.',
  };
  return messages[flight.result] + ' Data ' + percent(flight.data) +
    ' · Pilot ' + flight.elapsed.toFixed(1) + ' s · Mothership ' + flight.fleet.toFixed(1) + ' s.';
}

function coordinates(flight) {
  const targets = relayTargets(flight);
  const target = targets.length === 1 ? targets[0] : targets[flight.x > 0 ? 1 : 0];
  const dx = target.x - flight.x, dy = target.y - flight.y;
  const aligned = offset(flight, target) <= APERTURE;
  const name = flight.first ? 'second' : 'first';
  const steer = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 'D →' : 'A ←') : (dy > 0 ? 'R ↑' : 'F ↓');
  return {
    message: aligned ? 'Space · Drop ' + name + ' relay' :
      flight.stage === 'relay' && !flight.elapsed ? 'A/D and R/F into either ring · Space to deploy' :
      steer + ' · Aim for the ' + name + ' ring',
    metrics: [
      ['Relays', flight.first ? '1/2' : '0/2', '', 'Wider helps'],
      ['Target', aligned ? 'Ready' : steer, '', aligned ? 'Space' : 'Steer'],
    ],
  };
}

function trace(flight) {
  const pair = images(flight);
  return {
    message: flight.lock ? 'Tuning · Hold Space ' + percent(flight.lock) :
      'A/D and R/F to shorter delay · Hold Space',
    metrics: pair.map(p => [p.side < 0 ? 'Left' : 'Right', p.delay, 'ms',
      offset(flight, p) <= APERTURE ? 'In sights' : 'Delay']),
  };
}

function skim(flight, margin) {
  const r = radius(flight.dive);
  const canLeave = flight.data >= MIN_DATA;
  const danger = flight.dive > MAX_DIVE - 0.85;
  let message;
  if (danger) message = 'Plunge danger · Hold R to climb';
  else if (canLeave && (margin < 5 || flight.data === 1 || !flight.receiving)) message = 'Hold R to escape · 8 radii';
  else if (flight.dive < LINK_DIVE) message = 'Hold F to dive below 4 radii';
  else if (canLeave) message = 'R to escape or keep scanning for detail';
  else message = 'Hold Space for 50% data · F for detail';
  return { message, warning: danger || margin < 5, metrics: [
    ['Radius', r.toFixed(2), '', danger ? 'Plunge!' : 'Horizon ×', danger],
    ['Data', percent(flight.data), '', canLeave ? 'Secured' : 'Need 50%'],
  ] };
}

export function signalInstruments(flight) {
  const margin = reserve(flight);
  const diving = flight.stage === 'skim';
  const cue = diving ? skim(flight, margin) : flight.stage === 'trace' ? trace(flight) : coordinates(flight);
  const late = margin < 5;
  return { ...cue, warning: cue.warning || late, metrics: [
    ['Pilot', flight.elapsed.toFixed(1), 's', dilation(flight.dive).toFixed(2) + '× time'],
    ['Fleet', flight.fleet.toFixed(1), 's', 'Max ' + DEPARTURE + ' s', late],
    ...cue.metrics,
  ] };
}
