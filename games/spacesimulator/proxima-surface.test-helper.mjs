// Milliseconds and recorded commands as in journey-controls.test-helper.mjs.
export function landProxima(hold) {
  hold(3000, 'A');
  hold(2000, 'W');
  hold(2000);
  hold(8500, 'E');
}

function drive(hold, ms, key) {
  hold(ms, key);
  hold(1100);
}

export function buildProxima(hold) {
  const build = () => hold(1600, ' ');
  drive(hold, 2350, 'D');
  build();
  drive(hold, 3000, 'D');
  build();
  hold(0, ' '); // Log Earth's transmission.
  drive(hold, 3000, 'D');
  build();
  drive(hold, 3000, 'D');
  build();
  hold(0, 'Q');
  drive(hold, 20000, 'W');
  build();
}

/** Fly the ice and sun passes, then intercept the southbound beam. */
export function surveyProxima(hold) {
  hold(0, 'E');
  hold(1200, 'W');
  hold(9200);
  hold(0, ' ');
  hold(5300, 'A');
  hold(17500);
  hold(0, ' ');
  hold(5550, 'D');
  hold(16000, 'E');
}

export function analyseProxima(hold) {
  hold(0, 'E');
  hold(0, 'Q');
  drive(hold, 7350, 'A');
  hold(10000, ' '); // Sample after the flare passes.
  drive(hold, 5000, 'D');
  drive(hold, 19170, 'S');
  hold(1600, ' ');
}
