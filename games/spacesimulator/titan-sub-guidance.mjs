import { titanPulse, titanSubTarget } from './titan-sub.mjs';

export function titanSubLabels(f) {
  const { sound, dock } = titanSubTarget(f);
  return { KeyA: 'West', KeyD: 'East', KeyW: 'North', KeyS: 'South', KeyQ: 'Dive', KeyE: 'Rise',
    Space: dock ? 'Dock' : sound ? 'Record' : 'Sonar' };
}

export function titanSubHelp(f) {
  const { line } = titanSubTarget(f);
  const survey = f.subSecond ? 'Profile stored. Carry it back to the boat.' : line ?
    'Stop in each amber circle at the marked depth. Tap Space for sonar at both ends to record the profile.' :
    'Tap Space to sound the seabed. Deploy near Echo Rings or Sunken Spires for a two-pass survey.';
  return 'WASD moves by compass. F dives and R rises. Release to stop. ' + survey +
    ' To return, rise within 13 m of the boat and tap Space above 8 m depth.';
}

function directions(f, { near, sound, dock, east, north, down, target, home, line, clearance, range }) {
  if (dock) return f.subSecond ? 'Tap Space to deliver the profile' : 'Space to dock without a profile';
  if (sound) return f.subFirst ? 'Tap Space · Complete the profile' : 'Tap Space · Record the first echo';
  if (near) return 'Release to hold position';
  if (clearance < 8) return 'Hold R · Seabed close';
  if (!line && range < home.radius) return 'Space to ping · R to return';
  const back = target === home;
  if (back && down < -5) return 'Hold R to rise · ' + (f.subSecond ? 'Profile stored' : 'Return');
  const across = Math.abs(east) > target.radius * 0.55;
  if (across || Math.abs(north) > target.radius * 0.55) {
    const key = across ? east > 0 ? 'D east' : 'A west' : north > 0 ? 'W north' : 'S south';
    return 'Hold ' + key + ' · ' + (back ? 'Boat' : line.site.name + ' ' + target.name);
  }
  if (Math.abs(down) > target.tolerance * 0.6) return 'Hold ' + (down > 0 ? 'F' : 'R') +
    (back ? ' · Rise to boat' : ' · Aim for ' + target.depth + ' m');
  return 'Release to hold position';
}

export function titanSubInstruments(f) {
  const course = titanSubTarget(f);
  const { target, home, range, clearance, speed, dock, sound } = course;
  const status = dock ? 'Dock ready' : sound ? 'Record' : titanPulse(f) ? 'Pinging' : 'Space pings';
  const low = clearance < 8;
  return { message: directions(f, course), warning: low, metrics: [
    [target.name, Math.round(range), 'm', 'Within ' + target.radius + ' m'],
    ['Depth', Math.round(f.subDepth), 'm', target === home ? 'Dock ≤ 8 m' : 'Aim ' + target.depth + ' m'],
    ['Floor', Math.floor(clearance), 'm', low ? 'Rise' : speed.toFixed(1) + ' m/s', low],
    ['Sonar', f.subSecond ? 2 : f.subFirst ? 1 : 0, '/2', status],
  ] };
}
