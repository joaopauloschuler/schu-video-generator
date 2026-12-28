import { TITAN_CHUTE } from './titan-entry.mjs';
import { DAY, titanTransferCoast, titanTransferPlan } from './titan-transfer.mjs';

export function titanTransferLabels(f) {
  const warp = { KeyQ: 'Slower', KeyE: 'Faster' };
  switch (f.stage) {
    case 'saturnBurn': return { KeyA: 'Save fuel', KeyD: 'Faster', Space: 'Launch' };
    case 'cassiniPass': return { KeyA: 'Inward', KeyD: 'Outward', KeyW: 'Steeper', KeyS: 'Flatter' };
    case 'titanShield': return { KeyA: 'Bank left', KeyD: 'Bank right', Space: 'Chute' };
    case 'titanCanopy': return { KeyA: 'Pull left', KeyD: 'Pull right' };
    case 'titanLaunch': return { Space: 'Launch' };
    case 'titanClimb': return warp;
    case 'titanBoost': case 'titanEarth':
      return { KeyA: 'Lower', KeyD: 'Higher', Space: f.stage === 'titanEarth' ? 'Enter' : 'Lock' };
    default: return { ...warp, Space: f.showTrajectory ? 'Ship' : 'Map' };
  }
}

export function titanTransferHelp(f) {
  if (f.result === 'Escape fuel short') return 'Center the crossing with A or D. Tap S for a flatter crossing until the remaining fuel covers the return to Earth.';
  if (f.result === 'Ring impact') return 'Tap A six times to center the ship in the Cassini Division. Steepen with W while watching your fuel reserve. Hold course until the countdown ends.';
  if (f.result === 'Missed Titan boost') return 'Tap D four times to center the Titan pass at 1,200 km and press Space before the eight seconds run out.';
  if (f.result === 'Titan shield lost') return 'Hold A or D continuously through the upper haze. Banking slows the ship before peak heating.';
  if (f.result === 'Missed Titan chute') return 'Hold a steady bank and tap Space as soon as the speed falls to 400 m/s. Deploy before reaching 95 km.';
  if (titanTransferCoast(f)) return 'Q and E change time warp. Space switches between the ship and the route map. Warp stops for each maneuver. Distances on the map are compressed.';
  switch (f.stage) {
    case 'saturnBurn': return 'A selects the efficient transfer. D saves 600 days for 700 m/s, leaving less fuel for a steep ring crossing. Press Space to depart Kestrel.';
    case 'cassiniPass': return 'The first tap starts a ten-second approach. Tap A or D to cross the Cassini Division at 119,900 km from Saturn’s center. Outside the gap, ice can destroy the ship. W steepens the crossing to cut damage. S saves fuel for Earth. The ship crosses at zero.';
    case 'titanShield': return 'Hold A or D to bank through the upper haze. Keep banking to shed speed before peak heating. Tap Space at 400 m/s or slower, before descending to 95 km. The chute stays locked at high speed.';
    case 'titanCanopy': return 'Hold A or D to steer the parachute. Center the drift marker to line up the aircraft. Its wings open at 4 km.';
    case 'titanLaunch': return 'Press Space to launch the mothership through Titan’s haze. At orbit, pass behind Titan to pick up speed for Earth.';
    case 'titanClimb': return 'Tap E to accelerate the guided climb or Q to slow down. At orbit, prepare for the Titan flyby.';
    case 'titanBoost': return 'Aim behind Titan. The first A or D tap starts an eight-second approach. Center the pass at 1,200 km to minimize the correction burn. Space locks the pass early.';
    case 'titanEarth': return 'Tap A to lower the pass and D to raise it. Aim for 65 km. Space begins Earth entry. Immediately hold A or D to bank through the heat.';
  }
}

const taps = n => 'Tap ' + (n > 0 ? 'A' : 'D') + ' ×' + Math.abs(n);
const speed = rate => rate < 3600 ? rate + '×' : rate < DAY ? rate / 3600 + 'h/s' : rate / DAY + 'd/s';
const fuel = f => ['Fuel', Math.floor(f.propellant), 'm/s', 'remaining'];

function ringCue(f, p) {
  const { ringOffset, ringAngle, lockStarted } = f;
  const message = !lockStarted ? taps(ringOffset) + ' to center · First tap starts 10 s' :
    ringOffset ? taps(ringOffset) + ' to center in the gap' :
    !p.affordable ? 'Tap S · Save fuel for Earth' :
    p.wear > 0 ? 'Tap W to steepen · Cut ice damage' :
    ringAngle > 24 ? 'Tap S once to save fuel' : 'On target · Hold course through the gap';
  return { message, warning: !p.ready || p.wear > 10, metrics: [
    ['Cross in', p.secondsLeft.toFixed(1), 's', lockStarted ? 'automatic' : 'on first tap', p.secondsLeft < 3 && !p.ready],
    ['Radius', p.radius, 'km', 'aim 119900', !p.inside],
    ['Angle', ringAngle, '°', !p.inside ? 'solid ice' : p.wear ? '−' + p.wear + '% hull' : 'No damage', !p.safe],
    ['Fuel left', p.remaining, 'm/s', p.reserve + ' needed', !p.affordable],
  ] };
}

function descentCue(f, p) {
  const height = ['Height', (p.altitude / 1000).toFixed(1), 'km', p.heat === undefined ? 'release at 4' : 'floor 95'];
  const drift = ['Drift', Math.round(f.titanOffset), 'm', 'aim 0'];
  if (f.stage === 'titanCanopy') {
    const steer = Math.abs(f.titanOffset) > 10;
    return {
      message: steer ? 'Hold ' + (f.titanOffset > 0 ? 'A' : 'D') + ' to center · Release near zero' :
        'On course · A/D steer until wing release',
      warning: false, metrics: [height, drift, ['Sink', p.speed.toFixed(1), 'm/s', 'under canopy'],
        ['Wings in', p.secondsLeft.toFixed(1), 's', 'automatic']],
    };
  }
  return {
    message: p.ready ? 'Space now · Deploy before 95 km' :
      !f.shieldStarted ? 'Hold A or D to bank into the haze' : 'Keep banking · Space at 400 m/s',
    warning: p.heat > 0.9 || p.secondsLeft < 2,
    metrics: [height, ['Speed', Math.ceil(p.speed), 'm/s', 'chute ≤' + TITAN_CHUTE.speed],
      ['Heat', Math.round(p.heat * 100), '%', 'shield', p.heat > 0.9],
      ['Bank', Math.round(f.shieldBank), '°', 'hold A or D']],
  };
}

export function titanTransferInstruments(f) {
  const p = titanTransferPlan(f);
  const { stage } = f;
  if (stage === 'cassiniPass') return ringCue(f, p);
  if (stage === 'titanShield' || stage === 'titanCanopy') return descentCue(f, p);
  if (p.duration) {
    const climb = stage === 'titanClimb';
    const target = climb ? 'Orbit' : p.to[0].toUpperCase() + p.to.slice(1);
    const left = p.duration - f.coastSeconds;
    const eta = left > DAY ? [(left / DAY).toFixed(1), 'd'] :
      left >= 3600 ? [(left / 3600).toFixed(1), 'h'] : [Math.ceil(left), 's'];
    return {
      message: climb ? 'Q/E change warp · Climbing to orbit' :
        'Q/E change warp · Space for ' + (f.showTrajectory ? 'ship' : 'map'),
      warning: false, metrics: [
        ['Warp', speed(p.warp), '', 'Q/E'], [target, ...eta, 'to arrival'],
        ['Flight', Math.floor(p.progress * 100), '%', climb ? 'powered climb' : 'guided coast'], fuel(f),
      ],
    };
  }
  if (p.body) {
    const message = p.ready ? p.timed ? 'Space to lock the Titan boost' : 'Space to enter · Then hold A or D' :
      taps(p.offset) + (p.timed && !f.lockStarted ? ' · First tap starts 8 s' : ' for ' + p.aim + ' km');
    return { message, warning: !p.ready, metrics: [
      [p.timed ? 'Titan' : 'Earth', p.periapsis, 'km', p.aim + ' ±' + p.step + ' km', !p.ready],
      p.timed ? ['Lock in', p.secondsLeft.toFixed(1), 's', f.lockStarted ? 'time left' : 'on first tap'] :
        ['Entry', p.entryBurn, 'm/s', 'equivalent'],
      p.timed ? ['Boost', p.delta, 'm/s', 'turn Δv'] : ['Burn', p.cost, 'm/s', 'correction'],
      ['Left', p.remaining, 'm/s', 'after burn'],
    ] };
  }
  const launch = stage === 'titanLaunch';
  return {
    message: launch ? 'Space to launch into Titan orbit' : 'A saves fuel · D cuts 600 days · Space to launch',
    warning: !p.ready, metrics: [
      launch ? ['Orbit', 1200, 'km', 'Titan'] : ['Saturn', p.days, 'd', f.fastTransfer ? 'fast' : 'efficient'],
      ['Burn', p.cost, 'm/s', launch ? 'ascent' : 'injection'],
      ['Left', p.remaining, 'm/s', 'after burn'], ['Hull', f.condition, '%', 'strength'],
    ],
  };
}
