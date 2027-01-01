import { Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { G } from './yard-contra.mjs';
import { damage } from './yard-service.mjs';
import { allocateHeat, hullCapacityKJ, transferHeat, tripReactor } from './yard-thermal.mjs';

export const PRIORITIES = ['balanced', 'drive', 'cooling', 'systems'];
const clamp = value => Math.max(0, Math.min(1, value));
const reentryToHullKW = (report,air) => (air?.heatKW ?? 0) - (report.recovery?.reentryRecoveredKW ?? 0);

// Flight electronics stay on first. Then either split the remaining power
// proportionally or protect the chosen bus before sharing the balance.
function distribute(f, ship, demand, dt) {
  const { batteryKWh, outputKW } = ship.report;
  const capacity = outputKW + Math.min(4 * batteryKWh, (f.batteryKWh ?? batteryKWh) * 3600 / dt);
  let available = capacity;
  const allocation = {};
  function supply(keys) {
    const request = keys.reduce((total,key) => total + demand[key], 0);
    const fraction = request ? clamp(available / request) : 1;
    for (const key of keys) allocation[key] = fraction;
    available = Math.max(0, available - request);
  }
  supply(['control']);
  supply(['rcs']);
  if (f.priority && f.priority !== 'balanced') supply([f.priority]);
  supply(['drive','cooling','systems'].filter(key => key !== f.priority));
  const powerKW = capacity - available;
  return { allocation, powerKW };
}

function drawFuel(ship, fuelKg, consumed) {
  for (const [family, amount] of Object.entries(consumed)) {
    // Cross-feed in proportion to remaining mass so paired tanks stay balanced.
    const factor = clamp(1 - amount / ship.usable[family]);
    for (const id of ship.tanks[family]) fuelKg[id] *= factor;
  }
}

// Deduct directed jet energy and the catalog wall load once. Methalox
// includes oxygen. Turbine Isp counts only fuel, so approximate the static
// jet as 50 kg of air per kg of kerosene at the same total momentum.
function hotGasKW({ b,flow,duty,wasteKW }) {
  if (!duty) return 0;
  const jetKJPerKg = (G*b.ispS)**2/2000;
  let heatKJPerKg;
  if (b.fuel==='methalox') heatKJPerKg = 10020 - jetKJPerKg;
  else if (b.airOnly) heatKJPerKg = 43000 - jetKJPerKg/51;
  // Assume 90% nozzle efficiency for the nuclear thermal and fusion drives.
  else if (b.fuel==='hydrogen' || b.fuel==='deuterium') heatKJPerKg = jetKJPerKg*(1/.9-1);
  else return 0; // Ion thrusters have only their modeled electrical waste.
  return Math.max(0,flow*duty*heatKJPerKg-wasteKW);
}

/** Plan delivered power, drive duty and heat on a disposable vehicle without spending inventory. */
export function planSystems(f, ship, throttle, rcs, dt, air) {
  const { drives, report, usable, thermal } = ship;
  if (!Number.isFinite(dt) || dt<=0) throw new Error('Invalid systems duration.');
  if (thermal && thermal.dt!==dt) allocateHeat(report,thermal,f,dt);
  const demand = { ...ship.demand, drive:0, rcs:0 };
  const requested = {};
  for (const { b,flow } of drives) {
    requested[b.fuel] = (requested[b.fuel] ?? 0) + flow * dt * (b.rcsN ? rcs : throttle);
  }
  for (const body of drives) {
    const { b,h } = body;
    const fraction = requested[b.fuel] ? Math.min(1, usable[b.fuel] / requested[b.fuel]) : 1;
    body.duty = fraction * (b.rcsN ? rcs : throttle);
    demand[body.bus] += b.powerKW * h * body.duty;
  }
  // Only independent sources can start a load. Credit its waste after the power split.
  const { allocation, powerKW } = distribute(f, ship, demand, dt);
  for (const body of drives) body.duty *= allocation[body.bus] * allocation.control;
  let engineWallKW = 0, engineGasKW = 0, equipmentKW = 0, coolingKW = 0;
  for (const body of ship.bodies) {
    const { b,h,bus,duty } = body;
    const level = b.thrustN || b.rcsN ? duty ?? 0 : b.powerKW ? allocation[bus] : 1;
    body.wasteKW = (body.wallKW ?? b.heatKW * h) * level;
    if (b.thrustN) {
      engineWallKW += body.wasteKW;
      engineGasKW += hotGasKW(body);
    } else equipmentKW += body.wasteKW;
    coolingKW += b.coolingKW * h * level;
  }
  const reentryKW = air?.heatKW ?? 0;
  if (thermal?.intake) allocateHeat(report,thermal,f,dt,{engineWallKW,engineGasKW,reentryKW,equipmentKW});
  const r = report.recovery;
  const engineFraction = r && engineWallKW ? r.engineWallRecoveredKW/engineWallKW : 0;
  const equipmentFraction = r && equipmentKW ? r.equipmentRecoveredKW/equipmentKW : 0;
  let heatKW = (report.solar?.chargeLossKW ?? 0) + (r?.gasChargeLossKW ?? 0), peak = 0, hotId = null;
  for (const { b,h,wasteKW } of ship.bodies) {
    const surplus = b.thermalKW && report.thermalReactor.capacityKW
      ? report.thermalReactor.unusedKW * b.thermalKW * h / report.thermalReactor.capacityKW : 0;
    const waste = wasteKW * (1-(b.thrustN ? engineFraction : equipmentFraction)) + surplus;
    heatKW += waste;
    if (waste > peak) { peak = waste; hotId = b.id; }
  }
  const hullDrawKW = report.recovery?.hullDrawKW ?? 0;
  if (hullDrawKW) {
    // Radiators can only reject what the device leaves behind on a long step.
    const availableKW = f.heat*hullCapacityKJ(report)/dt + heatKW + reentryToHullKW(report,air);
    coolingKW = Math.min(coolingKW+hullDrawKW,availableKW);
  }
  return { powerKW, allocation, heatKW, coolingKW, hotId };
}

/** RCS commands specify direction and duty. Braking uses the shortest opposing burn. */
export function runSystems(f, ship, controls, direction, velocity, dt, air) {
  const { drives, report, control, thermal } = ship;
  if (controls.brake && report.rcsN) {
    direction.copy(velocity).multiplyScalar(-report.massKg / (dt * report.rcsN)).clampLength(0, 1);
  }
  const throttle = controls.brake || !control ? 0 : clamp(controls.throttle ?? 0);
  const rcs = control ? direction.length() : 0;
  const plan = planSystems(f,ship,throttle,rcs,dt,air);
  const consumed = {};
  direction.normalize();
  let thrustN = 0, rcsN = 0;
  for (const body of drives) {
    const { b, flow, force, rated } = body;
    const value = rated * body.duty;
    force.addScaledVector(b.rcsN ? direction : b.forward, value);
    if (b.rcsN) rcsN += value;
    else thrustN += value;
    consumed[b.fuel] = (consumed[b.fuel] ?? 0) + body.duty * flow * dt;
  }
  drawFuel(ship, f.fuelKg, consumed);
  if (thermal?.cells) transferHeat(f,ship,dt);
  f.batteryKWh = Math.max(0, Math.min(report.batteryKWh, f.batteryKWh + (report.outputKW - plan.powerKW) * dt / 3600));
  return { ...plan, thrustN, rcsN };
}

/** Per-panel lift and parasitic drag using relative wind in the ship frame. */
export function atmosphere(f, ship, velocity, dt, freeGlide = false, airbrake = false) {
  const speed = velocity.length();
  const q = 0.5 * ship.density * speed ** 2;
  let liftN = 0, dragN = 0, heatKW = 0;
  if (!q) return { liftN, dragN, q, heatKW };
  const course = velocity.clone().normalize();
  const lift = new Vector3();
  for (const body of ship.bodies) {
    const { b,h,force,wing } = body;
    const incidence = course.dot(b.up);
    const bias = wing?.bias ?? (b.part.type === 'wing' ? 0.22 : 0);
    const limit = wing?.maxCL ?? 1.25;
    // Moving sailplane surfaces use their local airflow after the control bus is allocated.
    const area = freeGlide && b.group==='Sailplane' ? 0 : (wing?.liftM2 ?? b.liftM2) * h;
    const drag = wing?.dragM2 ?? b.dragM2;
    const flow = wing ? Math.max(0,course.dot(b.forward)) : 1;
    const coefficient = flow*Math.max(-limit, Math.min(limit, bias - (wing?.slope ?? 3.5) * incidence));
    // Wing spoilers leave the tail effective. Add their drag once, even for manual panel lift.
    const spoiler = airbrake && b.group==='Sailplane' && b.liftM2 && b.tailTrim===undefined;
    body.liftFraction = spoiler ? .78 : 1;
    const normal = q * area * coefficient * body.liftFraction;
    lift.copy(b.up).addScaledVector(course, -incidence).multiplyScalar(normal);
    const chute = f.chute ? (b.chuteM2 ?? 0) * h : 0;
    body.drag = q * (drag + chute + (spoiler ? .055*b.liftM2*h : 0) + area * (wing?.induced ?? .07) * coefficient ** 2);
    force.add(lift);
    liftN += lift.length();
    dragN += body.drag;
    heatKW += drag * q * speed * 0.000003 * (wing?.heating ?? 1);
    if (chute && q > 1600) damage(f, b.id, dt * (q / 1600 - 1));
  }
  // Integrate dv/dt = -k v² over this step. A large canopy on a light
  // vehicle can otherwise reverse its velocity in one frame.
  const meanPressure = 1 / (1 + dragN * dt / (ship.report.massKg * speed));
  for (const body of ship.bodies) body.force.addScaledVector(course, -body.drag * meanPressure);
  return { liftN, dragN: dragN * meanPressure, q, heatKW };
}

export function stress(f, ship, forces, systems, air, dt) {
  const heatKW = systems.heatKW + reentryToHullKW(ship.report,air);
  const capacityKJ = hullCapacityKJ(ship.report);
  f.heat = Math.max(0, Math.min(2, f.heat + (heatKW - systems.coolingKW) * dt / capacityKJ));
  tripReactor(f);
  if (f.heat > 1) damage(f, systems.hotId ?? f.blueprint.root, (f.heat - 1) * dt * 0.6);
  if (forces.loadRatio > 1) damage(f, forces.weakId, (forces.loadRatio - 1) * dt * 0.8);
  return heatKW;
}
