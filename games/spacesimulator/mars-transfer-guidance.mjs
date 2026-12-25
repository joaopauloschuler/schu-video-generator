import {
  DAY, MIN_MARS_INBOUND, MIN_MARS_OUTBOUND, marsTransferCoast, marsTransferNode, marsTransferPlan, marsTransferTrim,
} from './mars-transfer.mjs';

/** Stage-specific controls for the flight buttons and recorder. */
export function marsTransferLabels(flight) {
  if (marsTransferNode(flight)) return {
    KeyA: 'Earlier', KeyD: 'Later', KeyW: 'Faster flight', KeyS: 'Save fuel', Space: 'Burn',
  };
  if (marsTransferTrim(flight)) return { KeyA: 'Lower pass', KeyD: 'Raise pass', Space: 'Trim' };
  if (marsTransferCoast(flight)) return {
    KeyQ: 'Slower', KeyE: 'Faster', Space: flight.showTrajectory ? 'Ship' : 'Map',
  };
  return { Space: flight.homebound ? 'Enter' : 'Capture' };
}

export function marsTransferHelp(flight) {
  if (marsTransferNode(flight)) return 'The gold ring marks the planet at arrival. Tap W for a faster flight or S to save fuel. A and D move launch by one day within the selected window. Center the diamond to save on the midcourse burn. Space skips the wait and fires the engines.';
  if (marsTransferTrim(flight)) return 'Warp has stopped. A lowers the pass and D raises it. Each pulse changes periapsis by 5 km and costs 5 m/s, plus the course correction for an early or late launch. Aim inside the gold band. Space fires once and resumes the coast.';
  if (marsTransferCoast(flight)) return 'Q slows time warp and E speeds it up. Space switches between ship and map. Warp stops for the midcourse correction and again at arrival.';
  return flight.homebound ? 'Press Space for Earth entry. Immediately hold A or D to limit heating until 15 km.' :
    'Press Space for assisted aerocapture at Mars. The orbiter will use the atmosphere to slow down.';
}

const taps = count => 'Tap ' + (count > 0 ? 'D' : 'A') + ' ×' + Math.abs(count);

function launchCue(flight, plan) {
  const minimum = (flight.homebound ? MIN_MARS_INBOUND : MIN_MARS_OUTBOUND) + flight.transferReserve;
  let message;
  if (flight.propellant < minimum) message = 'Need ' + Math.ceil(minimum - flight.propellant) + ' more m/s · Retry';
  else if (!plan.ready && plan.taps) message = taps(plan.taps) + ' to center launch · W/S change burn';
  else if (!plan.affordable) message = 'Low reserve · Tap S to save fuel';
  else if (plan.taps) message = taps(plan.taps) + ' to save fuel or Space to burn';
  else message = 'Window centered · Space to burn';
  return { message, warning: !plan.ready, metrics: [
    ['Wait', (plan.delay / DAY).toFixed(1), 'd', 'A/D ±1 d'],
    ['Burn', plan.injection, 'm/s', 'W/S Δv'],
    ['Coast', Math.round(plan.duration / DAY), 'd', flight.burnIndex ? 'Fast ' + flight.burnIndex : 'Hohmann'],
    ['Total', plan.cost, 'm/s', Math.floor(plan.remaining) + ' left', !plan.affordable],
  ] };
}

function trimCue(flight, plan) {
  const { aim, corridor, periapsis, ready, inside, affordable, trim, remaining, course } = plan;
  const message = ready ? 'Pass in corridor · Space to correct course' :
    taps(plan.trimTaps) + (affordable ? ' to aim for the corridor' : ' to protect the reserve');
  return { message, warning: !ready, metrics: [
    ['Pass', periapsis, 'km', (aim - corridor) + '–' + (aim + corridor) + ' km', !inside],
    ['Course', course, 'm/s', 'launch drift'],
    ['Trim', trim - course, 'm/s', 'A/D ±5 km'],
    ['Burn', trim, 'm/s', Math.floor(remaining) + ' left', !affordable],
  ] };
}

function range(km) {
  if (km >= 1e6) return [(km / 1e6).toFixed(1), 'Mkm'];
  if (km >= 1e4) return [Math.round(km / 1000) + 'k', 'km'];
  return [Math.round(km), 'km'];
}

export function marsTransferInstruments(flight) {
  const plan = marsTransferPlan(flight);
  if (marsTransferNode(flight)) return launchCue(flight, plan);
  if (marsTransferTrim(flight)) return trimCue(flight, plan);
  const { homebound, propellant, transferTime, showTrajectory } = flight;
  const { duration, midpoint, warp, periapsis, marsDistance, earthDistance } = plan;
  const coast = marsTransferCoast(flight);
  const first = transferTime < midpoint;
  const remaining = (first ? midpoint : duration) - transferTime;
  const speed = warp === 1 ? '1×' : warp === 3600 ? '1h/s' : (warp / DAY) + 'd/s';
  const message = coast ? 'Q/E change warp · Space for ' + (showTrajectory ? 'ship' : 'map') :
    homebound ? 'Space for Earth entry · Then bank with A or D' : 'Space for assisted Mars capture';
  const eta = remaining > DAY ? [(remaining / DAY).toFixed(1), 'd'] :
    remaining > 3600 ? [(remaining / 3600).toFixed(1), 'h'] : [Math.ceil(remaining), 's'];
  return { message, warning: false, metrics: [
    ['Warp', coast ? speed : 'Hold', '', coast ? 'Q/E' : 'Space'],
    coast ? [first ? 'Trim' : 'Arrival', ...eta, 'until hold'] : ['Pass', periapsis, 'km', 'periapsis'],
    [homebound ? 'Earth' : 'Mars', ...range(homebound ? earthDistance : marsDistance), 'to center'],
    ['Fuel', Math.floor(propellant), 'm/s', first ? '−' + plan.trim + ' next' : 'Δv'],
  ] };
}
