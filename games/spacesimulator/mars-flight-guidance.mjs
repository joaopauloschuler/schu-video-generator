import { CHUTE, INSERTION, SITE, TURN_HEIGHT, chuteReady, descentFuel, marsLanding } from './mars-flight.mjs';

export function marsFlightLabels({ stage }) {
  switch (stage) {
    case 'marsEntry': return { KeyA: 'Bank left', KeyD: 'Bank right', Space: 'Chute' };
    case 'marsDescent': return {
      KeyW: 'North', KeyA: 'West', KeyS: 'South', KeyD: 'East', KeyQ: 'Down', KeyE: 'Flare', Space: 'Hover',
    };
    case 'marsLift': return { KeyE: 'Launch', Space: 'Turn' };
    case 'marsOrbit': return { Space: 'Insert' };
    default: return {};
  }
}

export function marsFlightHelp({ stage }) {
  switch (stage) {
    case 'marsEntry': return 'The orbiter stays above Mars. Hold A or D to bank the lander through peak heating. A shortens the final approach. The lander levels itself. Press Space below 540 m/s and above 3 km to deploy the parachute.';
    case 'marsChute': return 'The canopy opens in stages. At 480 m the rockets take over. At 42 m the clock waits for you to steer with WASD.';
    case 'marsDescent': return 'Use WASD to move the gold marker into the mint circle. It shows where you will stop if you release the keys. Space brakes and hovers. Q speeds descent. Hold E for the last 8 m to land gently. Save fuel for the climb and docking.';
    case 'marsLift': return 'Hold E to lift off with the core. Above 120 m press Space to turn east and begin the guided climb. The booster shuts down automatically when its tank empties.';
    default: return 'Guidance takes the lander to a 90 × 250 km orbit. At the top of the arc, press Space to circularize and approach the orbiter.';
  }
}

const failures = {
  'Mars shield lost': 'Hold A or D continuously from the start until the shield cools.',
  'Missed parachute': 'Press Space when speed drops to 540 m/s. The parachute needs at least 3 km to slow the lander.',
  'Missed lakebed': 'Steer with WASD until the gold marker rests inside the mint ring. Release the controls to brake.',
  'Hard Mars landing': 'Hold E through the last 8 m to touch down below 2.2 m/s.',
  'Lander tipped': 'Release WASD to brake before landing. Hold Space to hover if you are still drifting.',
  'Descent fuel depleted': 'Hover used the remaining descent fuel. Steer into the ring first and save the flare for the last 8 m.',
  'Left lakebed': 'Stay within 85 m of the landing site. W flies north and A flies west toward the target.',
  'Launch failed': 'Keep E held from liftoff. Press Space above 120 m to start the guided turn.',
};

export const marsFlightReport = flight => failures[flight.result] ?? marsFlightHelp(flight);

function entryInstruments(flight) {
  const { speed, heat, altitude, bank } = flight;
  const ready = chuteReady(flight);
  const warning = heat > 0.9 || altitude < 5000;
  let message;
  if (ready) message = 'Space now · Deploy parachute above 3 km';
  else if (speed <= 900) message = 'Leveling · Space for chute at 540 m/s';
  else if (speed < 2300) message = 'Shield cooling · Keep banking for drag';
  else message = 'Hold A or D to bank · Keep heat under 100%';
  return { message, warning, metrics: [
    ['Height', (altitude / 1000).toFixed(1), 'km', 'Above 3 km', altitude < 5000],
    ['Speed', Math.ceil(speed), 'm/s', '≤ ' + CHUTE.speed],
    ['Heat', Math.floor(heat * 100), '%', 'Shield', heat > 0.9],
    ['Bank', Math.round(bank), '°', ready ? 'Chute ready' : 'A / D'],
  ] };
}

const fuel = flight => ['Fuel', Math.floor(flight.landerFuel), 'm/s', 'Lander Δv'];

function chuteInstruments(flight) {
  const { speed, altitude, throttle } = flight;
  const message = throttle ? 'Retro burn · Take control at 42 m' : 'Chute open · Auto burn at 480 m';
  return { message, warning: false, metrics: [
    ['Height', Math.round(altitude), 'm', 'Lakebed'],
    ['Speed', Math.round(speed), 'm/s', throttle ? 'Braking' : 'Canopy'],
    ['Engine', Math.round(throttle * 100), '%', 'Auto'], fuel(flight),
  ] };
}

function descentInstruments(flight) {
  const { drift, sink, clearance, stopX, stopY, offset } = marsLanding(flight);
  const outside = Math.hypot(stopX, stopY) > SITE.offset - 1;
  const low = clearance < 8, fast = sink > SITE.sink;
  const spare = descentFuel(flight);
  const warning = (low && (fast || drift > SITE.drift || outside)) || spare < 20;
  let message;
  if (outside) {
    // Finish one axis before handing the pilot the next key.
    const key = Math.abs(stopY) > 2.5 ? (stopY > 0 ? 'S' : 'W') : (stopX > 0 ? 'A' : 'D');
    message = 'Hold ' + key + ' toward ring · ' + (low ? 'Hold E to flare' : 'Space to hover');
  } else if (low && drift > SITE.drift) message = 'Hold Space to stop drift and hover';
  else if (low) message = 'Release WASD · Hold E to land softly';
  else message = 'Release WASD · E at 8 m';
  return { message, warning, metrics: [
    ['Radar', Math.max(0, clearance).toFixed(1), 'm', 'E at 8 m'],
    ['Ring', offset.toFixed(1), 'm', '≤ ' + SITE.offset + ' m', low && offset > SITE.offset],
    ['Sink', sink.toFixed(1), 'm/s', '≤ ' + SITE.sink + ' m/s', low && fast],
    low ? ['Drift', drift.toFixed(1), 'm/s', '≤ ' + SITE.drift + ' m/s', drift > SITE.drift] :
      ['Fuel', Math.floor(spare), 'm/s', 'Descent Δv', spare < 20],
  ] };
}

export function marsFlightInstruments(flight) {
  if (flight.stage === 'marsEntry') return entryInstruments(flight);
  if (flight.stage === 'marsChute') return chuteInstruments(flight);
  if (flight.stage === 'marsDescent') return descentInstruments(flight);
  const { stage, altitude, climb, speed, throttle, boostBurn } = flight;
  const lifting = stage === 'marsLift';
  let message;
  if (lifting) message = altitude >= TURN_HEIGHT ? 'Press Space to turn east' : 'Hold E to launch · Space at 120 m';
  else if (stage === 'marsOrbit') message = 'Space to insert · Burn ' + INSERTION + ' m/s';
  else message = throttle ? 'Guided climb · Heading east' : 'Coasting to 250 km';
  return { message, warning: lifting && boostBurn > 0 && !throttle, metrics: [
    ['Height', lifting ? Math.floor(altitude) : (altitude / 1000).toFixed(1), lifting ? 'm' : 'km', lifting ? '↑ 120 m' : '250 km'],
    [lifting ? 'Climb' : 'Speed', lifting ? climb.toFixed(1) : Math.round(speed), 'm/s', lifting ? 'E to lift' : 'Orbital'],
    ['Engine', Math.round(throttle * 100), '%', lifting ? 'Booster' : 'Guidance'], fuel(flight),
  ] };
}
