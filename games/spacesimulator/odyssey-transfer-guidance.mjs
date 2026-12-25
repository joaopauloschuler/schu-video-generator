import {
  MIN_INBOUND, MIN_OUTBOUND, transferCoast, transferNode, transferPlan,
} from './odyssey-transfer.mjs';

export const transferHelp =
  'Tap W for a faster, costlier burn or S to save fuel. A moves the burn earlier and D later. Aim for the gold window. Space skips to the burn and starts the coast. Tap Q or E to change time warp and Space to switch between the ship and the chart. Time stops on arrival. Press Space to capture at the Moon or start Earth entry.';

export function transferLabels(flight) {
  const action = transferNode(flight) ? 'Burn' : transferCoast(flight) ?
    (flight.showTrajectory ? 'Ship' : 'Map') : flight.homebound ? 'Enter' : 'Capture';
  return {
    KeyA: 'Earlier burn', KeyD: 'Later burn', KeyW: 'More delta-v', KeyS: 'Less delta-v',
    KeyQ: 'Slower', KeyE: 'Faster', Space: action,
  };
}

function nodeCue(flight, plan) {
  const { homebound, propellant, transferReserve } = flight;
  const { delay, duration, error, window, cost, remaining, injection, taps, affordable, aligned, ready } = plan;
  const minimum = (homebound ? MIN_INBOUND : MIN_OUTBOUND) + transferReserve;
  const destination = homebound ? 'Earth' : 'Moon';
  const eta = ((delay + duration) / 3600).toFixed(1);
  let action;
  if (propellant < minimum) action = 'Need ' + Math.ceil(minimum - propellant) + ' more m/s · Retry';
  else if (!affordable) action = 'Tap S to save fuel';
  else if (!aligned) action = 'Tap ' + (taps > 0 ? 'D' : 'A') + ' ×' + Math.abs(taps) + ' to align';
  else action = 'Aligned · Space to burn';
  const miss = aligned ? Math.round(Math.abs(error)) : Math.ceil(Math.abs(error));
  return {
    message: destination + ' in ' + eta + ' h · ' + action, warning: !ready,
    metrics: [
      ['Delay', homebound ? delay / 3600 : delay, homebound ? 'h' : 's', homebound ? 'A/D ±1 h' : 'A/D ±12 s'],
      ['Burn', injection, 'm/s', 'W/S Δv'],
      ['Miss', miss < 100000 ? miss : Math.round(miss / 1000) + 'k', 'km', '≤' + window + ' km', !aligned],
      ['Total', cost, 'm/s', Math.floor(remaining) + ' left', !affordable],
    ],
  };
}

export function transferInstruments(flight) {
  const plan = transferPlan(flight);
  if (transferNode(flight)) return nodeCue(flight, plan);
  const { warp, duration, capture, moonDistance, earthDistance } = plan;
  const { homebound, transferTime, propellant, showTrajectory } = flight;
  const coast = transferCoast(flight);
  const seconds = duration - transferTime;
  const hours = seconds >= 3600 && warp > 60;
  const message = coast ? 'Q/E change warp · Space for ' + (showTrajectory ? 'ship' : 'map') :
    homebound ? 'Entry corridor · Space for assisted reentry' : 'Space to capture · ' + capture + ' m/s';
  return { message, warning: false, metrics: [
    ['Warp', coast ? warp + '×' : 'Hold', '', coast ? 'Q/E' : 'Space'],
    ['Arrival', hours ? (seconds / 3600).toFixed(1) : Math.ceil(seconds), hours ? 'h' : 's', homebound ? 'entry' : 'capture'],
    [homebound ? 'Earth' : 'Moon', Math.round(homebound ? earthDistance : moonDistance), 'km', 'to center'],
    ['Fuel', Math.floor(propellant), 'm/s', homebound ? 'Δv' : '−' + capture + ' next'],
  ] };
}
