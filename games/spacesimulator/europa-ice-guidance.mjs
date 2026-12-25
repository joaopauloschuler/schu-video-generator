import { EUROPA_TURN, ICE_SITE, iceDescentFuel, iceLanding } from './europa-ice.mjs';
import { SHELL_DEPTH, WINCH_SLOW, iceRoute } from './europa-bore.mjs';

export function europaIceLabels({ stage }) {
  switch (stage) {
    case 'europaDescent': return { KeyA: 'West', KeyD: 'East', KeyW: 'North', KeyS: 'South',
      KeyQ: 'Down', KeyE: 'Thrust', Space: 'Hover' };
    case 'europaLanded': return { Space: 'Deploy' };
    case 'iceMelt': return { KeyA: 'Melt left', KeyD: 'Melt right', KeyE: 'Straight' };
    case 'iceWinch': return { KeyE: 'Haul', KeyQ: 'Ease' };
    case 'europaLift': return { KeyE: 'Launch', Space: 'Turn' };
    case 'europaOrbit': return { Space: 'Insert' };
    default: return {};
  }
}

const failures = {
  'Fractured ice': 'Use WASD to move the gold diamond inside the ring. Release the stick to brake.',
  'Hard ice landing': 'Hold E from 9 m down. The rockets need time to reduce the sink rate below 1.8 m/s.',
  'Skidded on ice': 'Release WASD as soon as the diamond is in the ring. Hold Space to stop and hover.',
  'Ice descent fuel depleted': 'Hover spends fuel. Save the long E burn for the last 9 m.',
  'Left ice field': 'Stay within 75 m of the landing site. D steers east and W steers north.',
  'Rock strike': 'Start the turn earlier. A and D both steer and melt. Keep clear of the orange edges.',
  'Cryobot overheated': 'Release all keys when heat reaches 75%. Let the probe cool before you continue.',
  'Cable snapped': 'Hold Q to slow the winch and ease tension on bends. Release both keys to rest the line.',
  'Europa launch failed': 'Hold E until you clear 90 m, then press Space for the turn.',
};

export function europaIceHelp({ stage, result }) {
  if (failures[result]) return failures[result];
  switch (stage) {
    case 'europaDescent': return 'No air for a parachute. Use WASD to steer the gold stopping marker into the ring. Release to brake. Space hovers and Q descends faster. Hold E for thrust over the last 9 m.';
    case 'europaLanded': return 'Press Space to deploy the nuclear-powered cryobot. Its heated nose melts through six kilometres of ice. The cutaway enlarges the probe and its tether.';
    case 'iceMelt': return 'A melts left, D melts right and E melts straight. Pass the orange rock lenses on the open side. Release all keys to cool at 75% heat. One second of melting advances a day.';
    case 'iceWinch': return 'The vial follows your bore back to the lander. Hold E for speed on straight runs and Q for low tension around bends. Release to stop and ease tension. The cable snaps at 100%.';
    case 'europaLift': return 'The sealed vial is aboard. Hold E to launch, then press Space above 90 m to turn into the guided climb.';
    default: return 'The lander climbs to a 15 × 100 km orbit. At the top, press Space to match the orbiter’s speed and begin docking.';
  }
}

function landing(flight) {
  const { clearance, drift, sink, stopX, stopY, offset } = iceLanding(flight);
  const low = clearance <= 9, fast = sink > ICE_SITE.sink, sliding = drift > ICE_SITE.drift;
  const outside = Math.hypot(stopX, stopY) > ICE_SITE.offset - 1.5;
  const key = Math.abs(stopX) > 3 ? (stopX < 0 ? 'D' : 'A') : (stopY < 0 ? 'W' : 'S');
  const spare = iceDescentFuel(flight);
  const message = outside ? 'Hold ' + key + ' toward ring · ' + (low ? 'Hold E for thrust' : 'Space hovers') :
    low && sliding ? 'Hold Space to cancel drift' : low ? 'Hold E for a soft landing' : 'Release WASD · E at 9 m';
  return { message, warning: (low && (fast || sliding || outside)) || spare < 10, metrics: [
    ['Radar', Math.max(0, clearance).toFixed(1), 'm', 'E at 9 m'],
    ['Ring', offset.toFixed(1), 'm', '≤ ' + ICE_SITE.offset + ' m', low && offset > ICE_SITE.offset],
    ['Sink', sink.toFixed(1), 'm/s', '≤ ' + ICE_SITE.sink, low && fast],
    low ? ['Drift', drift.toFixed(1), 'm/s', '≤ ' + ICE_SITE.drift, sliding] :
      ['Fuel', Math.floor(spare), 'm/s', 'Descent Δv', spare < 10],
  ] };
}

const depth = flight => ['Depth', (flight.iceDepth / 1000).toFixed(2), 'km', 'Below ice'];
const percent = value => Math.floor(value * 100);

function melting(flight) {
  const { lens, steer } = iceRoute(flight);
  const { probeHeat, iceDepth, iceX } = flight;
  const hot = probeHeat >= 0.75;
  const cool = hot || (!flight.melting && probeHeat > 0.25);
  const key = steer > 0 ? 'D' : 'A';
  const message = cool ? 'Release all keys · Cool below 25%' : steer ?
    'Hold ' + key + ' past rock · Release to cool' : 'Hold E straight · Release at 75% heat';
  return { message, warning: hot, metrics: [
    depth(flight), ['Heat', percent(probeHeat), '%', 'Cool at 75%', hot],
    ['Offset', Math.round(iceX), 'm', steer ? key + ' to steer' : 'Clear'],
    lens ? ['Rock', Math.max(0, Math.ceil(lens.depth - iceDepth)), 'm', 'To center'] :
      ['Ocean', Math.ceil(SHELL_DEPTH - iceDepth), 'm', 'To water'],
  ] };
}

function winching(flight) {
  const { tension, winchRate, iceDepth } = flight;
  const warning = tension >= 0.65;
  const ease = warning || (winchRate <= WINCH_SLOW && tension > 0.2);
  const message = ease ? 'Hold Q to ease tension · Release to stop' : 'Hold E to haul · Q eases tension';
  return { message, warning, metrics: [
    depth(flight), ['Tension', percent(tension), '%', 'Q at 65%', warning],
    ['Winch', !winchRate ? 'Idle' : winchRate === WINCH_SLOW ? 'Slow' : 'Fast', '', 'Q / E'],
    ['Vial', percent(1 - iceDepth / SHELL_DEPTH), '%', 'Retrieved'],
  ] };
}

export function europaIceInstruments(flight) {
  const { stage, altitude, speed, climb, landerFuel, throttle } = flight;
  if (stage === 'europaDescent') return landing(flight);
  if (stage === 'iceMelt') return melting(flight);
  if (stage === 'iceWinch') return winching(flight);
  const fuel = ['Fuel', Math.floor(landerFuel), 'm/s', 'Lander Δv'];
  if (stage === 'europaLanded') return { message: 'Space to deploy the nuclear cryobot', warning: false, metrics: [
    ['Ice', SHELL_DEPTH / 1000, 'km', 'To ocean'], ['Sink', flight.iceSink.toFixed(1), 'm/s', 'At landing'],
    ['Drift', flight.iceDrift.toFixed(1), 'm/s', 'At landing'], fuel,
  ] };
  const lifting = stage === 'europaLift';
  const message = lifting ? altitude >= EUROPA_TURN ? 'Press Space to turn east' : 'Hold E to launch · Space at 90 m' :
    stage === 'europaOrbit' ? 'Space to match orbit · Prepare to dock' : throttle ? 'Guided climb · Vial secure' : 'Coasting to 100 km';
  return { message, warning: lifting && flight.boostBurn > 0 && !throttle, metrics: [
    lifting ? ['Height', Math.floor(altitude), 'm', '↑ 90 m'] : ['Height', (altitude / 1000).toFixed(1), 'km', '100 km'],
    lifting ? ['Climb', climb.toFixed(1), 'm/s', 'E to lift'] : ['Speed', Math.round(speed), 'm/s', 'Orbital'],
    ['Engine', percent(throttle), '%', lifting ? 'Booster' : 'Guidance'], fuel,
  ] };
}
