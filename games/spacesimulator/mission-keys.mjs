import { flightAxes, flightCode, flightKeys as k, keyLabel } from './flight-keys.mjs';

// Recordings and the stage simulators use KeyW/S for up/down and KeyE/Q for
// forward/reverse. Only the pilot-facing keys change when the task changes.
export const missionCommands = ['KeyW', 'KeyS', 'KeyA', 'KeyD', 'Space', 'KeyQ', 'KeyE'];
const steer = { KeyA: k.bankLeft, KeyD: k.bankRight };
const pitch = { ...steer, KeyW: k.noseUp, KeyS: k.noseDown };
const vertical = { ...steer, KeyW: k.up, KeyS: k.down };
const thrust = { KeyE: k.increase, KeyQ: k.decrease };
const lift = { KeyE: k.up, KeyQ: k.down };
const stop = { Space: k.brake };
const launch = { KeyE: k.increase };
const cut = { KeyX: k.cut };

function layout(overrides = {}) {
  const keys = Object.fromEntries(missionCommands.map(command => [command, command]));
  Object.assign(keys, overrides);
  const commands = Object.fromEntries(Object.entries(keys).map(([command, code]) => [code, command]));
  return { keys, commands };
}

const actions = layout();
const approach = layout({ ...vertical, KeyE: k.noseDown, KeyQ: k.noseUp, ...stop });
const ascent = layout({ ...pitch, ...thrust, ...cut });
const plane = layout(pitch);
const align = layout(vertical);
const lander = layout({ ...lift, ...stop });
const submarine = layout(lift);
const booster = layout(launch);
const drone = layout(thrust);

const stages = {
  runway: layout({ ...pitch, ...thrust, ...cut, ...stop }), climb: ascent, insertion: ascent,
  docking: approach, orbit: approach, marsDock: approach, europaDock: approach, undock: approach,
  burn: booster, entry: plane, glide: layout({ ...pitch, KeyQ: k.brake }), rollout: layout(stop),
  storm: plane, relay: align, pair: align, trace: align, skim: layout({ KeyE: k.down, KeyQ: k.up }),
  lunar: layout({ ...stop, KeyE: k.up }), marsDescent: lander, europaDescent: lander,
  moonLift: booster, marsLift: booster, europaLift: booster, droneOut: drone, droneBack: drone,
  subDive: submarine, subBack: submarine, subArm: submarine, titanDive: submarine,
  titanFlight: layout({ ...pitch, ...thrust }),
  proximaDrive: align, proximaHab: align, proximaLab: align, proximaEva: align, proximaReturn: align,
  proximaDescent: layout({ KeyE: k.up }), proximaStrip: layout({ KeyW: k.increase }), proximaFlight: plane,
};

const bindings = stage => stages[stage ?? 'docking'] ?? actions;
export const missionCode = (stage, command) => bindings(stage).keys[command];
export const missionCommand = (stage, code) => bindings(stage).commands[flightCode(code)];
export const missionKey = (stage, command) => keyLabel(missionCode(stage, command));

/** Read logical commands in their original docking frame on both flight clocks. */
export function missionAxes(stage, held) {
  const { right, up, forward, brake } = flightAxes(code =>
    Object.hasOwn(approach.commands, code) && held(approach.commands[code]), true);
  const fireQ = held('KeyQ'), fireE = held('KeyE');
  // Q coasts in the lower orbit. On the Moon, lift overrides rate trim.
  const axial = stage === 'phase' || (stage === 'lunar' && fireE) ? Number(fireE) : forward;
  return { right, up, forward: axial, brake, fireQ, fireE };
}
