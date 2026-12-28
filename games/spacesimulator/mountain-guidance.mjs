import { APPROACH, BONUS, SOCKETS, SPINS, TANK, committed, encounter, flyby, mounting, socketAngle } from './mountain.mjs';

export const mountainHelp = 'Before mounting Q, W/S change spin. A/D select a socket. Press Space for each mount. Adjacent engines add thrust. Opposite engines cancel together, so alternate them half a turn apart. Hold Q or E to push along its arrow. Move the cross off Earth and into the gold ring for extra points. Space commits to the forecast.';

const km = value => value > 0 && value < 1 ? '<1' : Math.round(value);
const fuel = flight => Math.round(100 * (flight.fuelQ + flight.fuelE) / (2 * TANK)) + '%';

export function mountainReport(flight) {
  const { error } = encounter(flight);
  const detail = flight.clearance ?
    'Closest clearance ' + km(flight.clearance) + ' km. ' +
      (error <= BONUS.radius ? 'Through the gold ring!' : 'Target error ' + km(error) + ' km.') :
    'Surface contact. Try adjacent sockets and fire together when both arrows point right.';
  return detail + ' ' + SPINS[flight.spin].name + ' spin · ' + fuel(flight) + ' fuel left.';
}

function placement(flight, miss) {
  const { spin, q, socket } = flight;
  const { name, degrees } = SPINS[spin];
  const steps = Math.abs(q - socket);
  const gap = Math.min(steps, SOCKETS - steps);
  const occupied = q === socket;
  const advice = gap === 1 ? 'Adjacent · Fire together' : gap === SOCKETS / 2 ?
    'Opposite · Alternate burns' : 'Spread · Stagger burns';
  return {
    message: q === null ? 'A/D pick socket · Space mounts Q · W/S change spin' :
      occupied ? 'Q is here · Pick a free socket with A/D' : advice + ' · Space mounts E',
    warning: occupied,
    metrics: [
      ['Spin', name, '', degrees + '°/s'],
      ['Socket', (socket + 1) + '/' + SOCKETS, '', 'A/D select'],
      ['Mount', q === null ? 'Q' : 'E', '', q === null ? 'Space' : gap * 360 / SOCKETS + '° apart'],
      miss,
    ],
  };
}

function deflection(flight, forecast, miss, target) {
  const { angle, q, e, fuelQ, fuelE } = flight;
  const aim = Math.atan2(BONUS.y - flight.y, BONUS.x - flight.x);
  const aligned = socket => -Math.cos(angle + socketAngle(socket) - aim) >= 0.6;
  const readyQ = fuelQ > 0 && aligned(q), readyE = fuelE > 0 && aligned(e);
  const keys = readyQ && readyE ? 'Q + E' : readyQ ? 'Q' : readyE ? 'E' : '';
  let message;
  if (forecast.error <= BONUS.radius) message = 'In the gold ring · Release and press Space';
  else if (!fuelQ && !fuelE) message = 'Fuel spent · Space to commit';
  else if (!forecast.hit) message = 'Clear · Space to commit or aim for the gold ring';
  else message = keys ? 'Hold ' + keys + ' · Push the cross off Earth' : 'Wait for the arrows to turn toward the ring';
  const tank = (key, seconds, ready, firing) => ['Fuel ' + key, seconds.toFixed(1), 's',
    !seconds ? 'Empty' : firing ? 'Firing' : ready ? 'Fire' : 'Wait'];
  return { message, warning: forecast.hit && !fuelQ && !fuelE, metrics: [
    tank('Q', fuelQ, readyQ, flight.firingQ), tank('E', fuelE, readyE, flight.firingE), miss, target,
  ] };
}

export function mountainInstruments(flight) {
  const forecast = encounter(flight);
  const { error, hit } = forecast;
  const miss = ['Clearance', hit ? Math.floor(forecast.miss) : km(forecast.miss), 'km', hit ? 'Impact' : 'Projected', hit];
  const target = ['Target', km(error), 'km', '≤ ' + BONUS.radius + ' km'];
  if (mounting(flight)) return placement(flight, miss);
  if (!committed(flight)) return deflection(flight, forecast, miss, target);
  const inbound = flight.clearance === null;
  const event = hit ? 'Impact' : 'Closest pass';
  const altitude = flyby(flight, forecast).altitude;
  return { message: inbound ? 'Time compression · ' + event + ' in ' + (APPROACH - flight.coast).toFixed(1) + ' s' :
    hit ? 'Contact · Surface shock wave' : 'Earth clear · Outbound', warning: hit, metrics: [
    ['Height', km(Math.max(0, altitude)), 'km', 'Now'],
    inbound ? miss : ['Closest', km(flight.clearance), 'km', hit ? 'Contact' : 'Clear', hit],
    target, ['Fuel', fuel(flight), '', 'Remaining'],
  ] };
}
