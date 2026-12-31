import assert from 'node:assert/strict';
import { missionCommand } from './mission-keys.mjs';

// Cue-following tests feed the same logged commands as scripted flights.
export function promptedCommand({ stage }, key) {
  if (!key) return;
  const code = key === 'Space' ? key : key === '+' ? 'Equal' : 'Key' + key;
  const command = missionCommand(stage, code);
  assert.ok(command, key + ' at ' + stage);
  return command === 'Space' ? ' ' : command.at(-1);
}

export function fly({ input }) {
  let now = 0;
  return (ms, keys = '') => {
    const commands = Array.from(keys, key => key === ' ' ? 'Space' : 'Key' + key);
    for (const code of commands) assert.ok(input.press(code, code, now), code);
    for (let left = ms; left > 0; left -= 200) {
      now += Math.min(left, 200);
      input.advance(now);
    }
    for (const code of commands) input.release(code, now);
  };
}

export function launch(hold) {
  hold(4500, 'E');
  hold(1000, 'W');
  hold(18500);
  hold(1500, ' ');
  hold(12500);
}

export function dock(hold) {
  hold(1000, 'D');
  hold(1000, 'W');
  hold(1000, ' ');
  hold(6000, 'E');
  hold(4300);
  hold(5800, 'Q');
  hold(1200);
}

export function dockLander(hold) {
  hold(1000, 'A');
  hold(1000, 'W');
  hold(1000, ' ');
  hold(2000, 'E');
  hold(3000);
  hold(1800, 'Q');
  hold(500);
}

export function reentry(hold) {
  hold(800);
  hold(8000, 'D');
  hold(18000);
}

export function touchdown(hold) {
  hold(14000, 'Q');
  hold(1400);
  hold(1000, 'W');
  hold(9000);
}
