import {clamp} from 'vidgen/music-time';
import {advance} from 'vidgen/planet-surface';
import {navigation, turn, unobstructed} from './mars-explorer-rover.mjs';

const CLEARANCE = 1.5;
export const MIN_WATER = 2*CLEARANCE;

/** The parked rover marks the entrance through the shell. Open water needs no drilling. */
export function startDive(rover) {
  const {world, up, forward} = rover;
  const ice = world.oceanDepth ? world.iceThickness + world.height(up) : 0;
  if (rover.airtime || rover.returning || rover.rate !== 1 || !ice && world.depth(up) < MIN_WATER) return null;
  return {world, up, forward, ice, drilled: 0, depth: CLEARANCE, speed: 0, steer: 0, assist: null};
}

export function waterColumn({world, up}) {
  return world.oceanDepth ? world.oceanDepth(up) : world.depth(up);
}

/** Restore a stopped submersible. Invalid dives leave the rover at the launch point. */
export function restoreDive(rover, saved, pose) {
  const dive = startDive(rover);
  if (!dive || !pose || !Number.isFinite(saved.drilled) || saved.drilled < 0 || saved.drilled > dive.ice+.001
    || !Number.isFinite(saved.depth) || saved.depth < CLEARANCE) return null;
  const drilled = saved.drilled >= dive.ice-.001 ? dive.ice : saved.drilled;
  if (drilled < dive.ice) return {...dive, drilled};
  Object.assign(dive,pose,{drilled, depth:saved.depth});
  const limit = waterColumn(dive)-CLEARANCE;
  if (limit < CLEARANCE || dive.depth > limit+.001) return null;
  dive.depth = Math.min(dive.depth,limit);
  return dive;
}

export function stopDive(dive) {
  Object.assign(dive,{speed:0, steer:0, assist:null});
}

// Sample through the whole stroke so a narrow bank cannot be skipped.
function propel(dive, lander, metres, radius) {
  if (!metres) return;
  const scale = dive.world.radius/radius;
  const clear = dive.ice ? metres : unobstructed(dive,lander,metres*scale)/scale;
  if (Math.abs(clear) + 1e-6 < Math.abs(metres)) dive.speed = 0;
  const steps = Math.ceil(Math.abs(clear));
  for (let i = 0; i < steps; i++) {
    const next = advance(dive.up,dive.forward,clear/steps,radius);
    if (!dive.ice && dive.world.depth(next.up) < MIN_WATER) {
      dive.speed = 0;
      break;
    }
    Object.assign(dive,next);
  }
}

// Compress the long transit across the water column, easing back to manual speed at arrival.
function transit(remaining, dt) {
  return Math.min(remaining, remaining*(1-Math.exp(-1.6*dt)) + 5*dt);
}

/** Advance drilling or a dive in seconds. Return true on recovery. */
export function stepDive(dive, rover, lander, dt, {forward = 0, right = 0, sink = 0} = {}) {
  const {world, ice} = dive;
  if (dive.drilled < ice) {
    dive.drilled = Math.min(ice,dive.drilled + dt*3200);
    return false;
  }
  if (dive.assist === 'recover' && (sink || forward || right)) stopDive(dive);
  if (sink) dive.assist = null;
  const radius = world.radius + (ice ? -world.iceThickness : world.height(dive.up)) - dive.depth;
  if (dive.assist === 'recover') {
    let aligned = !ice;
    if (ice) {
      const {turn:angle,range} = navigation(dive,rover,radius);
      const rotation = clamp(angle,-2.5*dt,2.5*dt);
      turn(dive,rotation);
      const travel = rotation === angle ? transit(range,dt) : 0;
      dive.speed = dt ? travel/dt : 0;
      aligned = range <= .001 || travel >= range;
      if (aligned) Object.assign(dive,{up:rover.up,forward:rover.forward});
      else Object.assign(dive,advance(dive.up,dive.forward,travel,radius));
    }
    const rise = dive.depth-CLEARANCE;
    dive.depth -= transit(rise,dt);
    if (dive.depth <= CLEARANCE && aligned) {
      if (!ice) Object.assign(rover,{up:dive.up, forward:dive.forward});
      return true;
    }
  } else {
    dive.steer = right;
    turn(dive, right*dt*1.55);
    dive.speed += clamp(forward*8-dive.speed,-7*dt,7*dt);
    propel(dive,lander,dt*dive.speed,radius);
    dive.depth += sink*dt*5;
  }
  const bottom = waterColumn(dive)-CLEARANCE;
  dive.depth = clamp(dive.depth,CLEARANCE,bottom);
  if (dive.assist === 'floor') {
    dive.depth += transit(bottom-dive.depth,dt);
    if (dive.depth >= bottom) dive.assist = null;
  }
  return false;
}
