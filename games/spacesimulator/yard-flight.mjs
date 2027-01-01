import { Euler, Vector3, Quaternion } from '../../src/vidgen/data/three/three.core.js';
import { bodyThrust, demandRate } from './pilot-motion.mjs';
import { STEP } from './flight.mjs';
import { EARTH_RADIUS, ION_ALTITUDE, ION_SPEED, earthEnvironment, stepEarth } from './yard-earth.mjs';
import { groundContact, placeOnGround, siteEnvironment, supportLaunch } from './yard-launch.mjs';
import {
  RELEASE_SECONDS, RUNWAY_Z, flowAngles, glideAttitude, glideForces, glideWheelDemand, verticalLaunch,
} from './yard-glide.mjs';
import { canHoldVelocity, velocityAim } from './yard-velocity.mjs';
import { isSailplane, stats, validateBlueprint } from './yard-blueprint.mjs';
import { analyze, checkLoads, driveWheels, resolveForces, vehicle, wheelTorque } from './yard-engineering.mjs';
import { atmosphere, PRIORITIES, runSystems, stress } from './yard-systems.mjs';
import { impact, moveSuit, resumeEVA } from './yard-service.mjs';
import { EARTH_DIRECTION, sunlight } from './yard-solar.mjs';
import { controlReactor, reactorSettings, tripReactor } from './yard-thermal.mjs';

export { STEP, analyze, PRIORITIES };
export { BUDGET } from './yard-engineering.mjs';
export { resolveHatch } from './yard-hatches.mjs';
export { REACH, startEVA, evaDistance, board, repair, stage, impact } from './yard-service.mjs';

function number(value, low, high) {
  if (!Number.isFinite(value) || value < low || value > high) throw new Error('Invalid flight data.');
  return value;
}

function vector(value, length = 3) {
  if (!Array.isArray(value) || value.length !== length) throw new Error('Invalid flight vector.');
  return Array.from(value, n => number(n, -1e15, 1e15));
}

function attitude(q) {
  const copy = vector(q, 4);
  number(Math.hypot(...copy), 0.999999, 1.000001);
  return copy;
}

function thermalSwitch(value) {
  if (typeof value !== 'boolean') throw new Error('Invalid thermal setting.');
  return value;
}

function initialFlight(bp, options) {
  const { mode = 'creative', environment = isSailplane(bp) ? 'air' : 'orbit', priority = 'balanced',
    bypassRecovery = false } = options;
  if (!['creative','engineering'].includes(mode) || !['orbit','air'].includes(environment) ||
      !PRIORITIES.includes(priority)) throw new Error('Unknown flight settings.');
  const air = environment === 'air';
  const health = {}, fuelKg = {};
  let solar = false, thermal = false, thermalKWh;
  for (const part of bp.parts) {
    const spec = stats(part);
    health[part.id] = 1;
    if (spec.solarM2 || spec.solarSkinM2) solar = true;
    if (spec.thermalKW) thermal = true;
    if (spec.thermalKWh) (thermalKWh ??= {})[part.id] = 0;
    if (spec.fuelKg) fuelKg[part.id] = spec.fuelKg;
  }
  const device = bp.parts.some(part => stats(part).intakeKW);
  const sailplane = air && isSailplane(bp);
  const stationary = sailplane || (device && !bp.parts.some(part => part.type === 'wing' || part.side));
  const swing = bp.parts.some(part => part.type==='swingWing');
  const field = options.field === 'hover' ? 'hover' : number(options.field ?? (sailplane ? 0 : 1), 0, 1);
  const f = {
    blueprint: bp, mode, environment, priority, health, fuelKg,
    ...(device && { field, bypassRecovery:thermalSwitch(bypassRecovery) }),
    ...(swing && { sweep:number(options.sweep ?? 0,0,1), sweepTarget:number(options.sweepTarget ?? options.sweep ?? 0,0,1) }),
    ...(solar && { sun:sunlight(options.sun) }),
    ...(thermal && { thermalReactor:reactorSettings(options.thermalReactor) }),
    ...(thermalKWh && { thermalKWh, holdHeat:thermalSwitch(options.holdHeat ?? false) }),
    ...(air && (solar || thermal || thermalKWh || options.altitudeGravity===true) && { altitudeGravity:true }),
    ...(options.gravity !== undefined && { gravity:number(options.gravity,0,1e3) }),
    loads: checkLoads(bp, options.loads ?? []),
    position: vector(options.position ?? [0, air ? 1200 : 0, 0]),
    velocity: vector(options.velocity ?? [0, 0, air && !stationary ? -96 : 0]),
    quaternion: attitude(options.quaternion ?? [0,0,0,1]),
    omega: vector(options.omega ?? [0,0,0]), wheelMomentumNms:[0,0,0], heat: 0, elapsed: 0, chute: false,
    eva: null, result: null, readings: null,
  };
  if (options.site !== undefined) {
    siteEnvironment(options.site);
    // The launch site stays 'orbit' after reentry, including a sailplane's landing roll.
    const returning = sailplane && (options.rolling || options.result);
    if (typeof options.grounded!=='boolean' || (options.grounded && (!air || (options.site==='orbit' && !returning)))) {
      throw new Error('Invalid ground state.');
    }
    f.site = options.site;
    f.grounded = options.grounded;
    f.altitudeGravity = true;
  } else if (sailplane && !options.position) {
    const contact = groundContact(vehicle(bp,f), new Quaternion(...f.quaternion),f);
    f.position = [0, contact.height, RUNWAY_Z];
  }
  return f;
}

/** Put an existing vehicle in a 200 km Earth orbit without replacing its stores. */
export function placeInOrbit(f, velocity = [0,0,-ION_SPEED]) {
  delete f.rolling;
  Object.assign(f,{ site:'orbit',environment:'orbit',grounded:false,altitudeGravity:true,
    position:[0,ION_ALTITUDE,0],velocity,readings:null });
  f.position[1] += ION_ALTITUDE-vehicle(f.blueprint,f).report.altitude;
}

/** Position is the grid origin in metres. Velocity is world COM m/s. Omega is body rad/s. */
export function createFlight(blueprint, options = {}) {
  const bp = validateBlueprint(blueprint);
  const defaultOrbit = options.site==='orbit' && !options.position;
  if (options.site !== undefined) {
    const environment = siteEnvironment(options.site);
    const grounded = environment==='air';
    const fraction = number(options.orbitSpeed ?? 100,0,200)/100;
    options = { ...options, environment, grounded, field:0,
      ...(!grounded && { velocity:options.velocity ?? [0,0,-ION_SPEED*fraction || 0] }),
    };
  }
  const f = initialFlight(bp, options);
  if (f.grounded) placeOnGround(f,vehicle(bp,f));
  else if (defaultOrbit) placeInOrbit(f,f.velocity);
  else if (f.site) f.environment = earthEnvironment(vehicle(bp,f).report.altitude);
  const report = analyze(bp, { ...f, budget: options.budget });
  if (!report.canLaunch) throw new Error(report.errors.join(' '));
  f.batteryKWh = report.batteryKWh;
  f.budget = report.budget;
  return f;
}

/** Fit the actual ship to a specialist launch pose without commissioning a fresh hull. */
export function trialFlight(bp,{source,...options}) {
  if (!source) return createFlight(bp,options);
  if (source.blueprint!==bp || source.eva || source.loads.length || source.site || source.environment!=='orbit') {
    throw new Error('Return to an undocked ship in orbit first.');
  }
  const {environment,loads,position,velocity,quaternion,omega,field}=initialFlight(bp,options);
  const flight=restoreFlight({...source,environment,loads,position,velocity,quaternion,omega,field,elapsed:0});
  const report=inspectFlight(flight);
  if (!report.canLaunch) throw new Error(report.errors.join(' '));
  if (!report.commandNm) throw new Error('Repair a command block.');
  return flight;
}

/** Keep the orbital pose. Temporary equipment and the local result belong to the sortie. */
export function afterTrial(source,flight) {
  if (flight.blueprint!==source.blueprint || flight.eva) throw new Error('Keep the ship and crew together during the mission.');
  const {position,velocity,quaternion,omega,environment,loads}=source;
  return restoreFlight({...flight,position,velocity,quaternion,omega,environment,loads,
    elapsed:source.elapsed+flight.elapsed,result:null});
}

export const inspectFlight = f => analyze(f.blueprint, f);

/** Check a JSON snapshot without reapplying launch checks to a damaged vehicle. */
export function restoreFlight(raw) {
  if (!raw || typeof raw.chute !== 'boolean' ||
      ['mode','environment','priority','loads','position','velocity','quaternion','omega'].some(key => raw[key] == null)) {
    throw new Error('Incomplete flight data.');
  }
  const bp = validateBlueprint(raw.blueprint);
  const f = initialFlight(bp, raw);
  f.budget = number(raw.budget, 0, Number.MAX_VALUE);
  f.elapsed = number(raw.elapsed, 0, 1e12);
  if (raw.glideReleaseS!==undefined) f.glideReleaseS = number(raw.glideReleaseS,0,RELEASE_SECONDS);
  f.heat = number(raw.heat, 0, 2);
  if (f.thermalReactor && !raw.thermalReactor) throw new Error('Missing thermal reactor settings.');
  tripReactor(f);
  f.chute = raw.chute;
  if (raw.result !== null && (f.environment !== 'air' || !['Landed', 'Crashed'].includes(raw.result))) {
    throw new Error('Invalid flight result.');
  }
  f.result = raw.result;
  if (raw.rolling!==undefined) {
    if (raw.rolling!==true || raw.grounded!==true || f.result || f.site==='pad' ||
        f.environment!=='air' || !isSailplane(bp) || f.velocity[1] || !Math.hypot(...f.velocity)) {
      throw new Error('Invalid sailplane rollout.');
    }
    f.rolling = f.grounded = true;
  }
  for (const id of Object.keys(f.health)) f.health[id] = number(raw.health?.[id], 0, 1);
  if (f.thermalKWh) {
    const saved = raw.thermalKWh;
    if (!saved || typeof saved!=='object' || Array.isArray(saved) ||
        Object.keys(saved).length!==Object.keys(f.thermalKWh).length) {
      throw new Error('Invalid thermal battery inventory.');
    }
    f.holdHeat = thermalSwitch(raw.holdHeat);
    for (const part of bp.parts) {
      if (!Object.hasOwn(f.thermalKWh,part.id)) continue;
      f.thermalKWh[part.id] = number(saved[part.id],0,stats(part).thermalKWh*f.health[part.id]);
    }
  } else if (raw.thermalKWh!==undefined || raw.holdHeat!==undefined) {
    throw new Error('No thermal battery installed.');
  }
  for (const id of Object.keys(f.fuelKg)) {
    f.fuelKg[id] = number(raw.fuelKg?.[id], 0, f.health[id] ? f.fuelKg[id] : 0);
  }
  const { batteryKWh:cap, altitude, wheelCapacityNms } = vehicle(bp, f).report;
  if (raw.wheelMomentumNms!==undefined) {
    f.wheelMomentumNms = vector(raw.wheelMomentumNms).map(n => number(n,-wheelCapacityNms,wheelCapacityNms));
  }
  if (f.site && f.environment!==earthEnvironment(altitude)) throw new Error('Invalid launch environment.');
  f.batteryKWh = Math.min(cap, number(raw.batteryKWh, 0, cap + 1e-8));
  if (raw.eva !== null) {
    resumeEVA(f,{
      hatchId:raw.eva?.hatchId, hatch:vector(raw.eva?.hatch), position:vector(raw.eva?.position),
      hatchFace:raw.eva?.hatchFace === undefined ? undefined : vector(raw.eva.hatchFace),
    });
  }
  return f;
}

/** Replace the attached point masses. Each load has a mount id and a local centre in metres. */
export function setLoads(f, loads) {
  f.loads = checkLoads(f.blueprint, loads);
}

export function worldDirection(f, local) {
  return new Vector3(...local).applyQuaternion(new Quaternion(...f.quaternion)).toArray();
}

export function worldPoint(f, local) {
  return worldDirection(f, local).map((n,i) => n + f.position[i]);
}

export function pointVelocity(f, local, com = vehicle(f.blueprint, f).com.toArray()) {
  const offset = new Vector3(...local).sub(new Vector3(...com));
  const spin = new Vector3(...f.omega).cross(offset);
  return worldDirection(f, spin.toArray()).map((n,i) => n + f.velocity[i]);
}

const restRateSq = 1e-20;

// In a turning hull the bearings also transmit a gyroscopic couple.
// Predict the midpoint rate implicitly so a fast rotor cannot amplify precession.
function rotate(q, omega, inertia, momentum, gyro, torque, dt) {
  if (!omega.lengthSq() && !torque.lengthSq()) return;
  const half = dt/2, { x,y,z } = momentum;
  const mid = inertia.clone(), m = mid.elements;
  m[1] -= half*z; m[3] += half*z;
  m[2] += half*y; m[6] -= half*y;
  m[5] -= half*x; m[7] += half*x;
  const rate = torque.clone().sub(gyro).applyMatrix3(mid.invert()).multiplyScalar(half).add(omega);
  // Apply the rest threshold to attitude as well as rate. A residual tilt
  // can grow into a sideways glide during a long vertical descent.
  if (!omega.lengthSq() && rate.lengthSq()<restRateSq/4) return;
  rate.clampLength(0,3).multiplyScalar(half);
  const delta = new Quaternion(rate.x,rate.y,rate.z,1).normalize();
  q.multiply(delta).normalize();
  // Express the old total angular momentum in the new body axes before
  // adding the torque impulse. Internal torque cancels the change in rotor spin.
  const change = momentum.clone().applyQuaternion(delta.conjugate()).sub(momentum).addScaledVector(torque,dt);
  omega.add(change.applyMatrix3(inertia.clone().invert())).clampLength(0,3);
  if (omega.lengthSq()<restRateSq) omega.set(0,0,0);
}

function turn(f, q, omega, controls, ship, torque, systems, air, glider, dt) {
  // Pressure-limited stabilisation also carries the sustained drag moment in a vertical climb.
  const surfaces = ship.control && (!air.glider || air.glider.vertical) ?
    systems.allocation.control * air.q * ship.report.liftM2 * 2 : 0;
  const momentum = omega.clone().applyMatrix3(ship.inertia).add(new Vector3(...f.wheelMomentumNms));
  const gyro = omega.clone().cross(momentum);
  const desired = air.glider ? glideWheelDemand(f,ship,air,omega,torque) : demandRate(controls, q);
  if (controls.assist !== false) {
    if (glider && !controls.align) {
      // Fade glide trim in thin air. In space the powered wheels track body rates.
      const align = glideAttitude(glider,ship,q,controls);
      desired.lerp(demandRate({align},q),Math.min(1,ship.density/.05));
    }
    desired.sub(omega).multiplyScalar(8).applyMatrix3(ship.inertia).add(gyro).sub(torque);
  } else if (!air.glider) {
    desired.multiplyScalar(wheelTorque(ship.report,systems.allocation) + surfaces);
    // Stop driving the rotors once manual steering reaches the rate limiter.
    const next = desired.clone().applyMatrix3(ship.inertia.clone().invert()).multiplyScalar(dt).add(omega);
    if (desired.lengthSq() && next.lengthSq()>9) {
      desired.copy(next.clampLength(0,3).sub(omega)).applyMatrix3(ship.inertia).divideScalar(dt);
    }
  }
  if (surfaces) {
    const aero = desired.clone();
    if (aero.length()>surfaces) aero.setLength(surfaces);
    torque.add(aero);
    desired.sub(aero);
  }
  const wheels = driveWheels(f,ship.report,desired.toArray(),systems.allocation,dt);
  torque.add(new Vector3(...wheels.wheelDeliveredNm));
  rotate(q,omega,ship.inertia,momentum,gyro,torque,dt);
  return wheels;
}

function touchdown(f, ship, q, parked, glider, stopOnContact) {
  const contact = groundContact(ship,q,f,glider);
  if (!f.rolling && f.position[1] > contact.height) return;
  f.position[1] = contact.height;
  if (f.rolling) {
    if (contact.wheel && (f.velocity[0] || f.velocity[2])) return;
    delete f.rolling;
    if (!f.site) delete f.grounded;
  }
  // During rotation the aft wheels can still touch while the centre of mass climbs.
  if (!glider && f.site && f.velocity[1]>0) return;
  if (parked) {
    f.velocity = [0,0,0];
    return;
  }
  const [vx,vy,vz] = pointVelocity(f, (contact.point ?? contact.b.at).toArray(), ship.com.toArray());
  if (glider && vy>0) return;
  const speed = Math.hypot(vx,vz);
  let excess = Math.hypot(Math.max(0, speed - (contact.wheel ? 115 : 2)),
    Math.max(0, -vy - (contact.wheel ? 4 : 1.5)));
  if (glider && contact.wheel) {
    const {x:pitch,y:heading,z:bank} = new Euler().setFromQuaternion(q,'YXZ');
    const sin = Math.sin(heading), cos = Math.cos(heading);
    const along = -vx*sin-vz*cos, across = vx*cos-vz*sin;
    // Gear limits in m/s. Convert angular excess at a 10 m span to impact speed.
    excess = Math.hypot(Math.max(0,-vy-3),Math.max(0,along-45,-along-1),
      Math.max(0,Math.abs(across)-2.5),10*Math.max(0,-.07-pitch,pitch-.175,Math.abs(bank)-.096));
    // Settle onto both wheels, dissipating sink and sideways slip. Use COM speed
    // for the roll so pitching down cannot add the wheel's tangential speed.
    const forward = -f.velocity[0]*sin-f.velocity[2]*cos;
    if (!excess && !stopOnContact && forward>.1) {
      q.setFromAxisAngle(new Vector3(0,1,0),heading);
      f.quaternion = q.toArray();
      f.position[1] = groundContact(ship,q,f,true).height;
      f.velocity = [-sin*forward,0,-cos*forward];
      f.omega = [0,0,0];
      f.rolling = f.grounded = true;
      return;
    }
  }
  f.result = excess > 0 ? 'Crashed' : 'Landed';
  if (excess) impact(f, contact.b.id, excess + 1);
  f.velocity = [0,0,0];
  f.omega = [0,0,0];
}

export function canCoast(f,controls={}) {
  return !!f.site && !f.eva && !f.result && !f.grounded && f.environment==='orbit' &&
    f.sweep===(controls.sweep ?? f.sweepTarget) &&
    !['align','pitch','roll','yaw','up','right','forward','throttle','brake','torqueNm','acceleration']
      .some(key => controls[key]) &&
    (controls.velocityHold ? controls.assist!==false && canHoldVelocity(f) && velocityAim(f,controls.velocityHold).aligned :
      !f.omega.some(Boolean));
}

/** Advance one fixed STEP or up to one second of unpowered coast.
 * Optional external acceleration is local m/s² and torque is body N m. */
export function stepFlight(f, controls = {}, dt = STEP) {
  if (f.result) return f;
  if (dt!==STEP && (!Number.isFinite(dt) || dt<=0 || dt>1 || !canCoast(f,controls))) throw new Error('Invalid coast step.');
  const previousField = f.readings?.field ?? f.field;
  if (f.field !== undefined && !f.eva && controls.field !== undefined) {
    f.field = controls.field === 'hover' ? 'hover' : number(controls.field, 0, 1);
  }
  if (f.sun && !f.eva && controls.sun) f.sun = sunlight({ ...f.sun, ...controls.sun });
  if (f.field!==undefined && !f.eva && controls.bypassRecovery!==undefined) {
    f.bypassRecovery = thermalSwitch(controls.bypassRecovery);
  }
  if (f.thermalKWh && !f.eva && controls.holdHeat!==undefined) f.holdHeat = thermalSwitch(controls.holdHeat);
  if (f.thermalReactor) {
    tripReactor(f);
    if (controls.thermalReactor!==undefined) controlReactor(f,controls.thermalReactor);
  }
  let ship = vehicle(f.blueprint, f);
  const q = new Quaternion(...f.quaternion), omega = new Vector3(...f.omega);
  if (f.sweep!==undefined) {
    if (!f.eva && controls.sweep!==undefined) f.sweepTarget = number(controls.sweep,0,1);
    if (f.sweep!==f.sweepTarget && !(ship.control && ship.bodies.some(({b,h}) => b.part.type==='swingWing' && h))) {
      f.sweepTarget = f.sweep;
    }
    if (f.sweep!==f.sweepTarget) {
      const { com:oldCentre, inertia:oldInertia } = ship;
      const travel = dt/2, delta = f.sweepTarget-f.sweep;
      f.sweep = Math.abs(delta)<=travel+1e-12 ? f.sweepTarget : f.sweep+Math.sign(delta)*travel;
      ship = vehicle(f.blueprint,f);
      // Internal movement preserves both the world COM and angular momentum.
      if (!f.grounded) {
        f.position = oldCentre.sub(ship.com).applyQuaternion(q).add(new Vector3(...f.position)).toArray();
        omega.applyMatrix3(oldInertia).applyMatrix3(ship.inertia.clone().invert());
      }
    }
  }
  const velocity = new Vector3(...f.velocity);
  const sailplane = f.environment === 'air' && isSailplane(f.blueprint);
  const parked = !f.site && sailplane && !velocity.lengthSq() && !omega.lengthSq() &&
    f.position[1] <= groundContact(ship,q,f).height;
  const bodyVelocity = velocity.clone().applyQuaternion(q.clone().conjugate());
  const input = bodyThrust(controls);
  if (f.eva) {
    moveSuit(f, input, controls.reel, STEP);
    input.set(0,0,0);
    controls = { acceleration: controls.acceleration, torqueNm: controls.torqueNm };
  }
  const manualGlider = sailplane && controls.assist===false;
  const freeGlide = manualGlider && ship.density>=.05;
  if (!freeGlide && f.glideReleaseS) delete f.glideReleaseS;
  const vertical = manualGlider && verticalLaunch(f,freeGlide && previousField,controls,dt);
  const airbrake = sailplane && !!controls.brake;
  const air = atmosphere(f,ship,bodyVelocity,dt,freeGlide && !vertical,airbrake);
  const systems = runSystems(f, ship, controls, input, bodyVelocity, dt, air);
  if (freeGlide || (vertical && !controls.pitch && !controls.roll && !controls.yaw)) {
    glideForces(f,ship,air,bodyVelocity,omega,controls,systems.allocation.control,vertical);
  }
  const { contra, massKg, gravity, solar, thermalReactor, thermalBattery, recovery, outputKW } = ship.report;
  const forces = resolveForces(ship, omega, new Vector3(...(controls.torqueNm ?? [0,0,0])));
  const accel = forces.force.divideScalar(ship.report.massKg).applyQuaternion(q);
  if (controls.acceleration) accel.add(new Vector3(...controls.acceleration));
  const supported = f.grounded;
  let wheels = { wheelDuty:0, wheelDemandNm:[0,0,0], wheelDeliveredNm:[0,0,0] };
  if (supported) {
    const radius = f.site ? EARTH_RADIUS+ship.report.altitude : Infinity;
    const net = accel.clone();
    net.y += (velocity.x**2+velocity.z**2)/radius + (contra?.liftN ?? 0)/massKg - gravity;
    supportLaunch(f,ship,q,net,controls);
  }
  if (!f.grounded) {
    const centre = new Vector3(...f.position).add(ship.com.clone().applyQuaternion(q));
    if (f.site) {
      stepEarth(centre,velocity,accel,dt,contra?.relief,f.gravity);
      f.environment = earthEnvironment(centre.y);
      if (f.eva && f.environment==='air') f.eva = null;
    } else {
      // Docking and fleet missions use the freely falling yard's reference frame.
      if (f.environment === 'air') accel.y += (contra?.liftN ?? 0) / massKg - gravity;
      else if (contra?.liftN) accel.addScaledVector(EARTH_DIRECTION,-contra.liftN / massKg);
      centre.addScaledVector(velocity, STEP).addScaledVector(accel, STEP * STEP / 2);
      velocity.addScaledVector(accel, STEP);
    }
    if (controls.brake && velocity.lengthSq() < 1e-20) velocity.set(0,0,0);
    if (!parked && !supported) {
      const hold = controls.velocityHold && controls.assist!==false && canHoldVelocity(f);
      if (hold) controls = {...controls,align:velocityAim(f,controls.velocityHold).align};
      // Keep the wheel controller stable while tracking a slowly changing coast direction.
      const count = hold ? Math.ceil(dt/.05) : 1;
      for (let i=0;i<count;i++) {
        const torque = count===1 ? forces.torque : forces.torque.clone();
        wheels = turn(f,q,omega,controls,ship,torque,systems,air,sailplane && f,dt/count);
      }
    }
    f.position = centre.sub(ship.com.clone().applyQuaternion(q)).toArray();
    f.quaternion = q.toArray();
    f.velocity = velocity.toArray();
    f.omega = omega.toArray();
  }
  f.elapsed += dt;
  const heatKW = stress(f, ship, forces, systems, air, dt);
  // Assisted trim uses the generic wing model. Publish its angles after steering.
  if (sailplane && !manualGlider && ship.density>=.05) {
    const {pitch,roll,yaw} = controls;
    air.glider = {...flowAngles(bodyVelocity),pitch,roll,yaw,vertical:Math.hypot(velocity.x,velocity.z)<1};
  }
  f.readings = {
    thrustN: systems.thrustN, rcsN: systems.rcsN, powerKW: systems.powerKW,
    allocation: systems.allocation, heatKW, coolingKW: systems.coolingKW,
    ...wheels,
    ...(contra && { contra, recovery, outputKW, field:f.field, bypassRecovery:f.bypassRecovery,
      holdHeat:f.holdHeat, solarMode:f.sun?.mode }),
    ...(solar && { solar }),
    ...(thermalReactor && { thermalReactor }),
    ...(thermalBattery && { thermalBattery }),
    ...(air.glider && {glider:air.glider}),
    liftN: air.liftN + (contra?.liftN ?? 0), dragN: air.dragN, loadRatio: forces.loadRatio, weakId: forces.weakId,
  };
  if (f.environment==='air' && (!f.grounded || f.rolling)) {
    touchdown(f,ship,q,parked,sailplane && f.site!=='pad',controls.stopOnContact);
  }
  return f;
}
