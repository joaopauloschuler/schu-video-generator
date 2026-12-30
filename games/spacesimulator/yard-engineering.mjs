import { Matrix3, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { PITCH, links, stats, forward, isSailplane, orient, validateBlueprint } from './yard-blueprint.mjs';
import { wingProfile } from './yard-wings.mjs';
import { contraPerformance, G } from './yard-contra.mjs';
import { EARTH_RADIUS, earthDensity, earthGravity, massCentre } from './yard-earth.mjs';
import { EARTH_RADIUS_RATIO, solarHeat } from './yard-solar.mjs';
import { planSystems } from './yard-systems.mjs';
import { allocateHeat, reactorHeat } from './yard-thermal.mjs';

export const BUDGET = 65000;
export { G, EARTH_RADIUS };
const layouts = new WeakMap();

// Keep immutable geometry and a shortest path to the root for each joint.
function layout(bp) {
  if (layouts.has(bp)) return layouts.get(bp);
  const byId = new Map(bp.parts.map(part => [part.id, {
    ...stats(part), part, id: part.id, at: new Vector3(...part.at).multiplyScalar(PITCH),
    forward: new Vector3(...forward(part)), up: new Vector3(...orient(part, [0,1,0])),
    neighbors: [], parent: -1,
  }]));
  for (const [a,b] of links(bp)) {
    byId.get(a.id).neighbors.push(byId.get(b.id));
    byId.get(b.id).neighbors.push(byId.get(a.id));
  }
  const root = byId.get(bp.root);
  const ordered = [root];
  for (const [index, block] of ordered.entries()) {
    for (const other of block.neighbors) {
      if (other === root || other.parent !== -1) continue;
      other.parent = index;
      ordered.push(other);
    }
  }
  layouts.set(bp, ordered);
  return ordered;
}

export function checkLoads(bp, loads) {
  if (!Array.isArray(loads) || loads.length > 256) throw new Error('Invalid payload list.');
  return loads.map(load => {
    if (!load || !bp.parts.some(p => p.id === load.id) ||
        !Number.isFinite(load.massKg) || load.massKg <= 0 || load.massKg > 1e9 ||
        !Array.isArray(load.at) || load.at.length !== 3 ||
        ![0,1,2].every(i => Number.isFinite(load.at[i]) && Math.abs(load.at[i]) <= 1e5)) {
      throw new Error('Mount each payload on a block and specify mass in kg and centre in metres.');
    }
    return { id: load.id, massKg: load.massKg, at: [...load.at] };
  });
}

function addInertia(tensor, r, mass, side = 0) {
  const { x,y,z } = r, d = side * side / 6;
  const m = tensor.elements;
  m[0] += mass * (y*y + z*z + d);
  m[4] += mass * (x*x + z*z + d);
  m[8] += mass * (x*x + y*y + d);
  m[1] = m[3] -= mass * x*y;
  m[2] = m[6] -= mass * x*z;
  m[5] = m[7] -= mass * y*z;
}

/** Rebuild mass properties and available systems from the remaining tanks and hardware. */
export function vehicle(bp, state, ambient) {
  const blocks = layout(bp);
  const health = state.health, fuel = state.fuelKg;
  const air = state.environment === 'air' && !state.ion;
  const com = new Vector3();
  const inertia = new Matrix3().multiplyScalar(0);
  const report = {
    massKg: 0, dryMassKg: 0, fuelKg: 0, loadKg: 0, payloadKg: 0, crew: 0, cost: 0, stage: 0,
    batteryKWh: 0, outputKW: 0, coolingKW: 0, liftM2: 0, dragM2: 0, rcsN: 0, propellant: {},
    wheelCapacityNms: 0, wheelMomentumNms: state.wheelMomentumNms?.slice() ?? [0,0,0],
  };
  const demand = { control: 0, cooling: 0, systems: 0, drive: 0, rcs: 0 };
  const usable = {}, tanks = {}, drives = [], engines = [];
  let control = 0, passiveKW = 0, intakeKW, thermalKW, cells, solar = false;
  const bodies = blocks.map(b => {
    const h = health?.[b.id] ?? 1;
    const kg = fuel?.[b.id] ?? b.fuelKg;
    const mass = b.massKg + kg;
    report.massKg += mass;
    report.dryMassKg += b.massKg;
    report.fuelKg += kg;
    report.stage = Math.max(report.stage, b.part.stage);
    report.cost += b.price;
    const wing = b.pressure && wingProfile(b,state.sweep);
    const arm = b.at.clone();
    if (wing) arm.addScaledVector(wing.offset,.72);
    report.dragM2 += wing?.dragM2 ?? b.dragM2;
    report.liftM2 += (wing?.liftM2 ?? b.liftM2) * h;
    report.crew += b.crew;
    for (const key of ['outputKW','coolingKW','batteryKWh','payloadKg']) report[key] += b[key] * h;
    com.addScaledVector(arm, mass);
    if (b.fuelKg) {
      report.propellant[b.fuel] = (report.propellant[b.fuel] ?? 0) + kg;
      if (h && kg > 0) {
        usable[b.fuel] = (usable[b.fuel] ?? 0) + kg;
        (tanks[b.fuel] ??= []).push(b.id);
      }
    }
    if (b.control) control += h * b.part.scale ** 2;
    if (b.wheelCapacityNms) report.wheelCapacityNms += b.wheelCapacityNms * h;
    if (b.gyroNm) report.gyroNm = (report.gyroNm ?? 0) + b.gyroNm * h;
    if (b.solarM2 || b.solarSkinM2) solar = true;
    if (b.thermalKW) thermalKW = (thermalKW ?? 0) + b.thermalKW * h;
    if (b.thermalKWh) (cells ??= []).push({ b,h });
    if (b.intakeKW) intakeKW = (intakeKW ?? 0) + b.intakeKW * h;
    const bus = b.control ? 'control' : b.coolingKW ? 'cooling' : 'systems';
    if (!b.thrustN && !b.rcsN) {
      demand[bus] += b.powerKW * h;
      if (!b.powerKW) passiveKW += b.heatKW * h;
    }
    return { b, h, bus, mass, jointMass: mass, arm, wing, force: new Vector3() };
  });
  report.commandNm = control * 18000;
  for (const load of state.loads ?? []) {
    report.loadKg += load.massKg;
    report.massKg += load.massKg;
    com.addScaledVector(new Vector3(...load.at), load.massKg);
    bodies.find(item => item.b.id === load.id).jointMass += load.massKg;
  }
  com.divideScalar(report.massKg);
  const altitude = state.site ? massCentre(state,com).y :
    Math.max(0, state.position?.[1] ?? (air && isSailplane(bp) ? 0 : 1200));
  const density = ambient?.densityKgM3 ?? (state.site ? earthDensity(altitude) :
    air ? 1.225 * Math.exp(-altitude / 8500) : 0);
  const radius = EARTH_RADIUS + altitude;
  if (state.site) report.altitude = altitude;
  // Ships with external heat can keep climbing above the atmosphere.
  const altitudeGravity = state.altitudeGravity ?? (solar || thermalKW !== undefined || !!cells);
  const radiusRatio = air ? (altitudeGravity ? EARTH_RADIUS / radius : 1) : EARTH_RADIUS_RATIO;
  report.gravity = ambient?.gravity ?? state.gravity ?? (state.site ? earthGravity(radius) : G * radiusRatio**2);
  if (solar) report.solar = solarHeat(bodies,state);
  if (thermalKW !== undefined) report.thermalReactor = reactorHeat(thermalKW,state);
  const intake = intakeKW !== undefined && {
    intakeKW, massKg: report.massKg, field: state.field, climbMS: air || state.site ? state.velocity?.[1] : 0,
    centripetalMS2: state.site ? (state.velocity[0]**2+state.velocity[2]**2)/radius :
      state.ion ? state.ion.speed**2/radius : 0,
    gravity: report.gravity, densityKgM3: density,
    temperatureK: air ? Math.max(216.65,288.15 - .0065 * altitude) : 0, ...ambient,
  };
  const thermal = { intake, cells, passiveKW, generationKW:report.outputKW };
  if (intake || cells || solar || report.thermalReactor) allocateHeat(report,thermal,state);
  for (const load of state.loads ?? []) addInertia(inertia, new Vector3(...load.at).sub(com), load.massKg);
  for (const body of bodies) {
    const { b, arm, mass, h } = body;
    arm.sub(com);
    addInertia(inertia, arm, mass, 1.6 * b.part.scale);
    if (body.wing) {
      body.pressureArm = body.wing.offset.clone().add(b.at).sub(com);
      // Account for the spread of skin and spars about the panel's centre.
      addInertia(inertia, body.wing.offset, .3*mass);
    }
    if (!h || !(b.thrustN || b.rcsN)) continue;
    engines.push(body);
    if (!usable[b.fuel]) continue;
    const inlet = b.airOnly ? Math.min(1, density / 0.9) : 1;
    if (!inlet) continue;
    body.bus = b.rcsN ? 'rcs' : 'drive';
    body.rated = (b.rcsN || b.thrustN) * h * inlet;
    body.flow = body.rated / (G * b.ispS);
    body.wallKW = b.heatKW * h * inlet;
    if (!b.rcsN) demand.drive += b.powerKW * h;
    if (b.rcsN) report.rcsN += body.rated;
    drives.push(body);
  }
  return { report, bodies, com, inertia, density, control, demand, usable, tanks, drives, engines,
    ...((cells || intake) && { thermal }) };
}

/** Internal three-axis torque limit in N·m. Add-on rotors draw continuous Systems power. */
export function wheelTorque({ commandNm, gyroNm = 0 }, allocation) {
  if (!commandNm) return 0;
  return (commandNm + gyroNm * (allocation?.systems ?? 1)) * (allocation?.control ?? 1);
}

// Each body axis has signed storage. Positive torque on the hull spins
// that wheel down, so its travel ends at the negative limit.
function wheelTravel(capacity, stored, demand) {
  return Math.max(0,capacity + Math.sign(demand)*stored);
}

/** Constant hull torque in N·m. Default to holding against full main thrust. */
export function wheelProjection(report, demandNm = report.torqueNm.map(n => -n), allocation) {
  const limitNm = wheelTorque(report,allocation);
  const marginNm = limitNm - Math.hypot(...demandNm);
  let saturationS = Infinity;
  demandNm.forEach((demand,i) => {
    if (!demand) return;
    const travel = wheelTravel(report.wheelCapacityNms,report.wheelMomentumNms[i],demand);
    saturationS = Math.min(saturationS,travel/Math.abs(demand));
  });
  return { limitNm, marginNm, available:limitNm>0, saturated:saturationS===0, saturationS:marginNm<0 ? 0 : saturationS };
}

/** Apply the shared electrical torque limit and store the opposite impulse in the rotors. */
export function driveWheels(f, report, wheelDemandNm, allocation, dt) {
  const limit = wheelTorque(report,allocation), capacity = report.wheelCapacityNms;
  const stored = f.wheelMomentumNms;
  const torque = wheelDemandNm.map((demand,i) => {
    const travel = wheelTravel(capacity,stored[i],demand);
    return Math.sign(demand)*Math.min(Math.abs(demand),travel/dt);
  });
  const requested = Math.hypot(...torque);
  const wheelDeliveredNm = requested>limit ? torque.map(n => n*(limit/requested)) : torque;
  f.wheelMomentumNms = stored.map((n,i) => Math.min(capacity,Math.max(-capacity,n-wheelDeliveredNm[i]*dt)));
  return { wheelDemandNm, wheelDeliveredNm, wheelDuty:limit ? Math.min(1,requested/limit) : 0 };
}

/** Resolve body forces, torque and joint reactions from the tips to the root. */
export function resolveForces(ship, omega = new Vector3(), torque = new Vector3()) {
  const force = new Vector3();
  for (const body of ship.bodies) {
    force.add(body.force);
    torque.add((body.pressureArm ?? body.arm).clone().cross(body.force));
  }
  const accel = force.clone().divideScalar(ship.report.massKg);
  let loadRatio = 0, weakId = null;
  for (let i = ship.bodies.length - 1; i >= 0; i--) {
    const { b, h, arm, wing, jointMass, force: applied } = ship.bodies[i];
    const reaction = omega.clone().cross(omega.clone().cross(arm)).add(accel).multiplyScalar(jointMass);
    reaction.sub(applied);
    // A metre of lever arm on a standard root converts bending moment
    // into equivalent spar load. A wider mount increases that lever.
    const bending = wing ? wing.offset.clone().cross(applied).length()/b.part.scale : 0;
    const ratio = Math.hypot(Math.max(reaction.length(), applied.length()),bending) / (b.maxLoadN * (0.35 + 0.65 * h));
    if (ratio > loadRatio) { loadRatio = ratio; weakId = b.id; }
    if (b.parent >= 0) ship.bodies[b.parent].force.sub(reaction);
  }
  return { force, torque, loadRatio, weakId };
}

// Integrate one ideal rocket-equation segment per propellant depletion.
// All installed main engines fire together, with no intermediate staging.
function endurance({ drives, usable, report }) {
  let mass = report.massKg, burnS = 0, deltaV = 0;
  const groups = {};
  for (const { b, rated, flow } of drives) {
    if (b.rcsN) continue;
    const group = groups[b.fuel] ??= { flow: 0, force: new Vector3() };
    group.flow += flow;
    group.force.addScaledVector(b.forward, rated);
    group.end = usable[b.fuel] / group.flow;
  }
  const groupsByEnd = Object.values(groups).sort((a,b) => a.end - b.end);
  while (groupsByEnd.length) {
    const force = new Vector3();
    let flow = 0;
    for (const g of groupsByEnd) { force.add(g.force); flow += g.flow; }
    const end = groupsByEnd.shift().end;
    const next = mass - (end - burnS) * flow;
    deltaV += force.length() / flow * Math.log(mass / next);
    burnS = end;
    mass = next;
  }
  return { burnS, deltaV };
}

function checks(bp, ship, report, options, contra) {
  const { batteryKWh, powerKW, coolingKW, heatKW, cost, thrustN, rcsN, budget, loadRatio } = report;
  const sailplane = options.environment === 'air' && isSailplane(bp);
  // Check launch capability at the runway, leaving live generation and lift untouched.
  const full = (sailplane || options.grounded) && contra ? contraPerformance({
    intakeKW:contra.intakeKW, massKg:report.massKg, densityKgM3:1.225, temperatureK:288.15,
  }) : options.site && contra ? contraPerformance({
    intakeKW:contra.intakeKW, massKg:report.massKg, gravity:report.gravity, externalKW:contra.availableKW,
  }) : contra;
  const outputKW = (report.startKW ?? report.outputKW) + ((full?.outputKW ?? 0) - (contra?.outputKW ?? 0));
  const { bodies, demand, engines, usable } = ship;
  const issues = [], warnings = [];
  if ((report.solar || report.thermalReactor || report.thermalBattery) && !contra?.intakeKW) warnings.push('Fit a Contraentropic Device to convert heat.');
  const canRecover = contra?.intakeKW && !options.bypassRecovery && (report.burn || report.recovery.equipmentKW || rcsN || options.environment==='air');
  if (report.thermalBattery && !report.thermalBattery.storedKWh && !report.solar && !report.thermalReactor && !canRecover) {
    warnings.push('Fit solar thermal panels or a thermal reactor to charge the Thermal Battery.');
  }
  if (cost > budget) issues.push(`Reduce the build cost by ${cost - budget} credits.`);
  if (!ship.control) issues.push('Repair a command block.');
  if (outputKW < demand.control + demand.systems + demand.cooling) issues.push('Add a Solar array or Fission reactor for idle power.');
  for (const family of new Set(engines.map(({ b }) => b.fuel))) {
    if (!usable[family]) issues.push(`Fit or refill a ${family} tank.`);
  }
  const station = options.environment !== 'air' && bodies.some(({ b, h }) => h && b.part.type === 'dock');
  const canLift = options.environment === 'air' ? full?.relief >= 1 : full?.liftN > 0;
  if (sailplane) {
    if (!(full?.relief > 1)) issues.push('Fit enough contraentropic lift to exceed the weight on the runway.');
  } else if (!thrustN && !rcsN && !station && !canLift) {
    issues.push('Fit a working drive, RCS or an orbital docking port.');
  }
  if (loadRatio > 1) issues.push(`Reinforce ${report.weakId} or reduce thrust.`);
  if (ship.engines.some(({ b }) => b.airOnly) && !ship.density) warnings.push('Air turbines are offline in orbit.');
  if (powerKW > outputKW + 4 * batteryKWh) issues.push('Add power or batteries to reach full thrust.');
  else if (powerKW > (report.burn?.outputKW ?? outputKW)) warnings.push('Full thrust drains the battery.');
  if (heatKW > coolingKW) {
    const chargeLossKW = (report.burn ?? report).solar?.chargeLossKW ?? 0;
    warnings.push(heatKW-chargeLossKW <= coolingKW ? 'Solar charging warms the hull. Stow panels if heat rises.' :
      'Add cooling or shorten burns to avoid overheating.');
  }
  if (new Vector3(...report.torqueNm).length() > 1) warnings.push('Offset thrust turns the ship. Balance engines around the centre of mass.');
  if (!rcsN && !sailplane) warnings.push('Fit RCS for translation and braking.');
  if (options.environment === 'air' && !report.liftM2) {
    if (!report.contra) warnings.push('No lifting surfaces. Pitch up and use thrust to stay aloft.');
    else if (report.contra.relief < 1) warnings.push('The field offsets only part of your weight. Add thrust to stay aloft.');
  }
  if (options.mode !== 'engineering') return { warnings: [...issues, ...warnings], errors: [], canLaunch: true };
  return { warnings, errors: issues, canLaunch: !issues.length };
}

// Level, unassisted, one-g estimate at sea level. Use the same healthy
// lifting area and CL limits as the flight model. Fins cannot carry weight.
function wingEstimate({ bodies, report, com }) {
  const centre = new Vector3();
  let area = 0, capacity = 0;
  for (const { b,h,wing } of bodies) {
    if (!b.liftM2 || !h || !b.up.y || (wing && b.forward.z!==-1)) continue;
    const panel = (wing?.liftM2 ?? b.liftM2)*h;
    const lift = panel*(wing?.maxCL ?? 1.25);
    area += panel;
    capacity += lift;
    centre.addScaledVector(b.at,lift);
    if (wing) centre.addScaledVector(wing.offset,lift);
  }
  if (!capacity) return;
  report.wing = {
    loading:report.massKg/area, stallMS:Math.sqrt(2*report.massKg*G/(1.225*capacity)),
    centre:centre.divideScalar(capacity).toArray(), lateral:centre.x-com.x, aft:centre.z-com.z,
  };
}

/** Estimate simultaneous full main thrust at the current mass and inlet density. */
export function analyze(blueprint, options = {}) {
  const bp = validateBlueprint(blueprint);
  const budget = options.budget ?? BUDGET;
  if (!Number.isFinite(budget) || budget < 0) throw new Error('Use a nonnegative credit budget.');
  const ship = vehicle(bp, { ...options, loads: checkLoads(bp, options.loads ?? []) });
  const { bodies, report, drives, inertia, demand, com } = ship;
  if (report.liftM2) wingEstimate(ship);
  const centre = new Vector3();
  let grossThrustN = 0, heatKW = 0;
  for (const { b,h } of bodies) if (!b.thrustN && !b.rcsN) heatKW += b.heatKW * h;
  for (const { b,wallKW,rated,force } of drives) {
    if (b.rcsN) continue;
    grossThrustN += rated;
    centre.addScaledVector(b.at, rated);
    heatKW += wallKW;
    force.addScaledVector(b.forward, rated);
  }
  // Launch checks use independent power. The idle and full-throttle
  // previews each start from that same supply and spend no inventory.
  const startContra = report.contra;
  if (startContra) {
    report.startKW = report.outputKW;
    const dt = ship.thermal.dt;
    let burn;
    if (grossThrustN) {
      report.burn = {
        dryMassKg:report.dryMassKg, batteryKWh:report.batteryKWh, outputKW:report.startKW,
        solar:report.solar && { ...report.solar },
        thermalReactor:report.thermalReactor && { ...report.thermalReactor },
      };
      burn = planSystems(options,{...ship,report:report.burn},ship.control ? 1 : 0,0,dt);
    }
    const idle = planSystems(options,ship,0,0,dt);
    ({heatKW,coolingKW:report.coolingKW} = burn ?? idle);
  } else heatKW += (report.thermalReactor?.unusedKW ?? 0) + (report.solar?.chargeLossKW ?? 0);
  const { force, torque, loadRatio, weakId } = resolveForces(ship);
  const thrustN = force.length(), acceleration = thrustN / report.massKg;
  // From rest, angular acceleration is I⁻¹τ. Ignore cancellation noise below
  // a sub-nanometre effective lever arm, even for opposing main drives.
  const turnAxis = torque.length() > grossThrustN * 1e-10
    ? torque.clone().applyMatrix3(inertia.clone().invert()).normalize().toArray() : null;
  Object.assign(report, endurance(ship), {
    com: com.toArray(), inertia: [0,4,8].map(i => inertia.elements[i]),
    thrustN, grossThrustN, thrust: force.toArray(), torqueNm: torque.toArray(), turnAxis,
    thrustCenter: grossThrustN ? centre.divideScalar(grossThrustN).toArray() : null,
    acceleration, twr: acceleration / G, heatKW, budget, loadRatio, weakId,
    powerKW: demand.control + demand.cooling + demand.systems + demand.drive,
  });
  return Object.assign(report, checks(bp, ship, report, options, startContra));
}
