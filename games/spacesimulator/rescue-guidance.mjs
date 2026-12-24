export const rescueHelp =
  'Q takes the fast route with 134 seconds of oxygen and 39 m/s of fuel left at Lark. E saves fuel for docking but leaves 53 seconds. Wait for the amber arc on the lower orbit, then tap E to arm the climb. Tap Space when Match opens to brake into formation. Dock manually before oxygen or fuel runs out.';

export const rescueResults = {
  'Early transfer': 'The climb would miss Lark. Coast until the transfer window opens, then press E.',
  'Missed transfer': 'You passed the transfer point. Press E during the amber arc to arm the climb.',
  'Flyby': 'You swept past Lark. Press Space in the Match window to cancel relative velocity.',
  'Oxygen depleted': 'Lark ran out of oxygen. Choose the fast orbit with Q for more time at the port.',
  'Fuel depleted': 'Docking thrusters exhausted. Coast between burns or choose the economy orbit with E.',
  'Rescued': 'Docking confirmed. The airlock is open and Lark’s crew is safe.',
};

function oxygenClock(seconds) {
  const total = Math.ceil(seconds);
  return Math.floor(total / 60) + ':' + String(total % 60).padStart(2, '0');
}

export function approachBudget(flight) {
  return `O₂ ${oxygenClock(flight.oxygen)} · Δv ${flight.fuel.toFixed(1)} m/s`;
}

export function rescueInstruments(flight, state) {
  const { distance, relative, plan, warp, times, windowOpen } = state;
  const { stage, elapsed, fuel, oxygen, armed } = flight;
  const countdown = end => Math.max(0, end - elapsed).toFixed(1) + ' s';
  let message;
  if (!elapsed) message = 'Drop into a faster orbit · Q for more oxygen or E to save fuel';
  else if (stage === 'drop') message = `Descending · Lower orbit in ${countdown(times.phase)}`;
  else if (stage === 'phase') {
    if (armed) message = `Climb armed · Transfer in ${countdown(times.raise)}`;
    else if (windowOpen) message = `Press E to raise orbit · Window closes in ${countdown(times.raise)}`;
    else message = `Coast · Transfer window opens in ${countdown(times.window)}`;
  } else if (stage === 'raise') message = `Climbing to Lark · Match window in ${countdown(times.match)}`;
  else if (armed) message = `Match armed · Manual docking in ${countdown(times.dock)}`;
  else message = `Press Space to match velocity · ${countdown(times.dock)} left`;
  const detail = stage === 'phase' && !armed && !windowOpen ? 'miss ' + Math.round(state.miss) + ' km' : 'range';
  return { message, warning: !armed && (windowOpen || stage === 'match'), metrics: [
    ['Lark', distance.toFixed(distance < 10 ? 2 : 0), 'km', detail],
    ['Relative', relative.toFixed(2), 'km/s', warp + '× sim'],
    ['Fuel', Math.round(fuel), 'm/s', elapsed ? Math.floor(plan.fuelAtDock) + ' at dock' : 'Δv'],
    ['Oxygen', oxygenClock(oxygen), '', elapsed ? Math.floor(plan.oxygenAtDock) + ' s at dock' : 'min:sec'],
  ] };
}
