import {
  TITAN_DIVE, TITAN_LANDING, TITAN_PICKUP, titanCanDive, titanCanRecover, titanNavigation, titanObservation,
} from './titan-flight.mjs';
import { titanDepth, titanHeight, titanWeather } from './titan-world.mjs';
import { titanDiscovered } from './titan-survey.mjs';

export function titanFlightLabels(f) {
  const turn = { KeyA: 'Left', KeyD: 'Right' };
  if (f.stage === 'titanSail') return { ...turn, KeyW: 'Sail', KeyS: 'Reverse', KeyQ: 'Sample',
    KeyE: 'Take off', Space: 'Dive' };
  return { ...turn, KeyW: 'Climb', KeyS: 'Descend', KeyQ: 'Land', KeyE: 'Boost',
    Space: titanCanRecover(f) ? 'Recover' : 'Scan' };
}

export function titanFlightHelp(f) {
  if (f.result === 'Hard splashdown') return 'Release W at 1,000 m. Level the wings and hold − all the way to the sea. The floats need time to slow down and flare.';
  if (f.result === 'Titan terrain strike') return 'Hold S to clear the ridge. Fly over the sea before descending. Shallows and sandbars can catch the floats.';
  if (f.stage === 'titanSail') return 'W sails forward and S reverses. A/D turn even at rest. Release to stop. Tap Q to sample a river or inlet. Tap Space in at least 35 m of liquid to anchor and dive. Tap E to take off.';
  const goal = f.titanEvidence && !f.titanFree ?
    'Climb toward the carrier at 1,220 m. Release S near 1,100 m. Fly within 500 m at cruise speed and tap Space for pickup.' :
    'Over open sea, descend with W to 1,000 m. Release W and hold − through splashdown. S climbs above the clouds for a view of Saturn.';
  return 'A/D turn, S climbs and W descends. Release to level. + adds speed. Tap Space to scan a site. ' + goal;
}

const steer = target => (target.turn < 0 ? 'A left' : 'D right') + ' toward ' + target.name;
const course = target => Math.abs(target.turn) > 6 && target.distance > target.radius ? steer(target) : '';
const range = target => [target.name, target.distance >= 1000 ? (target.distance / 1000).toFixed(1) : Math.round(target.distance),
  target.distance >= 1000 ? 'km' : 'm', Math.abs(target.turn) < 4 ? 'Ahead' :
    (target.turn < 0 ? 'A left ' : 'D right ') + Math.round(Math.abs(target.turn)) + '°'];
const wind = air => ['Wind', Math.round(Math.hypot(air.east, air.north)), 'm/s',
  air.rain > 0.3 ? 'CH₄ rain' : air.cloud > 0.4 ? 'In cloud' : air.daylight < 0.4 ? 'Night' : 'Clear', air.rain > 0.65];

function boat(f, target, air, observation) {
  const depth = titanDepth(f.x, f.y, f.titanSeed);
  const dive = titanCanDive(f);
  const shoal = depth < TITAN_DIVE.depth;
  const near = target.distance <= target.radius;
  let message;
  if (target.action === 'pickup') message = course(target) || 'Tap E to take off · S to climb';
  else if (observation && !titanDiscovered(f, observation.id)) message = 'Tap Q to sample ' + observation.name;
  else if (target.action === 'sample' && near) message = f.speed > 4 ? 'Release to stop · Q to sample' : 'Sample logged · E to take off';
  else if (!['sample', 'sonar'].includes(target.action)) message = 'Tap E to take off for ' + target.name;
  else if (near && !shoal) message = dive ? 'Space to anchor and dive · E to take off' : 'Release to stop · Space to dive';
  else if (depth < 8) message = 'Shoal · S to reverse or E to take off';
  else message = course(target) || 'Hold W toward ' + target.name + (dive ? ' · Space dives here' : ' · Release to stop');
  return { message, warning: depth < 8, metrics: [
    range(target), ['Depth', Math.floor(depth), 'm', 'Dive ≥ ' + TITAN_DIVE.depth, shoal],
    ['Speed', f.speed.toFixed(1), 'm/s', 'Dive ≤ ' + TITAN_DIVE.speed], wind(air),
  ] };
}

function intercept(f, target) {
  if (titanCanRecover(f)) return 'Tap Space for airborne pickup';
  if (f.altitude < target.altitude - 110) return 'Hold S · Release near 1,100 m';
  if (f.altitude > target.altitude + 150) return 'Hold W · Release near 1,350 m';
  if (f.speed > TITAN_PICKUP.speed) return 'Release + · Cruise to carrier';
  return course(target) || 'Fly level · Space inside 500 m';
}

function survey(f, target, observation) {
  if (f.titanLandings && f.altitude < 12 && f.climb >= 0) return 'Hold S to climb clear of the sea';
  if (observation && !titanDiscovered(f, observation.id)) return 'Tap Space to scan ' + observation.name;
  if (observation?.id === target.id) return target.name + ' logged · Choose another site';
  if (target.action === 'sky') return course(target) || (target.distance <= target.radius ?
    'Hold S above the clouds · Space to scan' : 'Fly above the clouds toward ' + target.name);
  if (target.action === 'photo' || target.action === 'low pass') {
    return course(target) || (target.action === 'photo' ? 'Scan within 1,800 m of terrain' : 'Scan within 550 m of terrain');
  }
  if (f.altitude <= TITAN_LANDING.approach) return 'Level wings · Hold − through splashdown';
  return Math.abs(target.turn) > 20 ? steer(target) : 'Hold W to 1,000 m · Then hold −';
}

export function titanFlightInstruments(f) {
  const target = titanNavigation(f), air = titanWeather(f), observation = titanObservation(f);
  if (f.stage === 'titanSail') return boat(f, target, air, observation);
  const pickup = target.action === 'pickup';
  const low = f.altitude <= TITAN_LANDING.approach;
  const ground = titanHeight(f.x, f.y, f.titanSeed);
  const ahead = titanHeight(f.x + 8 * f.vx, f.y + 8 * f.vy, f.titanSeed);
  const terrain = Math.max(ground, ahead);
  const hazard = terrain >= 0 && f.altitude < terrain + 230;
  const warning = hazard || (f.altitude < 380 && f.climb < -19);
  const message = hazard ? 'Hold S now · Terrain ahead' :
    pickup ? intercept(f, target) : survey(f, target, observation);
  const waterSite = target.action === 'sample' || target.action === 'sonar';
  const landing = !pickup && low && ground < 0;
  return { message, warning, metrics: [
    range(target),
    ['Height', Math.floor(f.altitude), 'm', pickup ? 'Aim ' + target.altitude : ground > 0 || !waterSite ?
      Math.floor(f.altitude - Math.max(0, ground)) + ' m clear' : low ? 'Hold − to land' : '− at 1,000 m', hazard],
    ['Speed', Math.round(f.speed), 'm/s', landing ? 'Land ≤ ' + TITAN_LANDING.speed : pickup ?
      'Catch ≤ ' + TITAN_PICKUP.speed : '+ to boost', landing && f.speed > TITAN_LANDING.speed],
    landing ? ['Sink', Math.max(0, -f.climb).toFixed(1), 'm/s', 'Land ≤ ' + TITAN_LANDING.sink, warning] : wind(air),
  ] };
}
