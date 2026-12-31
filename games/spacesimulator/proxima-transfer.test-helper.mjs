// Milliseconds and recorded commands from journey-controls.test-helper.mjs.
export function crossToProxima(hold) {
  const tap = keys => { for (const key of keys) hold(0, key); };
  hold(1400, 'D');
  hold(800, 'S');
  hold(2050, ' ');
  hold(1800, 'A');
  hold(1400, 'S');
  tap('E');
  hold(2050, ' ');
  hold(1200, 'D');
  hold(1800, 'W');
  tap('QQ');
  hold(2050, ' ');
  hold(2050, ' ');
  // Track the right and left lobes of the laser sweep.
  hold(800, 'D');
  hold(3400);
  hold(1600, 'A');
  hold(3400);
  hold(800, 'D');
  hold(50);
  tap('AA');
  hold(5100);
  tap('DDDW');
  hold(5000);
  hold(2400, 'D');
  hold(1600, 'W');
  hold(500);
  hold(2100, ' ');
  hold(2400, 'A');
  hold(1600, 'S');
  hold(500);
  tap(' ');
  tap('DDS');
  hold(5100);
  tap('AAAW');
  hold(5000);
  tap(' ');
  hold(4200);
  tap(' ');
  hold(6050);
}
