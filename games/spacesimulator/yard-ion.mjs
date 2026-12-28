import { Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { createFlight, STEP } from './yard-flight.mjs';
import { EARTH_RADIUS, vehicle, resolveForces } from './yard-engineering.mjs';
import { runSystems, stress } from './yard-systems.mjs';

export const ION_ALTITUDE = 200000, ION_RADIUS = EARTH_RADIUS + ION_ALTITUDE;
export const ION_MU = 3.986004418e14, ION_SPEED = Math.sqrt(ION_MU / ION_RADIUS);
const gravity = ION_MU / ION_RADIUS**2;
const maxStep = 720;
const liftError = 'Insufficient lift at 200 km. Add heat sources or lift devices.';
const powerError = 'Insufficient electrical power. Add generation or reduce throttle.';

/** A sunlit, circular track in a local level frame. Forward points along −Z. */
export function createIonFlight(bp, { mode, budget, loads, priority } = {}) {
  const f = createFlight(bp, {
    mode, budget, loads, priority, environment:'air', altitudeGravity:true, gravity, field:'hover',
    position:[0,ION_ALTITUDE,0], velocity:[0,0,0],
  });
  f.ion = { speed:0, arc:0, coast:false, warp:1 };
  const ship = vehicle(f.blueprint,f);
  const main = ship.engines.filter(({b}) => b.thrustN);
  if (!main.length || main.some(({b}) => b.part.type!=='ion' || b.forward.z!==-1)) {
    throw new Error('Use only forward-facing ion drives for main thrust.');
  }
  if (!ship.usable.xenon) throw new Error('Add a xenon bottle.');
  if (!(ship.report.contra?.relief>=1-1e-10)) throw new Error(liftError);
  const { control, cooling, systems } = ship.demand;
  if (ship.report.outputKW<control+cooling+systems) throw new Error(powerError);
  return f;
}

// Integrate −ve log(1 − t·flow/m) for distance. The series avoids loss of
// precision at normal time where the mass fraction per tick is tiny.
function meanGain(ve, fraction) {
  if (fraction < .001) return ve*fraction*(.5+fraction*(1/6+fraction*(1/12+fraction/20)));
  return ve*(1+(1-fraction)*Math.log1p(-fraction)/fraction);
}

function sample(f,ship,throttle,dt,ve=0,flow=0) {
  const { massKg } = ship.report;
  const requiredLift = fraction => {
    const speed = f.ion.speed-ve*Math.log1p(-fraction);
    return massKg*(1-fraction)*(gravity-speed**2/ION_RADIUS);
  };
  let liftN = requiredLift(0), endLiftN = liftN;
  if (ship.report.contra.liftN+1e-7 < liftN) return { error:liftError };
  if (throttle && dt>STEP) {
    // The field supplies less electricity as mass falls and speed rises.
    // Integrate its load with Simpson's rule before assigning heat and power.
    const fraction = flow*throttle*dt/massKg;
    endLiftN = requiredLift(fraction);
    liftN = (liftN+4*requiredLift(fraction/2)+endLiftN)/6;
    const centripetalMS2 = gravity-liftN/massKg;
    if (ship.thermal) ship.thermal.intake.centripetalMS2 = centripetalMS2;
    else ship = vehicle(f.blueprint,f,{centripetalMS2});
  }
  // Stage the inventories until this whole interval can be supported.
  const next = { ...f, fuelKg:{...f.fuelKg}, health:{...f.health} };
  if (f.thermalReactor) next.thermalReactor = {...f.thermalReactor};
  const systems = runSystems(next,ship,{throttle},new Vector3(),null,dt);
  const { contra, thermalReactor, thermalBattery, solar, outputKW, batteryKWh } = ship.report;
  if (contra.liftN+1e-7 < liftN) return { error:liftError };
  if (Object.values(systems.allocation).some(value => value<1-1e-10)) return { error:powerError };
  // Check the battery's discharge rate at minimum field generation too.
  const dropKW = liftN>0 ? contra.outputKW*(1-endLiftN/liftN) : 0;
  if (systems.powerKW > outputKW-dropKW+4*batteryKWh+1e-8) return { error:powerError };
  const forces = resolveForces(ship);
  if (forces.torque.length()>ship.control*18000 || forces.loadRatio>1) return { error:'Balance the ion drives.' };
  stress(next,ship,forces,systems,{heatKW:0},dt);
  if (next.heat>=1 || next.thermalReactor?.status==='tripped') return { error:'Overheating. Add cooling.' };
  const readings = {
    ...systems, contra, thermalReactor, thermalBattery, solar,
    liftN:contra.liftN, dragN:0, loadRatio:forces.loadRatio, weakId:forces.weakId,
  };
  return { next, readings };
}

function segment(f,throttle,limit) {
  const { ion } = f;
  const ship = vehicle(f.blueprint,f);
  const { massKg } = ship.report;
  if (ion.coast) throttle = 0;
  let thrust = 0, flow = 0;
  for (const drive of ship.drives) if (!drive.b.rcsN) {
    thrust += drive.rated;
    flow += drive.flow;
  }
  if (!ship.control) { f.result='Command lost.'; return 0; }
  if (throttle && !flow) { f.result='No usable xenon or ion drive.'; return 0; }
  const ve = flow ? thrust/flow : 0;
  const cutoff = throttle ? -massKg*Math.expm1((ion.speed-ION_SPEED)/ve)/(flow*throttle) : Infinity;
  const empty = throttle ? ship.usable.xenon/(flow*throttle) : Infinity;
  let dt = Math.min(limit,cutoff,empty);
  if (!(dt>0)) { f.result='Unable to advance the ion burn.'; return 0; }
  let trial = sample(f,ship,throttle,dt,ve,flow);
  // Resolve a power, heat or reserve boundary to within one simulated second.
  while (trial.error && dt>1) {
    dt /= 2;
    trial = sample(f,vehicle(f.blueprint,f),throttle,dt,ve,flow);
  }
  if (trial.error) { f.result=trial.error; return 0; }
  const { next, readings } = trial;
  const fraction = ve ? readings.thrustN*dt/(ve*massKg) : 0;
  ion.arc += dt*(ion.speed+meanGain(ve,fraction));
  ion.speed -= ve*Math.log1p(-fraction);
  f.position[2] = -ion.arc || 0;
  f.velocity[2] = -ion.speed || 0;
  f.elapsed += dt;
  f.readings = readings;
  f.batteryKWh = next.batteryKWh;
  f.fuelKg = next.fuelKg;
  if (f.thermalKWh) f.thermalKWh = next.thermalKWh;
  f.heat = next.heat;
  if (dt===cutoff) {
    if (Math.abs(ion.speed-ION_SPEED)>1e-8) { f.result='Burn fell short of circular speed.'; return dt; }
    ion.cutoff = f.elapsed;
    ion.speed = ION_SPEED;
    f.velocity[2] = -ION_SPEED;
    f.field = 0;
    const idle = sample(f,vehicle(f.blueprint,f),0,STEP);
    if (idle.error) f.result = idle.error;
    else {
      ion.coast = true;
      f.readings = idle.readings;
    }
  } else if (dt===empty) f.result = 'Xenon depleted before circular speed.';
  return dt;
}

/** Advance simulated seconds, splitting at depletion, cutoff and thermal limits. */
export function stepIonFlight(f,throttle,dt) {
  if (!Number.isFinite(throttle) || throttle<0 || throttle>1 ||
      !Number.isFinite(dt) || dt<0 || dt>365*86400) throw new Error('Invalid ion flight command.');
  while (dt>0 && !f.result) dt -= segment(f,throttle,Math.min(dt,maxStep));
  return f;
}
