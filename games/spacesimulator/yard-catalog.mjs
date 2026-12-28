// Each cell has fixed hardpoints at the face centres. The largest body is
// 1.6 m × 1.25, so even adjacent heavy parts fit the same grid.
export const PITCH = 2;
export const SCALES = Object.freeze([0.5, 1, 1.25]);

function block(group, name, massKg, price, details = {}) {
  return Object.freeze({
    group, name, massKg, price, maxLoadN: 950000, dragM2: 0.16, liftM2: 0,
    fuel: null, fuelKg: 0, thrustN: 0, ispS: 0, rcsN: 0,
    powerKW: 0, outputKW: 0, batteryKWh: 0, heatKW: 0, coolingKW: 0,
    control: false, crew: 0, payloadKg: 0, clearance: null, ...details,
  });
}

// Drives list demand and waste heat at full throttle. Tanks include the
// oxidizer in usable propellant. All massKg values are dry.
function drive(name, massKg, price, fuel, thrustN, ispS, powerKW, heatKW, details) {
  return block('Propulsion', name, massKg, price, {
    fuel, thrustN, ispS, powerKW, heatKW, clearance: 'aft', ...details,
  });
}

function tank(name, massKg, price, fuel, fuelKg) {
  return block('Propellant', name, massKg, price, { fuel, fuelKg, maxLoadN: 1450000 });
}

export const CATALOG = Object.freeze({
  cockpit: block('Command', 'Pilot capsule', 610, 1650, {
    control: true, crew: 2, powerKW: 2, heatKW: 1, batteryKWh: 8, dragM2: 0.08,
  }),
  bridge: block('Command', 'Panoramic bridge', 1180, 3100, {
    control: true, crew: 6, powerKW: 4, heatKW: 2, batteryKWh: 16,
  }),
  computer: block('Command', 'Autopilot core', 135, 1200, {
    control: true, powerKW: 0.6, heatKW: 0.35, batteryKWh: 4,
  }),
  rcs: block('Command', 'RCS cluster', 90, 470, {
    rcsN: 6500, powerKW: 0.7, heatKW: 0.2, fuel: 'mono', fuelKg: 125, ispS: 245,
  }),

  truss: block('Structure', 'Open truss', 80, 95, { maxLoadN: 540000, dragM2: 0.08 }),
  hull: block('Structure', 'Pressure hull', 340, 280, { maxLoadN: 2400000 }),
  adapter: block('Structure', 'Taper adapter', 145, 190, { maxLoadN: 1650000, dragM2: 0.09 }),
  node: block('Structure', 'Six-way hub', 270, 320, { maxLoadN: 2200000 }),
  decoupler: block('Structure', 'Separation collar', 105, 270, { maxLoadN: 1250000 }),
  dock: block('Structure', 'Docking port', 170, 860, { clearance: 'nose', powerKW: 0.2 }),
  arm: block('Structure', 'Assembly arm', 325, 980, { powerKW: 2, heatKW: 0.6, payloadKg: 1200 }),

  chemical: drive('Methalox engine', 520, 1720, 'methalox', 220000, 368, 2, 14),
  booster: drive('Heavy booster', 960, 2720, 'methalox', 630000, 315, 3, 38, { maxLoadN: 1850000 }),
  ion: drive('Xenon ion drive', 95, 2350, 'xenon', 3, 4100, 100, 24),
  nuclear: drive('Nuclear thermal', 1450, 4300, 'hydrogen', 145000, 915, 8, 98),
  fusion: drive('Fusion torch', 2220, 8100, 'deuterium', 185000, 6200, 115, 245),
  turbine: drive('Air turbine', 375, 1160, 'kerosene', 78000, 3600, 2, 9, { airOnly: true }),

  tank: tank('Methalox tank', 190, 540, 'methalox', 2600),
  hydrogen: tank('Liquid hydrogen', 122, 720, 'hydrogen', 210),
  xenon: tank('Xenon bottle', 75, 630, 'xenon', 420),
  deuterium: tank('Cryogenic deuterium', 130, 1480, 'deuterium', 460),
  kerosene: tank('Jet fuel tank', 125, 415, 'kerosene', 2150),
  monopropellant: tank('RCS reservoir', 105, 485, 'mono', 900),

  solar: block('Power', 'Solar array', 84, 550, { outputKW: 12, maxLoadN: 95000, dragM2: 0.32 }),
  contra: block('Power', 'Contraentropic Device', 420, 3150, {
    intakeKW: 150, dragM2: 0.21, keywords: 'John Searl antigravity John Searle antigravity anti-gravity anti gravity heat lift electricity rollers',
  }),
  reactor: block('Power', 'Fission reactor', 980, 3650, { outputKW: 300, heatKW: 155 }),
  battery: block('Power', 'Battery bank', 210, 730, { batteryKWh: 54 }),
  radiator: block('Power', 'Radiator', 94, 480, { coolingKW: 26, maxLoadN: 185000 }),
  cooler: block('Power', 'Pumped radiator', 280, 1750, { coolingKW: 255, powerKW: 9 }),

  wing: block('Atmosphere', 'Swept wing', 155, 275, { liftM2: 9, dragM2: 0.09 }),
  fin: block('Atmosphere', 'Tail fin', 75, 170, { liftM2: 3, dragM2: 0.05 }),
  gear: block('Atmosphere', 'Landing gear', 135, 335, { clearance: 'below', maxLoadN: 460000 }),
  shield: block('Atmosphere', 'Heat shield', 255, 470, { coolingKW: 4, dragM2: 0.38 }),
  parachute: block('Atmosphere', 'Parachute', 95, 290, { chuteM2: 420, clearance: 'above' }),

  habitat: block('Living space', 'Crew quarters', 890, 1300, { crew: 4, powerKW: 3, heatKW: 2 }),
  ring: block('Living space', 'Gravity ring', 1600, 2700, { crew: 8, powerKW: 9, heatKW: 6, dragM2: 0.44 }),
  airlock: block('Living space', 'EVA airlock', 390, 795, { powerKW: 0.8, heatKW: 0.4 }),
  greenhouse: block('Living space', 'Hydroponics', 650, 1250, { powerKW: 7, heatKW: 4 }),

  cargo: block('Payload', 'Cargo bay', 620, 1190, { payloadKg: 5500, maxLoadN: 1800000 }),
  rover: block('Payload', 'Survey rover', 745, 1550, { batteryKWh: 15 }),
  submarine: block('Payload', 'Ice moon sub', 950, 1880, { batteryKWh: 24 }),
  drone: block('Payload', 'Scout drone', 145, 815, { batteryKWh: 4 }),
  science: block('Payload', 'Science lab', 520, 1400, { powerKW: 4, heatKW: 3 }),
  antenna: block('Payload', 'Relay dish', 115, 570, { powerKW: 1.5, heatKW: 0.7 }),

  sail: block('Interstellar', 'Light sail', 245, 2800, { sailM2: 65000, powerKW: 2, maxLoadN: 135000 }),
  laser: block('Interstellar', 'Beam emitter', 835, 4700, { powerKW: 145, heatKW: 65 }),
  dust: block('Interstellar', 'Dust shield', 550, 1580, { powerKW: 5, heatKW: 2, dragM2: 0.36 }),
});

/** Scale tankage and mass by volume, thrust and heat exchange by area. */
export function stats({ type, scale = 1 }) {
  const spec = CATALOG[type];
  if (scale === 1) return spec;
  const result = { ...spec };
  for (const key of ['massKg', 'fuelKg', 'batteryKWh', 'payloadKg', 'price']) {
    result[key] *= scale ** 3;
  }
  for (const key of ['maxLoadN', 'dragM2', 'liftM2', 'thrustN', 'rcsN', 'powerKW', 'outputKW',
    'heatKW', 'coolingKW', 'intakeKW', 'chuteM2', 'sailM2']) {
    if (spec[key]) result[key] *= scale ** 2;
  }
  result.crew = Math.floor(spec.crew * scale ** 3);
  result.price = Math.ceil(result.price);
  return result;
}
