import { PROXIMA_LY } from './proxima-motion.mjs';
import { proximaTransferPlan } from './proxima-transfer.mjs';

const move = Object.freeze({ KeyA: 'Left', KeyD: 'Right', KeyW: 'Up', KeyS: 'Down' });

export function proximaTransferLabels(f) {
  switch (f.stage) {
    case 'proximaDrive': case 'proximaHab': case 'proximaLab':
      return { ...move, KeyQ: 'Roll −', KeyE: 'Roll +', Space: 'Dock' };
    case 'proximaSail': return { Space: 'Unfurl' };
    case 'proximaBeam': return { KeyA: 'Left', KeyD: 'Right' };
    case 'proximaCruise': case 'proximaCoast': return move;
    case 'proximaEva': return { ...move, Space: 'Patch' };
    case 'proximaReturn': return { ...move, Space: 'Board' };
    case 'proximaBrake': return f.brakeRange ? {} : { Space: 'Brake' };
  }
}

export function proximaTransferHelp(f) {
  switch (f.result) {
    case 'Module collision':
      return 'The collars met off center or twisted. Release Space to stop. Center the module within 0.4 m with A/D and R/F and set roll to 0° with Q/E before docking.';
    case 'Laser lock lost':
      return 'The sail spent four seconds outside the beam. Steer the triangle into the moving blue band with short holds of A or D. Release to stop moving.';
    case 'Deflector breached':
      return 'Dust broke through the shield. Tap WASD once per square to cover the highlighted sector before each impact. Holding a key moves just one square.';
    case 'EVA timeout':
      return f.patched ? 'Suit oxygen ran out. Fly back with A/D and R/F, release to stop inside the airlock ring and tap Space to board.' :
        'The coolant loop overheated. Stop inside the leak marker and hold Space for two seconds before the heat timer expires.';
    case 'Missed Proxima':
      return 'The ship passed the last safe braking point. Tap Space to arm, then tap again when the marker enters the green band.';
  }
  switch (f.stage) {
    case 'proximaDrive': case 'proximaHab': case 'proximaLab':
      return 'Hold A/D and R/F to center the module within 0.4 m. Tap Q or E to level the collar at 0°. Hold Space to close the last metre. Release to stop before contact if you drift.';
    case 'proximaSail':
      return 'Hold Space to unfurl the light sail. The giant laser array and the fusion brake are speculative technology. This flight stays below light speed.';
    case 'proximaBeam':
      return 'Start with D. Follow the moving laser with short holds of A or D. Release to stay put. Four seconds outside the beam break the lock.';
    case 'proximaCruise': case 'proximaCoast':
      return 'Tap WASD to steer the shield to the warned sector. The first tap starts the clock. Each miss costs 40% of the shield. At 0.8 c, stars crowd the bow and turn bluer. One Earth year takes 0.6 years aboard.';
    case 'proximaEva':
      return 'A shard pierced the shield coolant line. Fly behind the shield on a 6 m tether. Hold A/D and R/F and release to brake. Stop by the leak and hold Space for two seconds before the loop overheats.';
    case 'proximaReturn':
      return 'Coolant sealed. Use A/D and R/F to fly back along the tether. Release to brake near the airlock and tap Space to board before suit oxygen runs out.';
    case 'proximaBrake':
      if (f.brakeRange) return 'The fusion drive is slowing the ship automatically. Prepare to steer the lander with WASD over Dusk pad.';
      return 'Tap Space to arm the fusion drive. Tap again in the five-second window to stop at Proxima, 4.24 light-years from Earth. Start earlier for a gentler burn.';
  }
}

const direction = (x, y, shield = false) => Math.abs(x) > 0.2 ? (x > 0 ? 'D' : 'A') :
  shield ? (y > 0 ? 'W' : 'S') : (y > 0 ? 'R' : 'F');
const seconds = n => Math.max(0, n).toFixed(1);
const percent = n => Math.round(n * 100);
const speed = (f, sunAU) => ['Speed', f.beta.toFixed(3), 'c',
  sunAU < 1000 ? 'Sun ' + sunAU.toFixed(sunAU < 100 ? 1 : 0) + ' AU' : f.lightYears.toFixed(2) + ' ly'];
const clocks = f => [['Earth', f.earthYears.toFixed(2), 'yr', 'since launch'], ['Ship', f.shipYears.toFixed(2), 'yr', 'on board']];

function dockCue(f, p) {
  const { collarRoll, collarGap } = f;
  const action = p.offset > 0.4 ? 'Hold ' + direction(-f.trimX, -f.trimY) + ' to center' :
    collarRoll ? 'Tap ' + (collarRoll > 0 ? 'Q' : 'E') + ' ×' + Math.abs(collarRoll) + ' to level' :
    'Hold Space to dock';
  return { message: p.module + ' · ' + action, warning: !p.ready && collarGap < 1, metrics: [
    ['Right', f.trimX.toFixed(1), 'm', 'aim 0'], ['Up', f.trimY.toFixed(1), 'm', 'aim 0'],
    ['Roll', collarRoll * 15, '°', 'aim 0', !!collarRoll], ['Gap', collarGap.toFixed(1), 'm', p.ready ? 'clear' : 'wait'],
  ] };
}

function dustCue(f, p) {
  const x = p.targetX - f.trimX, y = p.targetY - f.trimY;
  const action = p.ready ? 'Shield aligned' : 'Tap ' + direction(x, y, true) + ' ×' + Math.abs(x || y);
  return { message: 'Dust ' + (p.band + 1) + '/4 · ' + action + ' · ' + seconds(p.secondsLeft) + ' s',
    warning: !p.ready, metrics: [speed(f), ...clocks(f),
      ['Shield', f.deflector, '%', !f.crossingTime ? 'tap to start' : p.ready ? 'covered' : 'exposed', !p.ready]] };
}

function evaCue(f, p) {
  const back = f.stage === 'proximaReturn';
  const action = p.ready ? back ? 'Tap Space to board' : 'Hold Space to patch' :
    Math.hypot(p.dx, p.dy) < 0.45 ? 'Release to stop' : 'Hold ' + direction(p.dx, p.dy);
  return { message: (back ? 'Return to hatch' : 'Coolant leak') + ' · ' + action, warning: p.secondsLeft < 10, metrics: [
    [back ? 'Hatch' : 'Leak', p.distance.toFixed(1), 'm', 'stop ≤0.65'],
    ['Tether', Math.hypot(f.trimX, f.trimY).toFixed(1), 'm', p.tether + ' m limit'],
    ['Patch', percent(p.progress), '%', p.ready ? 'in reach' : 'A/D and R/F'],
    [back ? 'Oxygen' : 'Heat in', Math.ceil(p.secondsLeft), 's', back ? 'to board' : 'to seal', p.secondsLeft < 10],
  ] };
}

export function proximaTransferInstruments(f) {
  const p = proximaTransferPlan(f);
  if (p.module) return dockCue(f, p);
  if (p.band !== undefined) return dustCue(f, p);
  if (p.tether) return evaCue(f, p);
  if (f.stage === 'proximaSail') return {
    message: 'Ship assembled · Hold Space to unfurl the light sail', warning: false, metrics: [
      ['Modules', 3, '/3', 'docked'], ['Sail', percent(p.progress), '%', 'opening'],
      ['Cruise', 0.8, 'c', 'laser array'], ['Proxima', PROXIMA_LY, 'ly', 'destination'],
    ],
  };
  if (f.stage === 'proximaBeam') {
    const delta = p.targetX - f.trimX;
    const message = !f.crossingTime ? 'Hold D to enter the laser beam' :
      Math.abs(delta) < 0.55 ? 'On beam · Release steering' : 'Laser · Hold ' + direction(delta, 0) + ' to center';
    return { message, warning: !p.ready, metrics: [speed(f, p.sunAU), ...clocks(f),
      ['Margin', seconds(p.reserve), 's', p.ready ? 'on beam' : 'off beam', !p.ready]] };
  }
  const message = !f.brakeArmed ? 'Tap Space to arm the fusion brake' :
    f.brakeRange ? 'Fusion brake · Slowing for Proxima' :
    p.ready ? 'Tap Space now · Fire fusion brake' : 'Coast · Wait for braking window';
  return { message, warning: p.ready, metrics: [speed(f), ...clocks(f),
    [f.brakeRange ? 'Stop in' : p.ready ? 'Closes' : 'Opens', seconds(p.secondsLeft), 's',
      (PROXIMA_LY - f.lightYears).toFixed(2) + ' ly left', p.ready]] };
}
