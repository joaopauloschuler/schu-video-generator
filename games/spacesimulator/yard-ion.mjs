import { Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { createFlight, STEP } from './yard-flight.mjs';
import { vehicle, resolveForces, driveWheels, wheelProjection } from './yard-engineering.mjs';
import { runSystems, stress } from './yard-systems.mjs';
import { ION_ALTITUDE, ION_RADIUS, ION_MU, ION_SPEED } from './yard-earth.mjs';

export { ION_ALTITUDE, ION_RADIUS, ION_MU, ION_SPEED };
export const ION_CIRCUMFERENCE = 2*Math.PI*ION_RADIUS, ION_PERIOD = ION_CIRCUMFERENCE/ION_SPEED;
const gravity = ION_MU / ION_RADIUS**2;
export const MAX_ION_STEP = 720;
const speedTolerance = 1e-8;
const liftError = 'Insufficient lift at 200 km. Add heat sources or lift devices.';
const powerError = 'Insufficient electrical power. Add generation or reduce throttle.';

/** A sunlit, circular track in a local level frame. Forward points along −Z. */
export function createIonFlight(bp, { mode, budget, loads, priority } = {}) {
  const f = createFlight(bp, {
    mode, budget, loads, priority, environment:'air', altitudeGravity:true, gravity, field:'hover',
    position:[0,ION_ALTITUDE,0], velocity:[0,0,0],
  });
  f.ion = { speed:0, arc:0, coast:false, warp:1, auto:false, coastArc:0, verified:false };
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

// Xenon drains proportionally. Integrate the changing lever arm over a warped
// burn, even if the thrust line initially passes through the mass centre.
function holdIonAttitude(ship, forces, f, next, allocation, dt) {
  const { report } = ship;
  const demand = forces.torque.clone().negate();
  const shift = new Vector3();
  let spent = 0;
  for (const { b,arm } of ship.bodies) {
    if (b.fuel!=='xenon' || !b.fuelKg) continue;
    const kg = f.fuelKg[b.id]-next.fuelKg[b.id];
    shift.addScaledVector(arm,kg);
    spent += kg;
  }
  const fraction = spent/report.massKg;
  function meanShift(t) {
    const loss = t*fraction;
    return t*(loss<.00001 ? .5+loss/3 : (-Math.log1p(-loss)-loss)/loss**2);
  }
  const change = shift.cross(forces.force).divideScalar(report.massKg);
  const end = demand.clone().addScaledVector(change,-1/(1-fraction));
  const peak = Math.max(demand.length(),end.length());
  // A wheel can fill and then unload in one step. Its only interior
  // momentum extremum is where the torque on that axis changes sign.
  let saturated = false;
  for (let i=0;i<3;i++) {
    const start = demand.getComponent(i);
    if (start*end.getComponent(i)>=0) continue;
    const delta = change.getComponent(i);
    const t = start/(delta+start*fraction);
    const impulse = (start-delta*meanShift(t))*t*dt;
    if (Math.abs(report.wheelMomentumNms[i]-impulse)>report.wheelCapacityNms) saturated = true;
  }
  demand.addScaledVector(change,-meanShift(1));
  const request = demand.toArray();
  const { limitNm,saturationS } = wheelProjection(report,request,allocation);
  if (peak>limitNm || forces.loadRatio>1) return { error:'Balance the ion drives.' };
  if (saturated || saturationS<dt) return { error:'Wheel saturation. Balance the ion drives.' };
  return driveWheels(next,report,request,allocation,dt);
}

function sample(f,ship,throttle,dt,ve=0,flow=0) {
  const { massKg } = ship.report;
  const initialSpeed = f.ion?.speed ?? -f.velocity[2];
  const requiredLift = fraction => {
    const speed = initialSpeed-ve*Math.log1p(-fraction);
    return massKg*(1-fraction)*(gravity-speed**2/ION_RADIUS);
  };
  let liftN = requiredLift(0), endLiftN = liftN;
  if (ship.report.contra.liftN+1e-7 < liftN) return { error:liftError };
  if (throttle && dt>STEP) {
    // Integrate the changing field load before assigning heat and power.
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
  const minLiftN = Math.min(requiredLift(0),endLiftN);
  const dropKW = liftN>0 ? contra.outputKW*(1-minLiftN/liftN) : 0;
  if (systems.powerKW > outputKW-dropKW+4*batteryKWh+1e-8) return { error:powerError };
  const forces = resolveForces(ship);
  const wheels = holdIonAttitude(ship,forces,f,next,systems.allocation,dt);
  if (wheels.error) return wheels;
  stress(next,ship,forces,systems,{heatKW:0},dt);
  if (next.heat>=1 || next.thermalReactor?.status==='tripped') return { error:'Overheating. Add cooling.' };
  const readings = {
    ...systems, contra, thermalReactor, thermalBattery, solar, outputKW, recovery:ship.report.recovery,
    ...wheels,
    field:f.field, bypassRecovery:f.bypassRecovery, holdHeat:f.holdHeat, solarMode:f.sun?.mode,
    liftN:contra.liftN, dragN:0, loadRatio:forces.loadRatio, weakId:forces.weakId,
  };
  return { next, readings };
}

/** Full-throttle time, xenon and along-track travel for either sense of the burn. */
export function ionBurnProfile(ship,speed,target=ION_SPEED) {
  let thrust = 0, flow = 0;
  for (const drive of ship.drives) if (!drive.b.rcsN) {
    thrust += drive.rated;
    flow += drive.flow;
  }
  const ve = flow ? thrust/flow * (target===0 ? -1 : 1) : 0;
  const fraction = ve ? Math.max(0,-Math.expm1((speed-target)/ve)) : 0;
  const xenonKg = ship.report.massKg*fraction;
  const burnS = flow ? xenonKg/flow : 0;
  return { ve, flow, xenonKg, burnS, distance:burnS*(speed+meanGain(ve,fraction)) };
}

/** Estimate the remaining full-throttle burn from usable propellant and live mass. */
export function planIonInsertion(f) {
  const ship = vehicle(f.blueprint,f);
  const { xenonKg, burnS, flow, ve } = ionBurnProfile(ship,f.ion.speed);
  const availableKg = ship.usable.xenon ?? 0;
  // Use the same cutoff tolerance for an exactly sized fuel load and the live burn.
  const toleranceKg = ve ? (ship.report.massKg-xenonKg)*speedTolerance/ve : 0;
  const error = f.result || (!ship.control ? 'Command lost.' :
    f.ion.coast ? null :
    !flow ? 'No usable xenon or ion drive.' :
    !(burnS>0) ? 'Outside the insertion speed range.' :
    xenonKg>availableKg+toleranceKg ? 'Need '+xenonKg.toFixed(2)+' kg of xenon. Add a bottle.' : null);
  return { xenonKg, burnS, availableKg, error };
}

/** Preview the power and heat budgets on a disposable flight before taking control. */
export function startIonInsertion(f) {
  const plan = planIonInsertion(f);
  if (plan.error) throw new Error(plan.error);
  const { ion } = f;
  if (ion.auto || ion.verified) return;
  const preview = { ...f, ion:{...ion}, position:[...f.position], velocity:[...f.velocity] };
  // Sample more closely as field generation falls near cutoff. Live integration
  // always keeps its shorter step and checks every resource again.
  let remaining = plan.burnS;
  if (!ion.coast) remaining -= segment(preview,1,MAX_ION_STEP);
  while (!preview.result && !preview.ion.coast) {
    remaining -= segment(preview,1,Math.max(MAX_ION_STEP,remaining/2));
  }
  stepIonFlight(preview,0,ION_PERIOD);
  if (preview.result) throw new Error(preview.result);
  ion.auto = true;
  ion.coastArc = 0;
  ion.coastError = 0;
  if (ion.coast) ion.warp = 1000;
  else if (ion.warp===1) ion.warp = 86400;
}

/** Leave the current speed and propellant intact, returning control at real time. */
export function cancelIonInsertion(f) {
  if (!f.ion.auto) return;
  f.ion.auto = false;
  f.ion.warp = 1;
}

/** Spend the actual inventories and return the integrated arc for the caller's coordinate system. */
export function advanceIonArc(f,throttle,limit,target=ION_SPEED) {
  const speed = f.ion?.speed ?? -f.velocity[2];
  const ship = vehicle(f.blueprint,f);
  const { massKg } = ship.report;
  const { ve, flow, xenonKg } = ionBurnProfile(ship,speed,target);
  if (!ship.control) return { error:'Command lost.' };
  if (throttle && !flow) return { error:'No usable xenon or ion drive.' };
  const cutoff = throttle ? xenonKg/(flow*throttle) : Infinity;
  const empty = throttle ? ship.usable.xenon/(flow*throttle) : Infinity;
  let dt = Math.min(limit,cutoff,empty);
  if (!(dt>0)) return { error:'Unable to advance the ion burn.' };
  let trial = sample(f,ship,throttle,dt,ve,flow);
  // Resolve a power, heat or reserve boundary to within one simulated second.
  while (trial.error && dt>1) {
    dt /= 2;
    trial = sample(f,vehicle(f.blueprint,f),throttle,dt,ve,flow);
  }
  if (trial.error) return trial;
  const { next, readings } = trial;
  const fraction = ve ? readings.thrustN*dt/(Math.abs(ve)*massKg) : 0;
  const distance = dt*(speed+meanGain(ve,fraction));
  const end = speed-ve*Math.log1p(-fraction);
  f.elapsed += dt;
  f.readings = readings;
  f.batteryKWh = next.batteryKWh;
  f.fuelKg = next.fuelKg;
  f.wheelMomentumNms = next.wheelMomentumNms;
  if (f.thermalKWh) f.thermalKWh = next.thermalKWh;
  f.heat = next.heat;
  const reached = target===0 ? end<=0 : end>=target;
  return { dt, distance, speed:end, cutoff:dt===cutoff || (throttle && reached), empty:dt===empty };
}

/** Check idle power and refresh the instruments at cutoff without advancing the clock. */
export function idleIonDrive(f) {
  const idle = sample(f,vehicle(f.blueprint,f),0,STEP);
  if (!idle.error) f.readings = idle.readings;
  return idle.error;
}

function segment(f,throttle,limit) {
  const { ion } = f;
  if (ion.coast) throttle = 0;
  else if (ion.auto) throttle = 1;
  const { error, dt, distance, speed, cutoff, empty } = advanceIonArc(f,throttle,limit);
  if (error) { f.result=error; return 0; }
  ion.arc += distance;
  ion.speed = speed;
  f.position[2] = -ion.arc || 0;
  f.velocity[2] = -ion.speed || 0;
  if (ion.coast && ion.auto) {
    if (f.field!==0 || f.readings.liftN!==0 || f.readings.thrustN!==0 ||
        f.position[1]!==ION_ALTITUDE || ion.speed!==ION_SPEED) {
      f.result = 'Lost the unpowered circular coast.';
      return dt;
    }
    // Carry the rounding error between steps so a split lap completes on time.
    const increment = distance-ion.coastError;
    const arc = ion.coastArc+increment;
    ion.coastError = (arc-ion.coastArc)-increment;
    ion.coastArc = arc;
    if (ion.coastArc>=ION_CIRCUMFERENCE*(1-Number.EPSILON)) {
      ion.coastArc = ION_CIRCUMFERENCE;
      ion.verified = true;
      cancelIonInsertion(f);
    }
  } else if (cutoff || empty) {
    // Rounded velocity can reach the target a fraction of a tick before the
    // calculated cutoff. Do not attempt a zero-duration burn on the next tick.
    if (Math.abs(ion.speed-ION_SPEED)>speedTolerance) {
      f.result = empty ? 'Xenon depleted before circular speed.' : 'Burn fell short of circular speed.';
      return dt;
    }
    ion.cutoff = f.elapsed;
    ion.speed = ION_SPEED;
    f.velocity[2] = -ION_SPEED;
    f.field = 0;
    f.result = idleIonDrive(f) ?? null;
    if (!f.result) {
      ion.coast = true;
      if (ion.auto) ion.warp = 1000;
    }
  }
  return dt;
}

/** Advance simulated seconds, splitting at depletion, cutoff and thermal limits. */
export function stepIonFlight(f,throttle,dt) {
  if (!Number.isFinite(throttle) || throttle<0 || throttle>1 ||
      !Number.isFinite(dt) || dt<0 || dt>365*86400) throw new Error('Invalid ion flight command.');
  while (dt>0 && !f.result) dt -= segment(f,throttle,Math.min(dt,MAX_ION_STEP));
  if (f.result) {
    cancelIonInsertion(f);
    f.ion.verified = false;
  }
  return f;
}
