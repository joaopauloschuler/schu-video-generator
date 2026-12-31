import { carrierAt } from './titan-world.mjs';

// Milliseconds and recorded commands, as in journey-controls.test-helper.mjs.
export function splashTitan(hold) {
  hold(16000, 'S');
  hold(10500, 'Q');
}

export function sailToRings(hold) {
  hold(480, 'A');
  hold(7200, 'W');
  hold(1200);
  hold(0, ' ');
}

/** Aim the boat at the carrier's predicted position, then lift into the intercept. */
export function recoverTitan(f, hold) {
  const ship = carrierAt(f.titanTime + 50);
  const x = ship.x - f.x - 50, y = ship.y - f.y;
  const bearing = Math.atan2(x, y) * 180 / Math.PI;
  const turn = (bearing - f.heading + 540) % 360 - 180;
  hold(Math.round(Math.abs(turn) * 1000 / 60), turn < 0 ? 'A' : 'D');
  hold(0, 'E');
  hold(6000, 'W');
  hold(Math.max(0, Math.round((Math.hypot(x, y) - 2050) / 0.408)));
  hold(0, ' ');
}
