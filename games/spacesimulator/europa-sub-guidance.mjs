import { CAVE_DEPTH, PING_SECONDS, TETHER_LENGTH, subTether } from './europa-ocean.mjs';
import {
  CRUSH_DEPTH, LINK_SECONDS, SAMPLE_SECONDS, armTarget, subCurrent, subEcho, subPressure, subTarget,
} from './europa-sub.mjs';

export function europaSubLabels(f) {
  if (f.stage === 'subArm') return { KeyA: 'Left', KeyD: 'Right', KeyW: 'Extend', KeyS: 'Retract',
    KeyQ: 'Lower', KeyE: 'Raise', Space: 'Sample' };
  const connect = subTarget(f).ready && (f.subSealed || f.subMapped);
  return { KeyA: 'West', KeyD: 'East', KeyW: 'North', KeyS: 'South', KeyQ: 'Dive', KeyE: 'Rise',
    Space: connect ? f.subSealed ? 'Dock' : 'Arm' : 'Sonar' };
}

export function europaSubHelp(f) {
  if (f.result === 'Tether severed') return 'The data cable tore free. Stay within ' + TETHER_LENGTH + ' m of cable. Retrace your route as soon as the link weakens.';
  if (f.result === 'Pressure hull crushed') return 'Blow ballast with E before 80 m. The middle cave runs at 53 m below the ice.';
  if (f.result === 'Sub battery empty') return 'Each ping and thruster burn draws power. Use two pings, one near the bore and one in the cave. Hard impacts drain the battery.';
  if (f.stage === 'subArm') return 'Aim the robotic arm into the hot vent. W extends, S retracts, A and D swing sideways. Lower with Q and raise with E. Hold Space on target to fill and seal the vial.';
  const goal = f.subSealed ? 'Bring the sealed vial back through the cave and tap Space at the bore.' :
    'Ping again in the cave to find the vent. Stop within 5 m and tap Space to engage the arm.';
  return 'Tap Space for sonar. Q floods the tanks to dive, E blows them to rise. Steer with WASD. Release to hold position against the current. ' + goal;
}

export function europaSubReport(f) {
  if (f.subDelivered) return 'The sealed vial is back at the cryobot.';
  if (f.result || f.stage === 'subArm') return europaSubHelp(f);
  const echo = subEcho(f);
  return echo ? 'An unidentified echo is tracking the sub at ' + echo.distance.toFixed(1) + ' m. ' + europaSubHelp(f) : europaSubHelp(f);
}

function armInstruments(f) {
  const { east, north, down, inside } = armTarget(f);
  const key = Math.abs(north) > 0.4 ? north > 0 ? 'W' : 'S' :
    Math.abs(east) > 0.4 ? east > 0 ? 'D' : 'A' : down > 0 ? 'Q' : 'E';
  const action = { W: 'Extend', S: 'Retract', Q: 'Lower', E: 'Raise', A: 'Swing left', D: 'Swing right' };
  const message = inside ? 'Hold Space to fill and seal the vial' :
    'Hold ' + key + ' · ' + action[key] + ' toward the vent';
  const error = (name, value, keys) => [name, Math.abs(value).toFixed(1), 'm', Math.abs(value) <= 0.4 ? 'Aligned' : keys[+(value > 0)]];
  return { message, warning: false, metrics: [
    error('Reach', north, ['S retract', 'W extend']), error('Swing', east, ['A left', 'D right']),
    error('Depth', down, ['E raise', 'Q lower']), ['Vial', Math.floor(100 * f.subSample / SAMPLE_SECONDS), '%', inside ? 'Hold Space' : 'Aim first'],
  ] };
}

function directions(f, target, tether) {
  const { name, east, north, down, inside, ready } = target;
  if (f.subCoupling) return f.subSealed ? 'Docking · Transferring vial' : 'Locking onto the vent';
  if (f.subDepth > CRUSH_DEPTH - 8) return 'Hold E to rise · Crush depth 80 m';
  if (tether.taut) {
    const anchor = tether.points.at(-2);
    const dx = anchor.x - f.subX, dy = anchor.y - f.subY;
    return 'Hold ' + (Math.abs(dx) > Math.abs(dy) ? dx > 0 ? 'D' : 'A' : dy > 0 ? 'W' : 'S') + ' · Save the link';
  }
  if (!f.subPings) return 'Tap Space to sound the dark';
  if (!f.subSealed && !f.subMapped && target.distance < 78 && f.subPulse === PING_SECONDS) return 'Tap Space to locate the vent';
  if (ready && !f.subMapped) return 'Listening for the vent';
  if (ready) return f.subSealed ? 'Tap Space to transfer the vial' : 'Tap Space to engage the arm';
  if (inside && Math.hypot(east, north, down) < 4.5) return 'Release to hold position';
  const cave = name === 'Cave';
  const dive = down > 0 ? 'Q' : 'E', steer = east > 0 ? 'D' : 'A', travel = north > 0 ? 'W' : 'S';
  if (cave && Math.abs(down) > 5) return 'Hold ' + dive + (f.subEchoSeen && f.subTime < 8 ?
    ' · Unknown echo closing' : ' · Cave at ' + CAVE_DEPTH + ' m');
  if (cave && Math.abs(east) > 5) return 'Hold ' + steer + ' · Center in the cave';
  if (cave) return 'Hold ' + travel + ' through the cave';
  if (f.subSealed && Math.hypot(north, east) < 8 && down < -3) return 'Hold E · Bore at 4 m';
  if (Math.abs(north) > 2.5) return 'Hold ' + travel + ' toward the ' + name.toLowerCase();
  if (Math.abs(east) > 2.5) return 'Hold ' + steer + ' toward the ' + name.toLowerCase();
  return 'Hold ' + dive + ' · ' + name + ' at ' + target.depth + ' m';
}

export function europaSubInstruments(f) {
  if (f.stage === 'subArm') return armInstruments(f);
  const target = subTarget(f), echo = subEcho(f), current = subCurrent(f);
  const tether = subTether(f), { length, taut } = tether;
  const pressure = f.subDepth > CRUSH_DEPTH - 8, low = f.subCharge < 25;
  const message = directions(f, target, tether);
  const fourth = taut ? ['Link', (LINK_SECONDS - f.subStrain).toFixed(1), 's', 'Turn back', true] :
    f.subContact ? ['Contact', f.subContact, '', 'Back away', true] :
    echo ? ['Echo', echo.distance.toFixed(1), 'm', 'Tracking us'] :
    ['Current', Math.hypot(current.east, current.north, current.down).toFixed(1), 'm/s', 'Water'];
  return { message, warning: pressure || low || taut || !!f.subContact, metrics: [
    ['Depth', f.subDepth.toFixed(1), 'm', subPressure(f.subDepth).toFixed(3) + ' MPa', pressure],
    ['Charge', Math.floor(f.subCharge), '%', f.subSealed ? 'Vial sealed' : f.subMapped ? 'Vent found' :
      f.subPulse < PING_SECONDS ? 'Pinging' : 'Sonar ready', low],
    ['Tether', Math.ceil(length), 'm', 'Max ' + TETHER_LENGTH + ' m', taut], fourth,
  ] };
}
