import { cargoMetrics, lunarProjection } from './lunar.mjs';
import { lunarInstruments, lunarReport } from './lunar-guidance.mjs';
import { CIRCULARIZE, DEPLOY_TIME, TURN_HEIGHT, lunarPlan, roverTarget, roving } from './odyssey-lunar.mjs';

export function lunarVisitLabels(flight) {
  switch (flight.stage) {
    case 'moonSite': return { KeyA: 'Echo Plain', KeyD: 'Dawn Rim', Space: 'Land' };
    case 'lunar': return { KeyW: 'North', KeyS: 'South', KeyA: 'West', KeyD: 'East',
      KeyQ: 'Hold rate', KeyE: 'Lift', Space: 'Stop' };
    case 'moonLanded': return { Space: 'Rover' };
    case 'moonLift': return { KeyE: 'Launch', Space: 'Turn' };
    case 'moonClimb': return {};
    case 'moonOrbit': return { Space: 'Insert' };
    default: return { KeyW: 'Drive', KeyS: 'Reverse', KeyA: 'Turn left', KeyD: 'Turn right',
      Space: 'Brake' };
  }
}

export function lunarVisitHelp(flight) {
  switch (flight.stage) {
    case 'moonSite': return 'A picks Echo Plain for a longer, smoother drive. D picks Dawn Rim for a shorter, rougher route in low sun. Space starts the descent. The budget protects the fuel needed for landing, ascent and Earth return.';
    case 'lunar': return 'Hold Q to keep your sink rate. E adds lift, even over Q. Use WASD to steer toward the mint ring and Space to stop horizontal drift. The cross predicts touchdown in free fall. Aim for 1 m/s or less to protect the gear.';
    case 'moonLift': return 'Hold E to climb. Once clear of the pad at ' + TURN_HEIGHT + ' m, press Space to turn toward orbit. The booster shuts down automatically when its tank empties.';
    case 'moonClimb':
    case 'moonOrbit': return 'The flight computer guides the climb. At the top of the arc, press Space to circularize at 100 km and plan the Earth transfer.';
    default: return 'Space deploys the rover. Turn with A and D, drive with W and reverse with S. You can turn in place. Ease off W on steep slopes to protect the suspension. Hold Space to brake inside the gold circle and plant the seismic station. Drive back and hold Space near the lander to board.';
  }
}

export function lunarVisitReport(flight) {
  return flight.stage === 'lunar' ? lunarReport(flight) :
    'The lander fell back to the pad. Hold E until you reach ' + TURN_HEIGHT + ' m and press Space to start the turn.';
}

function siteInstruments(flight) {
  const { site, required, ready, margin } = lunarPlan(flight);
  const action = !flight.kit ? 'Load kit at Kestrel' : ready ? 'Space to descend' :
    flight.lunarSite ? 'A for cheaper site' : 'Retry from Kestrel';
  return { message: 'A/D · ' + site.name + ' · ' + action, warning: !ready, metrics: [
    ['Descent', site.burn, 'm/s', flight.lunarSite ? 'Low sun' : 'High sun'],
    ['Rover', Math.round(Math.hypot(site.x, site.y)), 'm', flight.lunarSite ? 'Rough' : 'Gentle'],
    ['Budget', required, 'm/s', 'Incl. return'],
    ['Spare', Math.floor(margin), 'm/s', 'After return', margin < 0],
  ] };
}

function roverInstruments(flight) {
  const target = roverTarget(flight);
  const { roverSpeed, stationInstalled, grade, condition } = flight;
  const degrees = Math.round(target.turn * 180 / Math.PI);
  const gradeAngle = Math.round(Math.atan(grade) * 180 / Math.PI);
  const rough = Math.abs(grade) > 0.55 && roverSpeed > 5;
  let message;
  if (flight.elapsed - flight.deployedAt < DEPLOY_TIME) message = 'Unfolding the rover';
  else if (target.stopping || target.inside) message = 'Hold Space to brake and ' + (stationInstalled ? 'board' : 'plant station');
  else if (Math.abs(degrees) > 3) message = 'Turn ' + (degrees > 0 ? 'D ↻' : 'A ↺') + ' ' + Math.abs(degrees) + '° · W to drive';
  else if (rough) message = 'Steep slope · Ease off W below 5 m/s';
  else message = 'W toward ' + (stationInstalled ? 'lander' : 'gold beacon') + ' · Space to brake';
  return { message, warning: rough, metrics: [
    [stationInstalled ? 'Lander' : 'Survey', target.distance.toFixed(1), 'm', '≤ ' + target.radius + ' m'],
    ['Speed', roverSpeed.toFixed(1), 'm/s', 'W / S'],
    ['Slope', gradeAngle, '°', rough ? 'Slow down' : 'Terrain', rough],
    ['Condition', Math.round(condition), '%', stationInstalled ? 'Station on' : 'Kit aboard', flight.elapsed - flight.lastBump < 1],
  ] };
}

function launchInstruments(flight) {
  const { stage, altitude, climb, speed, throttle, propellant, boostBurn } = flight;
  const lifting = stage === 'moonLift';
  const turning = lifting && altitude >= TURN_HEIGHT;
  const orbit = stage === 'moonOrbit';
  const message = lifting ? (turning ? 'Space now · Turn toward orbit' : 'Hold E to launch · Space at ' + TURN_HEIGHT + ' m') :
    orbit ? 'Space to circularize · ' + CIRCULARIZE + ' m/s' : throttle ? 'Guided turn · Climbing east' : 'Coasting to 100 km';
  return { message, warning: lifting && boostBurn > 0 && !throttle, metrics: [
    ['Height', lifting ? Math.floor(altitude) : (altitude / 1000).toFixed(1), lifting ? 'm' : 'km', lifting ? '↑ ' + TURN_HEIGHT + ' m' : '100 km'],
    [lifting ? 'Climb' : 'Speed', lifting ? climb.toFixed(1) : Math.round(speed), 'm/s', lifting ? 'E to lift' : 'Orbital'],
    ['Engine', Math.round(throttle * 100), '%', orbit ? 'Insert' : lifting ? 'Booster' : 'Guidance'],
    ['Fuel', Math.floor(propellant), 'm/s', 'Δv left'],
  ] };
}

export function lunarVisitInstruments(flight, projection) {
  if (flight.stage === 'moonSite') return siteInstruments(flight);
  if (flight.stage === 'lunar') {
    const cue = lunarInstruments(flight, projection ?? lunarProjection(flight));
    if (!flight.descending) cue.message = 'Hold Q to start · Tap ' + (flight.lunarSite ? 'A' : 'W') + ' to aim';
    return cue;
  }
  if (roving(flight)) return roverInstruments(flight);
  if (flight.stage !== 'moonLanded') return launchInstruments(flight);
  const { sink, drift, offset } = cargoMetrics(flight);
  return { message: 'Touchdown · Space to deploy rover', metrics: [
    ['Offset', offset.toFixed(1), 'm', 'From center'],
    ['Sink', sink.toFixed(2), 'm/s', 'At landing'],
    ['Drift', drift.toFixed(2), 'm/s', 'At landing'],
    ['Condition', Math.round(flight.condition), '%', 'Kit aboard'],
  ] };
}
