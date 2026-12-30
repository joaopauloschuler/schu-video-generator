import { Quaternion } from '../../src/vidgen/data/three/three.core.js';
import { starter } from './yard-blueprint.mjs';
import { fieldLift } from './yard-contra.mjs';
import { ATMOSPHERE, EARTH_RADIUS, earthGravity, groundTrack, massCentre } from './yard-earth.mjs';
import { vehicle } from './yard-engineering.mjs';
import { canCoast, STEP, stepFlight } from './yard-flight.mjs';
import { RUNWAY_Z } from './yard-glide.mjs';
import { advanceIonArc, idleIonDrive, ionBurnProfile, ION_ALTITUDE, ION_MU, ION_PERIOD,
  ION_RADIUS, ION_SPEED, MAX_ION_STEP } from './yard-ion.mjs';

const level = [0,0,0,1], retrograde = [0,1,0,0];
const turnS = 20, approachS = 600;
const stationRadius = ION_RADIUS+24, stationSpeed = Math.sqrt(ION_MU/stationRadius);
const stationRate = stationSpeed/stationRadius;
const fullLift = ({contra,massKg}) => fieldLift(contra.intakeKW,massKg,1).relief;
const hardware = part => [part.type,part.at,part.rotation,part.scale].join();
const swan = new Set(starter('ionSwan').parts.map(hardware));

export function isRoundTripDesign({parts}) {
  return parts.length===swan.size && parts.every(p=>swan.has(hardware(p)));
}

function checkSystems(f) {
  if (f.eva || f.chute || f.gravity!==undefined) return 'Use Earth gravity with the pilot aboard and chute stowed.';
  if (f.sun?.mode!=='tracking' || f.sun.eclipse || f.sun.distanceAU!==1) return 'Use tracking panels in sunlight at 1 AU.';
  if (f.thermalReactor?.status!=='running' || f.thermalReactor.level!==1) return 'Run the thermal reactor at full output.';
  if (f.bypassRecovery) return 'Enable heat recovery for reentry.';
  if (Object.values(f.health).some(h=>h!==1)) return 'Repair damaged hardware first.';
}

/** Guide an existing parked Ion Swan. Keep all navigation state outside the manual flight. */
export function startRoundTrip(f) {
  if (f.site!=='runway' || !f.grounded || f.result || f.position[0] || f.position[2]!==RUNWAY_Z ||
      f.velocity.some(Boolean) || f.omega.some(Boolean) || f.quaternion[3]!==1) {
    throw new Error('Start at rest on Runway 36.');
  }
  if (!isRoundTripDesign(f.blueprint) || f.loads.length) {
    throw new Error('Load the Ion Swan starter with its original hardware and no payload.');
  }
  const error = checkSystems(f);
  if (error) throw new Error(error);
  const ship = vehicle(f.blueprint,f);
  const { ve } = ionBurnProfile(ship,0);
  const needed = ve ? -ship.report.massKg*Math.expm1(-2*ION_SPEED/ve) : Infinity;
  if (!(ship.usable.xenon>=needed)) throw new Error('Refill xenon for both ion burns.');
  return {
    active:true, phase:'climb', warp:6, throttle:0, pendingS:0, error:null,
    groundM:f.position[1], relief:fullLift(ship.report), coastS:0, orbitComplete:false,
    arcM:0, station:null, rendezvous:false, recoveredKJ:0,
  };
}

function release(trip,phase,error=null) {
  Object.assign(trip,{ active:false, phase, error, warp:1, throttle:0, pendingS:0 });
}

/** Release guidance at real time with the current field, pose and inventories intact. */
export function cancelRoundTrip(f,trip) {
  if (trip.active) release(trip,'cancelled');
}

function centreOf(f) {
  return massCentre(f,vehicle(f.blueprint,f).com);
}

// Set Meridian's orbit once, from the planned insertion arc. Its higher track
// gives clearance on earlier passes and a slow drift during the encounter.
export function stationFix(f,trip) {
  const centre = centreOf(f);
  const angle = trip.stationPhase+stationRate*(f.elapsed-trip.insertionTime)+centre.z/EARTH_RADIUS;
  const sin = Math.sin(angle), cos = Math.cos(angle);
  const y = stationRadius*cos-EARTH_RADIUS-centre.y, z = -stationRadius*sin;
  return {
    offset:[-f.position[0],y+centre.y-f.position[1],z+centre.z-f.position[2]],
    rangeM:Math.hypot(y,z),
    speedMS:Math.hypot(stationSpeed*sin+f.velocity[1],stationSpeed*cos+f.velocity[2]),
  };
}

function startInsertion(f,trip) {
  const plan = ionBurnProfile(vehicle(f.blueprint,f),0);
  trip.insertionTime = f.elapsed+plan.burnS;
  trip.stationPhase = -centreOf(f).z/EARTH_RADIUS+plan.distance/ION_RADIUS+50/stationRadius;
  trip.remainingS = plan.burnS;
  trip.phase = 'insertion';
  trip.throttle = 1;
  f.field = 'hover';
}

function vertical(f,trip,dt) {
  const up = trip.phase==='climb', y = f.position[1], v = f.velocity[1];
  const height = y-trip.groundM, distance = ION_ALTITUDE-y;
  // Braking curves for 5 m/s² upbound and 2 m/s² downbound. Taper the
  // approach to zero at insertion and to 0.5 m/s over the wheels.
  const target = up ? Math.min(Math.sqrt(10*Math.max(0,distance)),.4*distance) :
    -Math.min(850,Math.sqrt(4*height+1),.5+.25*height);
  const acceleration = .8*(target-v) - (!up && height<60 ? .25*v : 0);
  const demand = (1+acceleration/earthGravity(EARTH_RADIUS+y))/trip.relief;
  const field = Math.min(1,Math.max(!up && height>500 ? .1 : 0,demand));
  stepFlight(f,dt===STEP ? { field,align:level } : { field },dt);
  if (up) {
    if (Math.abs(f.position[1]-ION_ALTITUDE)<1e-8 && Math.abs(f.velocity[1])<1e-11) startInsertion(f,trip);
  } else {
    trip.recoveredKJ += f.readings.recovery.reentryRecoveredKW*dt;
    if (f.environment==='air') trip.phase = height<500 ? 'landing' : 'reentry';
    if (f.result==='Landed' && Math.hypot(f.position[0],f.position[2]-RUNWAY_Z)<2) release(trip,'landed');
  }
}

function planReturn(f,trip) {
  const ship = vehicle(f.blueprint,f);
  const brake = ionBurnProfile(ship,ION_SPEED,0);
  const { [ship.tanks.xenon[0]]:fuel } = f.fuelKg;
  if (fuel<brake.xenonKg) return 'Insufficient xenon to brake.';
  // Account for the shift of the mass centre as the single bottle empties.
  const fuelKg = { [ship.tanks.xenon[0]]:fuel-brake.xenonKg };
  const homeZ = RUNWAY_Z+vehicle(f.blueprint,{...f,fuelKg}).com.z;
  const distance = (centreOf(f).z-homeZ)*ION_RADIUS/EARTH_RADIUS;
  const turns = (distance-brake.distance-turnS*ION_SPEED)/(ION_PERIOD*ION_SPEED);
  trip.turnAtS = (1+turns-Math.floor(turns))*ION_PERIOD;
  trip.remainingS = brake.burnS;
  trip.rendezvous = true;
  trip.phase = 'rendezvous';
}

function burn(f,trip,dt) {
  const target = trip.phase==='insertion' ? ION_SPEED : 0;
  const centre = centreOf(f);
  const arc = advanceIonArc(f,1,dt,target);
  if (arc.error) return arc;
  groundTrack(centre,0,-1,arc.distance/ION_RADIUS);
  const ship = vehicle(f.blueprint,f);
  f.position = centre.sub(ship.com.applyQuaternion(new Quaternion(...f.quaternion))).toArray();
  f.velocity[2] = -arc.speed;
  trip.arcM += arc.distance;
  trip.remainingS -= arc.dt;
  if (!arc.cutoff && !arc.empty) return arc;
  if (Math.abs(arc.speed-target)>1e-8) return { error:'Xenon depleted before cutoff.' };
  f.velocity[2] = -target || 0;
  f.field = target ? 0 : 'hover';
  trip.throttle = 0;
  const error = idleIonDrive(f);
  if (error) return { error };
  if (target) {
    const fix = stationFix(f,trip);
    if (fix.rangeM>60 || fix.speedMS>.1) return { error:'Missed Meridian.' };
    arc.error = planReturn(f,trip);
  } else {
    trip.relief = fullLift(ship.report);
    trip.phase = 'descent';
  }
  return arc;
}

function coast(f,trip,dt) {
  const turning = trip.phase==='turn';
  stepFlight(f,turning ? {align:retrograde} : {},dt);
  if (f.readings.liftN || f.readings.thrustN || Math.abs(f.position[1]-ION_ALTITUDE)>.01 ||
      Math.abs(-f.velocity[2]-ION_SPEED)>.001) return 'Lost the unpowered circular orbit.';
  trip.arcM += -f.velocity[2]*dt;
  trip.coastS += dt;
  trip.orbitComplete = trip.coastS>=ION_PERIOD;
  if (turning) {
    if (--trip.turnTicks>0) return;
    if (Math.abs(f.quaternion[1])<1-1e-10 || Math.hypot(...f.omega)>1e-8) return 'Unable to align retrograde.';
    trip.phase = 'braking';
    trip.throttle = 1;
    f.field = 'hover';
  } else if (trip.coastS>=trip.turnAtS) {
    trip.phase = 'turn';
    trip.turnTicks = Math.round(turnS/STEP);
  } else if (trip.coastS>=300) trip.phase = 'orbit';
}

function cadence(f,trip) {
  switch (trip.phase) {
    case 'turn': return [4,STEP];
    case 'rendezvous': return [20,1];
    case 'orbit': return [360,Math.min(1,trip.turnAtS-trip.coastS)];
    case 'insertion':
      if (trip.remainingS<=approachS) return [60,1];
      return [172800,Math.min(MAX_ION_STEP,trip.remainingS-approachS)];
    case 'braking': return [172800,MAX_ION_STEP];
    case 'landing': return [2,STEP];
    default: {
      const y = f.position[1];
      const settled = Math.abs(f.quaternion[3])>1-1e-12 && canCoast(f);
      return [y<300 ? 6 : 30, y>ATMOSPHERE+1000 && settled ? 1 : STEP];
    }
  }
}

/** Advance by real seconds. Split at phase boundaries, keeping fractional ticks across frames. */
export function advanceRoundTrip(f,trip,realSeconds) {
  if (!Number.isFinite(realSeconds) || realSeconds<0 || realSeconds>600) throw new Error('Invalid round-trip duration.');
  if (!trip.active || !realSeconds) return trip;
  const fault = checkSystems(f);
  if (fault) {
    release(trip,'cancelled',fault);
    return trip;
  }
  trip.pendingS += realSeconds;
  while (trip.active) {
    const [warp,dt] = cadence(f,trip);
    trip.warp = warp;
    if (trip.pendingS<dt/warp) break;
    let error, used = dt;
    if (trip.throttle) {
      const arc = burn(f,trip,dt);
      error = arc.error;
      used = arc.dt;
    } else if (trip.phase==='climb' || trip.phase==='descent' || trip.phase==='reentry' || trip.phase==='landing') {
      vertical(f,trip,dt);
    } else error = coast(f,trip,dt);
    if (!trip.active) break;
    if (error || f.result) release(trip,'cancelled',error ?? f.result);
    else trip.pendingS -= used/warp;
  }
  if (trip.insertionTime) trip.station = stationFix(f,trip);
  return trip;
}
