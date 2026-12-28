import { PROXIMA_LY } from './proxima-motion.mjs';
import { PROXIMA_BUILD, PROXIMA_SITES, proximaFlare, proximaHeight, proximaLight } from './proxima-world.mjs';
import { proximaSurfacePlan } from './proxima-surface.mjs';
import { proximaApproach, proximaScan } from './proxima-aircraft.mjs';

const move = { KeyA: 'West', KeyD: 'East', KeyW: 'North', KeyS: 'South' };
const shield = { KeyQ: 'Shield' };
export const EARTH_SIGNAL = '“Your tree bore fruit. We saved the seeds.”';

export function proximaSurfaceLabels(f) {
  switch (f.stage) {
    case 'proximaDescent': return { ...move, KeyE: 'Soften' };
    case 'proximaRadio': return { Space: 'Log' };
    case 'proximaRover': {
      return { ...move, ...(f.base >= 2 && shield), ...(f.base === 5 && { KeyE: 'Board' }),
        Space: f.base < 5 ? 'Build' : f.samples === 7 ? 'Compare' : 'Sample' };
    }
    case 'proximaStrip': return { KeyW: 'Take off', KeyE: 'Rover', ...shield };
    case 'proximaFlight': return { KeyA: 'Left', KeyD: 'Right', KeyW: 'Climb', KeyS: 'Descend',
      KeyE: 'Land', ...shield, Space: 'Scan' };
  }
}

const stormHelp = ' Tap Q at a flare warning. Shutters block sensors and reopen when safe. Five exposed seconds are lethal.';
export function proximaSurfaceHelp(f) {
  if (f.result === 'Runway overrun') return 'The aircraft ran out of runway before reaching 27 m/s. Hold W continuously from the north stand until liftoff.';
  if (f.result === 'Beyond radio range') return 'The aircraft lost contact with Dusk field. Turn back with A or D before you fly 5 km from the runway.';
  if (f.result === 'Proxima terrain strike') return 'The aircraft hit terrain outside the runway. Hold W to clear the ridges. Approach from the north or south and hold E when aligned.';
  if (f.result === 'Hard landing' && f.stage === 'proximaFlight') return 'Line up from 1.2 km north or south of Dusk field. Hold E through touchdown to level the wings and slow to landing speed.';
  if (f.result === 'Stellar flare') return 'Tap Q during the countdown or shelter at the habitat. The planet also shields you deep on the night side.';
  if (f.stage === 'proximaDescent') return 'Set down on Dusk pad in permanent twilight. WASD adjusts east and north. Release to stop, then hold E below 12 m. Touch down within 7 m at ≤2.2 m/s sink and ≤1 m/s drift.';
  if (f.stage === 'proximaRadio') return EARTH_SIGNAL + ' Earth sent this message 4.24 years ago. A reply needs another 4.24 years to reach home. Tap Space to log it and resume construction.';
  if (f.stage === 'proximaRover') {
    if (f.base < 5) return 'Drive with WASD. Release to stop near a marker and hold Space to build. Stake the south end, survey the centerline northbound and pave from the far end.' + (f.base >= 2 ? stormHelp : '');
    const report = f.reports ? 'Pigments, oxygen and methane could point to life. Nonliving processes could also explain them. Repeat the study. ' : '';
    return report + 'Hold Space at Dusk spring to sample brine. Tap E on the runway to fly. Compare both aerial scans with the brine at the lab.' + stormHelp;
  }
  if (f.stage === 'proximaStrip') return 'Hold W for takeoff. Release after liftoff to level at survey height. Tap E while parked to drive the rover.' + stormHelp;
  return 'A/D turn, W climbs and S descends. Tap Space within 230 m of a site at 35–130 m clearance. From 1.2 km north or south, face the strip at 65–130 m clearance. Hold E through landing, even when tapping Q.' + stormHelp;
}

const metres = n => Math.round(n);
const axis = (x, y) => Math.abs(x) > Math.abs(y) ? (x > 0 ? 'D' : 'A') : (y > 0 ? 'W' : 'S');
const distance = p => [p.name, metres(p.distance), 'm', 'reach ' + p.radius + ' m'];
const science = f => ['Evidence', PROXIMA_SITES.filter(s => f.samples & s.bit).length, '/3',
  f.reports ? f.reports + (f.reports === 1 ? ' report' : ' reports') : 'to compare'];

function landing(f, p) {
  const aligned = Math.hypot(p.dx, p.dy) < 3;
  const message = !aligned ? 'Dusk pad · Hold ' + axis(p.dx, p.dy) + ' to center' :
    f.altitude < 13 ? 'Hold E through touchdown' : 'Release WASD · Hold E below 12 m';
  return { message, warning: f.altitude < 10 && (!p.inside || f.climb < -2.2), metrics: [
    distance(p), ['Height', f.altitude.toFixed(1), 'm', 'E at 12 m'],
    ['Drift', f.speed.toFixed(1), 'm/s', 'land ≤1', f.speed > 1],
    ['Sink', (-f.climb).toFixed(1), 'm/s', 'land ≤2.2', f.climb < -2.2],
  ] };
}

function roverCue(f, p) {
  if (f.reports && !f.samples && Math.hypot(f.x - PROXIMA_BUILD[2].x, f.y - PROXIMA_BUILD[2].y) <= 10) {
    return 'Field report ' + f.reports + ' · Possible signs of life · Hold W to repeat';
  }
  if (p.ready && p.action) return 'Hold Space to ' + p.action;
  if (p.board && !p.action) return 'Airfield open · Tap E to board';
  if (Math.hypot(p.dx, p.dy) < p.radius - 3 || (p.inside && f.speed)) return 'Release to stop at ' + p.name;
  return p.name + ' · Hold ' + axis(p.dx, p.dy) + (p.name === 'Survey' ? ' along the stakes' : '');
}

function aircraftCue(f, p, height) {
  if (f.final) return 'On glide path · Hold E through landing';
  if (Math.hypot(f.x, f.y) > 3800) return 'Radio limit 5 km · Turn back now';
  if (height < 30 && f.climb <= 0) return 'Terrain · Hold W to climb';
  const scan = proximaScan(f);
  if (scan) return 'Tap Space to scan ' + scan.name;
  if (p.inside && p.bit && f.shutters) return 'Shielded · Return after the flare';
  if (p.inside && p.bit) return height < 35 ? 'Hold W to 65 m' : 'Hold S to 110 m';
  if (p.name === 'Runway') return 'Runway aligned · Hold E to land';
  if (f.altitude > 145) return 'Hold S to 110 m · Release to level';
  if (p.name === 'Approach' && p.inside) {
    return 'Turn ' + (proximaApproach(f).turn > 0 ? 'D' : 'A') + ' to face the runway';
  }
  if (Math.abs(p.turn) > 3) return p.name + ' · Hold ' + (p.turn > 0 ? 'D' : 'A') + ' to turn ' + metres(Math.abs(p.turn)) + '°';
  return 'Fly toward ' + p.name + (p.bit ? ' · Space inside 230 m' : '');
}

export function proximaSurfaceInstruments(f) {
  const p = proximaSurfacePlan(f);
  if (f.stage === 'proximaDescent') return landing(f, p);
  if (f.stage === 'proximaRadio') return {
    message: 'Earth · ' + EARTH_SIGNAL, warning: false, metrics: [
      ['Signal', PROXIMA_LY, 'yr', 'in transit'], ['Sent', ((f.earthYears ?? PROXIMA_LY) - PROXIMA_LY).toFixed(2), 'yr', 'after launch'],
      ['Habitat', 'On', '', 'shelter ready'], ['Radio', 'Space', '', 'log message'],
    ],
  };
  const flare = proximaFlare(f), { zone } = proximaLight(f.x, f.y);
  const alert = flare.active || flare.warning;
  const risk = alert && !flare.sheltered && !f.shutters;
  const sky = alert ? ['Flare', Math.ceil(flare.seconds), 's', f.shutters || flare.sheltered ? 'protected' :
    flare.active ? 'Q now' : 'tap Q', risk] : ['Sky', zone, '', 'tidally locked'];
  const height = f.altitude - proximaHeight(f.x, f.y);
  let message, metrics;
  if (f.stage === 'proximaRover') {
    message = f.shutters && p.ready ? 'Shielded · Wait for sensors' : roverCue(f, p);
    metrics = [distance(p), f.base < 5 ? ['Base', f.base, '/5', 'built'] : science(f),
      f.base === 4 && f.surveyY < 120 ? ['Survey', metres(f.surveyY + 120), 'm', 'of 240 m'] :
        ['Work', metres(f.work * 100), '%', 'hold Space'], sky];
  } else if (f.stage === 'proximaStrip') {
    message = f.speed || (f.samples & 3) !== 3 ? 'Runway 18 · Hold W through takeoff' :
      f.samples === 7 ? 'Tap E for rover · Return to the lab' : 'Tap E for rover · Sample Dusk spring';
    metrics = [['Speed', metres(f.speed), 'm/s', 'lift at 27'], ['Landings', f.landings, '', 'Runway 18'], science(f), sky];
  } else {
    message = aircraftCue(f, p, height);
    const course = f.final || proximaApproach(f).capture ? 'hold E to land' : 'A/D to turn';
    metrics = [[p.name, metres(p.distance), 'm', p.bit ? 'scan ≤230 m' : p.name === 'Approach' ? 'face runway' : 'hold E'],
      ['Height', metres(height), 'm', 'scan 35–130 m'], ['Course', metres(f.heading) % 360, '°', course], sky];
  }
  const sample = PROXIMA_SITES.find(s => (f.samples & s.bit) && Math.hypot(f.x - s.x, f.y - s.y) <= s.radius);
  if (sample && !alert) metrics[3] = ['Finding', sample.name, '', sample.finding];
  if (risk) message = (f.final ? 'Hold E · ' : '') + (flare.active ?
    'Flare · Tap Q now · ' + Math.max(0, 5 - f.exposure).toFixed(1) + ' s left' : 'Flare incoming · Tap Q to shield');
  return { message, warning: risk || (f.stage === 'proximaFlight' && height < 30 && !f.final && f.climb <= 0), metrics };
}
