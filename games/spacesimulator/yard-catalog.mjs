// Standard bodies leave space for brackets. A sailplane's skin meets the
// next panel directly on the two-metre grid.
export const PITCH = 2;
export const SCALES = Object.freeze([0.5, 1, 1.25]);

function block(group, name, massKg, price, details = {}) {
  return Object.freeze({
    group, name, massKg, price, maxLoadN: 950000, dragM2: 0.16, liftM2: 0,
    fuel: null, fuelKg: 0, thrustN: 0, ispS: 0, rcsN: 0,
    powerKW: 0, outputKW: 0, batteryKWh: 0, heatKW: 0, coolingKW: 0,
    control: false, crew: 0, payloadKg: 0, clearance: null,
    ...(details.control && { wheelCapacityNms:108000 }), ...details,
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

function airframe(name, massKg, price, dragM2, liftM2, details) {
  return block('Sailplane', name, massKg, price, {
    dragM2, liftM2, radiusM: 1, bellyDepthM: .15, maxLoadN: 78000, ...details,
  });
}

const wheel = { gearDepthM: .65, gearZM:.07, bellyDepthM: .44, clearance: 'below' };
// Both Swan wheel mounts need clearance for a heavy xenon bottle.
const swanWheel = { ...wheel, gearDepthM: 1.08 };
const concealed = { keywords: 'contraentropic device antigravity lift heat electricity' };

function swanPanel(name, massKg, price, dragM2, liftM2, solarM2, details) {
  return airframe('Swan · '+name, massKg, price, dragM2, liftM2, {
    solarM2, keywords: 'black swan retractable solar thermal panel', ...details,
  });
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
  reactionWheel: block('Command', 'Reaction Wheel', 120, 1050, {
    gyroNm: 36000, wheelCapacityNms: 216000, powerKW: 2, heatKW: .8, keywords: 'gyroscope flywheel torque steering attitude',
  }),
  cmg: block('Command', 'Control Moment Gyroscope', 380, 3950, {
    gyroNm: 144000, wheelCapacityNms: 864000, powerKW: 12, heatKW: 6, keywords: 'cmg gimbal torque steering attitude',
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
  solarThermal: block('Power', 'Solar thermal panel', 64, 720, {
    solarM2: 20, maxLoadN: 155000, dragM2: .38, keywords: 'matte black heat collector contraentropic',
  }),
  contra: block('Power', 'Contraentropic Device', 420, 3150, {
    intakeKW: 150, dragM2: 0.21, keywords: 'John Searl antigravity John Searle antigravity anti-gravity anti gravity heat lift electricity rollers',
  }),
  reactor: block('Power', 'Fission reactor', 980, 3650, { outputKW: 300, heatKW: 155 }),
  thermalReactor: block('Power', 'Nuclear Thermal Reactor', 760, 3400, {
    thermalKW: 150, keywords: 'heat source contraentropic eclipse',
  }),
  thermalBattery: block('Power', 'Thermal Battery', 180, 1100, {
    thermalKWh: 12, thermalChargeKW: 150, thermalDischargeKW: 150,
    keywords: 'heat storage reserve contraentropic eclipse',
  }),
  battery: block('Power', 'Battery bank', 210, 730, { batteryKWh: 54 }),
  radiator: block('Power', 'Radiator', 94, 480, { coolingKW: 26, maxLoadN: 185000 }),
  cooler: block('Power', 'Pumped radiator', 280, 1750, { coolingKW: 255, powerKW: 9 }),

  wing: block('Atmosphere', 'Swept wing', 155, 275, { liftM2: 9, dragM2: 0.09 }),
  gliderWing: block('Atmosphere', 'Long glider wing', 205, 1120, {
    liftM2:33, dragM2:.27, maxLoadN:290000, pressure:[6.2,-.26],
    bias:.48, maxCL:1.7, slope:5.2, induced:.032, heating:1.1,
    keywords:'high aspect ratio slow landing',
    hint:'15 m panel · Low stall speed and low induced drag. Watch root loads in fast turns.',
  }),
  deltaWing: block('Atmosphere', 'Delta wing', 495, 1575, {
    liftM2:43, dragM2:.115, maxLoadN:1250000, pressure:[2.55,1.15],
    bias:.19, maxCL:.96, slope:2.95, induced:.105, heating:.28,
    keywords:'fast reentry thermal',
    hint:'9 m panel · Reinforced roots and heat-resistant edges for fast flight and reentry. Allow extra landing speed.',
  }),
  swingWing: block('Atmosphere', 'Swing wing', 375, 1980, {
    liftM2:30, dragM2:.24, maxLoadN:585000, radiusM:.9, pressure:[4.55,-.04],
    bias:.42, maxCL:1.48, slope:4.6, induced:.049, heating:.8,
    keywords:'variable sweep extend retract folding',
    hint:'10 m panel · Sweep back with H for speed and docking. Extend for takeoff and landing. Keep the arc clear.',
  }),
  fin: block('Atmosphere', 'Tail fin', 75, 170, { liftM2: 3, dragM2: 0.05 }),
  gear: block('Atmosphere', 'Landing gear', 135, 335, { clearance: 'below', maxLoadN: 460000 }),
  shield: block('Atmosphere', 'Heat shield', 255, 470, { coolingKW: 4, dragM2: 0.38 }),
  parachute: block('Atmosphere', 'Parachute', 95, 290, { chuteM2: 420, clearance: 'above' }),

  sailCockpit: airframe('Glider canopy', 108, 1570, .025, 0, {
    ...wheel, gearZM:-.06, control: true, crew: 1, batteryKWh: 4, powerKW: .55, heatKW: .25,
  }),
  fieldKeel: airframe('Keel · hidden device', 134, 3580, .018, 1.7, {
    ...wheel, ...concealed, intakeKW: 26, coolingKW: 2,
  }),
  sailKeel: airframe('Broad keel', 88, 720, .022, 2.3, { ...wheel, coolingKW: 1 }),
  sailBoom: airframe('Tapered tail boom', 21, 350, .006, 0, { bellyDepthM: .22 }),
  // Tail lift coefficient at cruise incidence and vertical area relative to the elevator.
  // The T-tail spans 3.06 m. Its full 1.53 m² horizontal surface supplies pitch damping.
  sailT: airframe('High T-tail', 24, 635, .01, 1.53, { tailTrim:-.235, finRatio:.78, radiusM: 1.55 }),
  sailV: airframe('Butterfly tail', 33, 715, .014, 1.6, { tailTrim:-.125, finRatio:.65, radiusM: 1.55 }),
  sailCap: airframe('Tail fairing', 4, 120, .003, 0, { bellyDepthM: .22 }),
  twinBoom: airframe('Outboard boom', 9, 240, .004, 0),
  twinFin: airframe('Boom fin', 9, 360, .005, .55, { tailTrim:-.155, finRatio:1.2, radiusM: 1.2 }),
  twinBridge: airframe('Joining elevator', 6, 215, .004, 1.1, { tailTrim:-.155 }),

  longRoot: airframe('Long wing · root', 25, 565, .008, 2.76),
  longPanel: airframe('Long wing · inner', 20, 435, .006, 2.4),
  longOuter: airframe('Long wing · outer', 14, 390, .005, 1.88, { aileron:true }),
  longTip: airframe('Long wing · winglet', 10, 310, .003, 1.15),
  swiftRoot: airframe('Swept wing · root', 24, 565, .009, 3.04),
  swiftPanel: airframe('Swept wing · outer', 16, 475, .007, 2.65, { aileron:true }),
  swiftTip: airframe('Swept wing · tip', 10, 320, .005, 1.48),
  gullRoot: airframe('Gull root · hidden device', 100, 2890, .012, 3.72, {
    ...concealed, intakeKW: 17, coolingKW: 1,
  }),
  gullPanel: airframe('Gull wing · inner', 31, 665, .01, 3.33),
  gullOuter: airframe('Gull wing · outer', 22, 510, .008, 2.63, { aileron:true }),
  gullTip: airframe('Gull wing · tip', 15, 450, .005, 1.6),

  swanCanopy: airframe('Swan · canopy', 108, 1670, .023, 0, {
    ...swanWheel, gearZM:-.06, control: true, crew: 1, batteryKWh: 4, powerKW: .55, heatKW: .25,
  }),
  swanKeel: airframe('Swan · thermal battery keel', 105, 1510, .022, 2.4, {
    ...swanWheel, thermalKWh: 2, thermalChargeKW: 42, thermalDischargeKW: 44, coolingKW: 1,
  }),
  swanBoom: airframe('Swan · carbon boom', 22, 410, .006, 0, { bellyDepthM: .22 }),
  swanTail: airframe('Swan · swept V-tail', 29, 855, .012, 1.65, { tailTrim:-.23, finRatio:.65, radiusM: 1.65 }),
  swanRoot: swanPanel('root · hidden device', 105, 3450, .012, 3.77, 3.7, {
    ...concealed, intakeKW: 21.5, coolingKW: 1.5,
  }),
  swanInner: swanPanel('inner wing', 29, 865, .009, 3.67, 3.4),
  swanMid: swanPanel('mid wing', 27, 830, .008, 3.5, 3),
  swanOuter: swanPanel('outer wing', 24, 790, .007, 3.26, 2.7),
  swanSweep: swanPanel('swept wing', 21, 740, .006, 2.96, 2.25, { aileron:true }),
  swanWrist: swanPanel('tip extension', 16, 685, .005, 2.59, 1.8, { aileron:true }),
  swanTip: airframe('Swan · scimitar winglet', 11, 610, .003, 1.54),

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

/** Recognize an unpowered glider by its lifting surfaces even after a refit. */
export function isSailplane({ parts }) {
  return parts.some(({ type }) => CATALOG[type].group === 'Sailplane' && CATALOG[type].liftM2) &&
    !parts.some(({ type }) => CATALOG[type].thrustN || CATALOG[type].rcsN);
}

/** Scale tankage and mass by volume, thrust and heat exchange by area. */
export function stats({ type, scale = 1 }) {
  const spec = CATALOG[type];
  if (scale === 1) return spec;
  const result = { ...spec };
  for (const key of ['massKg', 'fuelKg', 'batteryKWh', 'thermalKWh', 'wheelCapacityNms', 'payloadKg', 'price']) {
    if (spec[key]) result[key] *= scale ** 3;
  }
  for (const key of ['maxLoadN', 'dragM2', 'liftM2', 'thrustN', 'rcsN', 'gyroNm', 'powerKW', 'outputKW',
    'heatKW', 'coolingKW', 'intakeKW', 'thermalKW', 'thermalChargeKW', 'thermalDischargeKW',
    'chuteM2', 'sailM2', 'solarM2', 'solarSkinM2']) {
    if (spec[key]) result[key] *= scale ** 2;
  }
  result.crew = Math.floor(spec.crew * scale ** 3);
  result.price = Math.ceil(result.price);
  return result;
}
