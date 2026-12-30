// Lay out the spine nose to tail, then repeat symmetric equipment racks.
function layout(name, spine) {
  const parts = [];
  function mount(type, x, y, z, options = {}) {
    parts.push({ type, at: [x, y, z], ...options });
  }
  function pair(type, x, z, options) {
    mount(type, -x, 0, z, options);
    mount(type, x, 0, z, options);
  }
  spine.forEach((type, i) => mount(type, 0, 0, i - 1));
  return { name, parts, mount, pair };
}

function tug() {
  const ship = layout('Kite • Orbital tug', ['dock', 'cockpit', 'tank', 'chemical']);
  ship.pair('rcs', 1, 0, { scale: 0.5 });
  ship.pair('radiator', 1, 1);
  ship.pair('solar', 2, 1);
  return ship;
}

function station() {
  const ship = layout('Meridian • Orbital station', ['dock', 'bridge', 'node', 'habitat', 'ring', 'node', 'truss']);
  ship.mount('dock', 0, 0, 6, { rotation: [0,180,0] });
  ship.mount('antenna', 0, 1, 1, { rotation: [90,0,0] });
  ship.mount('airlock', 0, -1, 1);
  ship.mount('battery', 0, 1, 4);
  ship.mount('arm', 0, -1, 4);
  ship.pair('science', 1, 1);
  ship.pair('radiator', 2, 1);
  ship.pair('habitat', 1, 4);
  ship.pair('truss', 2, 4);
  for (let z = 2; z <= 6; z++) ship.pair('solar', 3, z, { rotation: [0,90,0] });
  return ship;
}

function explorer() {
  const ship = layout('Swift • Winged explorer', [
    'dock', 'cockpit', 'gear', 'kerosene', 'tank', 'chemical',
  ]);
  ship.pair('rcs', 1, 1, { scale: 0.5 });
  ship.pair('solar', 1, 2);
  ship.pair('gear', 1, 3);
  ship.pair('turbine', 1, 4);
  ship.pair('radiator', 2, 3);
  for (const [x, z] of [[2,2], [3,3], [4,4], [2,4], [3,4]]) ship.pair('wing', x, z);
  ship.pair('fin', 2, 5, { rotation: [0,0,90] });
  return ship;
}

function falcon() {
  const ship = layout('Falcon • Swing-wing jet', [
    'dock','cockpit','gear','kerosene','reactionWheel','radiator','turbine',
  ]);
  ship.pair('rcs',1,1,{ scale:.5 });
  ship.pair('gear',1,2);
  ship.pair('swingWing',2,2);
  ship.pair('solar',1,3,{ scale:.5 });
  ship.pair('fin',1,4,{ rotation:[0,0,90] });
  return ship;
}

function cirrus() {
  const ship = layout('Cirrus • Antigravity skiff', ['dock','bridge','airlock','tank','chemical']);
  ship.pair('rcs', 1, 0);
  ship.pair('solar', 1, 1);
  ship.pair('gear', 1, 2);
  ship.pair('radiator', 1, 3);
  ship.pair('contra', 2, 1, { scale: 1.25 });
  return ship;
}

function sailplane(name, spine, panels, cockpit = 'sailCockpit') {
  const ship = layout(name, [cockpit, ...spine]);
  panels.forEach((type, i) => ship.pair(type, i + 1, 0));
  return ship;
}

function albatross() {
  return sailplane('Albatross • Long-wing sailplane', ['fieldKeel','sailBoom','sailT'],
    ['longRoot','longPanel','longOuter','longTip']);
}

function dragonfly() {
  const ship = sailplane('Dragonfly • Twin-boom sailplane', ['fieldKeel','sailCap'],
    ['swiftRoot','swiftPanel','swiftTip']);
  ship.pair('twinBoom', 1, 1);
  ship.pair('twinFin', 1, 2);
  ship.mount('twinBridge', 0, 0, 2);
  return ship;
}

function condor() {
  return sailplane('Condor • Gull-wing sailplane', ['sailKeel','sailBoom','sailV'],
    ['gullRoot','gullPanel','gullOuter','gullTip']);
}

function blackSwan() {
  return sailplane('Black Swan • Solar sailplane', ['swanKeel','swanBoom','swanTail'],
    ['swanRoot','swanInner','swanMid','swanOuter','swanSweep','swanWrist','swanTip'], 'swanCanopy');
}

function ionSwan() {
  const ship = blackSwan();
  ship.name = 'Ion Swan • Xenon demonstrator';
  const half = { scale:.5 };
  Object.assign(ship.parts.find(p => p.type==='swanTail'), { type:'thermalReactor', ...half });
  ship.mount('xenon',0,0,3,{ scale:1.25 });
  ship.mount('ion',0,0,4);
  for (const [type,x,z] of [['reactor',1,3],['thermalReactor',2,3],['contra',3,3],['cooler',1,4],['cooler',2,4]]) {
    for (const side of [1,-1]) ship.mount(type,side*x,0,z,half);
  }
  return ship;
}

function carrier() {
  const ship = layout('Wayfarer • Deep space carrier', [
    'dock', 'bridge', 'airlock', 'cargo', 'habitat', 'ring', 'reactor', 'deuterium', 'fusion',
  ]);
  ship.pair('dust', 1, 0);
  ship.pair('rcs', 1, 1);
  ship.pair('solar', 2, 1);
  ship.pair('arm', 1, 2);
  ship.pair('sail', 1, 3);
  ship.pair('cooler', 1, 5);
  ship.pair('deuterium', 1, 6, { scale: 1.25 });
  ship.pair('decoupler', 2, 5, { stage: 1 });
  ship.pair('tank', 2, 6, { stage: 1 });
  ship.pair('chemical', 2, 7, { stage: 1 });
  return ship;
}

function flagship() {
  const ship = layout('Solstice • Interstellar ark', [
    'bridge', 'node', 'airlock', 'ring', 'habitat', 'cargo', 'reactor', 'deuterium', 'fusion',
  ]);
  ship.pair('dust', 1, 0);
  ship.pair('science', 1, 1);
  ship.pair('greenhouse', 1, 2);
  ship.pair('rcs', 1, 3);
  ship.pair('arm', 1, 4);
  ship.pair('cooler', 1, 5);
  ship.pair('deuterium', 1, 6, { scale: 1.25 });
  ship.pair('sail', 2, 4);
  ship.pair('solar', 2, 5);
  for (const y of [-1,1]) {
    const rotation = [y > 0 ? 90 : 270,0,0];
    ship.mount('antenna', 0, y, 3, { rotation });
    ship.mount('dock', 0, y, 4, { rotation });
  }
  return ship;
}

export const STARTERS = Object.freeze({ tug, station, explorer, falcon, cirrus, albatross, dragonfly, condor, blackSwan, ionSwan, carrier, flagship });
