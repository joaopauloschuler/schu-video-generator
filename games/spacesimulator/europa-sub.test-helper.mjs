// Milliseconds and recorded commands, as in journey-controls.test-helper.mjs.
export function diveToVent(hold) {
  hold(0, ' ');
  hold(9700, 'Q');
  hold(5000, 'W');
  hold(0, ' ');
  hold(9000, 'W');
  hold(3300, 'D');
  hold(2000, 'Q');
  hold(1000);
  hold(0, ' ');
  hold(1500);
}

export function fillVial(hold) {
  hold(2850, 'W');
  hold(1400, 'D');
  hold(1400, 'Q');
  hold(2800, ' ');
}

export function returnVial(hold) {
  hold(1200, 'E');
  hold(3400, 'A');
  hold(14000, 'S');
  hold(9200, 'E');
  hold(1000);
  hold(0, ' ');
  hold(1500);
}

export function pilotEuropaSub(hold) {
  diveToVent(hold);
  fillVial(hold);
  returnVial(hold);
}
