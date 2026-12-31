import { titanSubTarget } from './titan-sub.mjs';

// Milliseconds and recorded commands, as in journey-controls.test-helper.mjs.
// Start at rest under the boat or at the last successful sounding.
function travel(f, hold, target) {
  function leg(delta, rate, positive, negative) {
    if (Math.abs(delta) < 2) return;
    hold(Math.round(1000 * Math.abs(delta) / rate), delta > 0 ? positive : negative);
    hold(750);
  }
  const rise = target.depth < f.subDepth;
  if (rise) leg(target.depth - f.subDepth, 11, 'Q', 'E');
  leg(target.x - f.subX, 16, 'D', 'A');
  leg(target.y - f.subY, 16, 'W', 'S');
  if (!rise) leg(target.depth - f.subDepth, 11, 'Q', 'E');
  hold(0, ' ');
}

/** Record one end of the transect at either formation. */
export function soundTitan(f, hold) {
  travel(f, hold, titanSubTarget(f).target);
}

export function dockTitanSub(f, hold) {
  travel(f, hold, titanSubTarget(f).home);
}

export function pilotTitanSub(f, hold) {
  soundTitan(f, hold);
  soundTitan(f, hold);
  dockTitanSub(f, hold);
}
