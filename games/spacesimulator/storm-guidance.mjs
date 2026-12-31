import { CRUSH, DEADLINE, SAMPLE, currents, pressure, scaleHeight } from './storm.mjs';

export function stormHelp({ saturn }) {
  const ride = saturn ? 'Switch jets when the wind reverses.' : 'Follow the moving thermal.';
  return 'Dive with W and release to level. Hold E for two seconds in the sample layer. Deeper gas earns more points. Bank with A/D, hold Q against crosswinds and climb with S inside the arrows. ' +
    ride + ' Stay under the carrier and hold Space for two seconds to hook on. Recover before the 48 s departure.';
}

export function stormReport(flight) {
  const outcome = {
    'Pressure failure': 'The pressure buckled the wings. Release W earlier and let the dive flatten before collecting.',
    'Carrier departed': 'The carrier left. Scoop sooner and bank toward the indicated lift while sampling.',
    'Glider recovered': 'Winch secured. Deeper samples and earlier recovery earn more points.',
  };
  return outcome[flight.result] + ' Peak pressure ' + pressure(flight.peak).toFixed(2) + ' bar · ' +
    Math.round(100 * flight.sample) + '% collected · ' + flight.elapsed.toFixed(1) + ' s.';
}

export function stormInstruments(flight) {
  const { depth, sample, elapsed, breakout, hook, scooping, secondJet } = flight;
  const { wind, gap, aligned } = currents(flight);
  const height = scaleHeight(flight);
  const key = gap > 0 ? 'D →' : 'A ←';
  const warning = depth > 0.88 || elapsed > DEADLINE - 7;
  const level = depth >= SAMPLE;
  const remaining = Math.ceil(DEADLINE - elapsed);
  let message;
  if (breakout) message = aligned ? 'Hold Space to hook · Q to trim' : key + ' · Get under the carrier';
  else if (depth > 0.88 && flight.sink > 0.02) message = 'Pressure! Release W · S to climb';
  else if (sample === 1) message = aligned ? 'Hold S to ride lift · Q to trim' :
    key + (secondJet ? ' · Cross the shear to jet 2' : ' · Bank into the updraft');
  else if (!level) message = 'Hold W to dive · Scoop at ' + (height * SAMPLE).toFixed(1) + ' km';
  else if (scooping) message = 'Sampling · Release W to level';
  else message = depth > 0.88 ? 'Hold E to scoop · Stay level' : 'Hold E to scoop · Deeper scores more';
  const percent = n => Math.floor(n * 100);
  const arrow = speed => speed < 0 ? '←' : '→';
  return { message, warning, metrics: [
    ['Depth', (depth * height).toFixed(1), 'km', arrow(wind) + Math.abs(wind).toFixed(0) + ' m/s wind'],
    ['Pressure', pressure(depth).toFixed(2), 'bar', 'Max ' + pressure(CRUSH).toFixed(2), depth > 0.88],
    breakout ? ['Hook', percent(hook), '%', 'Hold 2 s'] :
      ['Sample', percent(sample), '%', sample === 1 ? 'Sealed' : level ? 'E · Scoop' : 'Below deck'],
    [breakout ? 'Carrier' : secondJet ? 'Jet 2' : 'Lift', arrow(gap) + Math.round(Math.abs(gap)), 'm',
      Math.max(0, remaining) + ' s left', remaining <= 7],
  ] };
}
