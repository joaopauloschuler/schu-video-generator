import { DAY, europaTransferCoast, europaTransferPlan } from './europa-transfer.mjs';

/** Every tour command is a single pulse, including the timed Ganymede passes. */
export function europaTransferLabels(flight) {
  const { stage } = flight;
  if (europaTransferCoast(flight)) return {
    KeyQ: 'Slower', KeyE: 'Faster', Space: flight.showTrajectory ? 'Ship' : 'Map',
  };
  if (stage === 'europaCapture') return { Space: 'Capture' };
  if (stage === 'approachBelt' || stage === 'escapeBelt') {
    return { KeyA: 'Save fuel', KeyD: 'Less dose', Space: 'Cross' };
  }
  const axes = { KeyA: 'Lower pass', KeyD: 'Raise pass' };
  if (stage === 'venusAim') return { ...axes, KeyW: 'Faster', KeyS: 'Save fuel', Space: 'Launch' };
  return { ...axes, Space: stage === 'terraAim' ? 'Enter' : stage === 'earthAim' ? 'Burn' : 'Lock' };
}

export function europaTransferHelp(flight) {
  const { stage, homebound } = flight;
  if (flight.result === 'Missed Ganymede') return 'The pass missed the corridor. Restart the leg. The first A or D tap starts eight seconds of steering. Center the diamond with ' + (homebound ? 'D' : 'A') + ' and press Space to lock.';
  if (stage === 'europaCapture') return 'Press Space to brake into orbit around Europa. The remaining orbiter fuel must carry you back to Earth.';
  if (stage === 'terraAim') return 'A lowers the pass and D raises it. Center the diamond for a 65 km pass. Press Space to enter the atmosphere, then hold A or D immediately to bank until 15 km.';
  if (europaTransferCoast(flight)) return 'Tap Q or E to change time warp. Space switches between the ship and the route map. Warp stops for the next maneuver. The map compresses distances along the guided route.';
  if (stage === 'approachBelt' || stage === 'escapeBelt') return 'Jupiter’s radiation damages the hull. A selects a shorter path through the belts. D spends fuel to climb above them. Check the predicted damage and the fuel left for Earth. Space commits to the crossing.';
  if (stage === 'ganymedeBrake' || stage === 'ganymedeBoost') {
    const side = homebound ? 'behind Ganymede to gain speed' : 'ahead of Ganymede to shed speed';
    return 'Steer ' + side + '. The first A or D tap starts an eight-second approach. A lowers the pass and D raises it. Get inside the gold band before time runs out. Space locks the pass early.';
  }
  const venus = stage === 'venusAim';
  return 'Plan a gravity assist at ' + (venus ? 'Venus' : 'Earth') + '. A lowers the pass and D raises it. Center the diamond to save on the correction burn. ' +
    (venus ? 'W cuts 240 days off the Jupiter leg for 450 m/s. S saves fuel. ' : '') +
    'Press Space to fly the guided leg. The chart enlarges the pass altitude.';
}

const title = name => name[0].toUpperCase() + name.slice(1);
const taps = offset => 'Tap ' + (offset > 0 ? 'A' : 'D') + ' ×' + Math.abs(offset);
const warp = rate => rate === 1 ? '1×' : rate < DAY ? rate / 3600 + 'h/s' : rate / DAY + 'd/s';

function coastCue(flight, plan) {
  const { from, to, route, pass, duration, progress } = plan;
  const left = duration - flight.coastSeconds;
  const eta = left > DAY ? [(left / DAY).toFixed(1), 'd'] :
    left > 3600 ? [(left / 3600).toFixed(1), 'h'] : [Math.ceil(left), 's'];
  const message = 'Q/E change warp · Space for ' + (flight.showTrajectory ? 'ship' : 'map');
  return { message, warning: false, metrics: [
    ['Warp', warp(plan.warp), '', 'Q/E'],
    [title(to), ...eta, 'from ' + title(from)],
    route ? ['Radiation', route.wear, '%', 'hull loss', route.wear > 12] :
      pass ? ['Turn', (pass.angle * 180 / Math.PI).toFixed(1), '°', 'gravity assist'] :
        ['Flight', Math.floor(progress * 100), '%', 'guided coast'],
    route ? ['Hull', Math.floor(flight.condition), '%', route.name] :
      ['Fuel', Math.floor(flight.propellant), 'm/s', 'remaining'],
  ] };
}

function beltCue(plan) {
  const { route, affordable, safe, cost, remaining, reserve } = plan;
  const message = !affordable ? 'Tap A to protect the fuel for Earth' :
    !safe ? 'Radiation too high · Tap D to protect the hull' :
      'A saves fuel · D cuts radiation · Space to cross';
  return { message, warning: !plan.ready, metrics: [
    ['Path', route.name, '', route.hours + ' hours'],
    ['Radiation', route.wear, '%', 'hull loss', !safe || route.wear > 12],
    ['Burn', cost, 'm/s', 'A/D route'],
    ['Left', remaining, 'm/s', reserve + ' needed', !affordable],
  ] };
}

function passCue(flight, plan) {
  const { stage, fastTransfer, lockStarted } = flight;
  const { offset, aim, step, ready, timed, periapsis, cost, secondsLeft, delta } = plan;
  const venus = stage === 'venusAim';
  const action = venus ? 'launch' : timed ? 'lock' : stage === 'terraAim' ? 'enter · Then bank with A or D' : 'burn';
  const message = ready ? 'Space to ' + action : timed && !lockStarted ?
    taps(offset) + ' · First tap starts 8 s' :
    taps(offset) + ' for ' + aim + ' km' + (venus ? ' · W/S flight time' : '');
  const range = (aim - step) + '–' + (aim + step) + ' km';
  const timer = secondsLeft.toFixed(1);
  return { message, warning: !ready, metrics: [
    [title(plan.body), periapsis, 'km', range, !ready],
    timed ? ['Lock', timer, 's', lockStarted ? 'time left' : 'on A/D', secondsLeft <= 3] :
      venus ? ['Jupiter', fastTransfer ? 720 : 960, 'd', fastTransfer ? 'W · fast' : 'S · cruise'] :
      stage === 'terraAim' ? ['Entry', plan.entryBurn, 'm/s', 'equivalent'] :
        ['Turn', (plan.angle * 180 / Math.PI).toFixed(1), '°', 'gravity assist'],
    delta ? [timed ? flight.homebound ? 'Gain' : 'Shed' : 'Assist', delta, 'm/s', timed ? 'Ganymede' : 'turn Δv'] :
      ['Target', aim, 'km', 'A/D ±5 km'],
    ['Burn', cost, 'm/s', plan.remaining + ' left'],
  ] };
}

export function europaTransferInstruments(flight) {
  const plan = europaTransferPlan(flight);
  if (europaTransferCoast(flight)) return coastCue(flight, plan);
  if (plan.route) return beltCue(plan);
  if (plan.body) return passCue(flight, plan);
  return { message: 'Space to brake into Europa orbit', warning: false, metrics: [
    ['Moon', 'Europa', '', 'orbit ahead'],
    ['Capture', plan.cost, 'm/s', 'braking'],
    ['Hull', Math.floor(flight.condition), '%', 'after belts'],
    ['Left', plan.remaining, 'm/s', 'for Earth'],
  ] };
}
