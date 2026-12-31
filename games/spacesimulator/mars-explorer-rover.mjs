import { Vector3 } from 'three';
import { detour } from './mars-explorer-return.mjs';
import { streetClearance } from 'vidgen/planet-settlements';
import { clamp } from 'vidgen/music-time';
import { advance, distance, MARS, tangentFrame } from 'vidgen/planet-surface';

export const RATES = [1, 20, 500, 5000];
const PARK = 10, CLEARANCE = 7.5, BOARD = 14;
const LAUNCH_SPEED = 3.6;
const vector = a => new Vector3(...a);

export function deploy({up, forward}, world = MARS) {
  const rear = advance(up,forward,-7,world.radius);
  const left = vector(up).cross(vector(forward));
  return {world, up: advance(rear.up,left.toArray(),10,world.radius).up, forward: rear.forward,
    travel: 0, odometer: 0, speed: 0, steer: 0, rate: 1, cruise: false, returning: false,
    lift: 0, airtime: 0, protected: true, stress: 0, limited: false};
}

/** A vertical impulse at normal drive speed. Air time and clearance follow local gravity. */
export function jump(rover) {
  if (!rover.airtime && !rover.returning && rover.rate === 1 && !rover.world.isLiquid(rover.up)) rover.airtime = 2*LAUNCH_SPEED/rover.world.gravity;
}

/** Reserve motor power for heating or cooling. Re-enable it to recover full drive. */
export function regulate(rover, weather, dt) {
  if (!rover.world.climate.thermal || rover.racer) return;
  const excess = Math.max(0, weather.temperatureC-70, -80-weather.temperatureC);
  const load = excess ? .02 + excess/5000 + weather.windMps*.005 : -.05;
  rover.stress = clamp(rover.stress + dt*(rover.protected ? -.18 : load));
  if (rover.stress >= 1) rover.limited = true;
  if (rover.stress < .4) rover.limited = false;
}

/** Forward compass bearing in degrees for either vehicle. */
export function headingDegrees({up, forward}) {
  const {east, north} = tangentFrame(up), nose = vector(forward);
  return (Math.atan2(nose.dot(vector(east)),nose.dot(vector(north)))*180/Math.PI+360)%360;
}

/** Bearing to the parked lander in radians clockwise from the rover's nose. */
export function navigation(rover, lander, radius = rover.world.radius) {
  const {up, forward} = rover;
  const home = vector(lander.up), nose = vector(forward), right = nose.clone().cross(vector(up));
  const heading = headingDegrees(rover);
  const range = distance(up,lander.up,radius);
  // At the antipode every initial heading is a shortest route.
  const turn = range < .001 || range > Math.PI*radius-.01 ? 0 : Math.atan2(home.dot(right),home.dot(nose));
  return {heading, range, turn, canBoard: range <= BOARD && !rover.speed && !rover.returning && !rover.airtime};
}

export function stop(rover) {
  Object.assign(rover, {speed: 0, steer: 0, cruise: false, returning: false, route: null, rate: 1});
}

export function turn(rover, angle) {
  rover.forward = vector(rover.forward).applyAxisAngle(vector(rover.up), -angle).normalize().toArray();
}

// Sweep the arc against the foot pads, including when a fast cruise crosses
// the entire parking zone in one frame. Use cross-track distance near zero.
export function unobstructed(rover, lander, metres) {
  const home = vector(lander.up), up = vector(rover.up);
  const course = vector(rover.forward).multiplyScalar(Math.sign(metres));
  const along = rover.world.radius*Math.atan2(home.dot(course),home.dot(up));
  if (along <= 0 || along > Math.abs(metres)+CLEARANCE) return metres;
  const across = rover.world.radius*Math.abs(home.dot(course.cross(up)));
  if (across >= CLEARANCE) return metres;
  const limit = along - Math.sqrt(CLEARANCE**2-across**2);
  return Math.sign(metres)*clamp(limit,0,Math.abs(metres));
}

function travel(rover, metres) {
  Object.assign(rover, advance(rover.up,rover.forward,metres,rover.world.radius));
  rover.travel += metres;
  rover.odometer += Math.abs(metres);
}

function driveHome(rover, lander, dt) {
  const home = navigation(rover,lander);
  if (home.range <= PARK+.01 || home.range <= BOARD && !rover.speed) return stop(rover);
  const waypoint = rover.route?.at(-1);
  const {turn: angle, range} = waypoint ? navigation(rover,waypoint) : home;
  if (waypoint && range < .01) return rover.route.pop();
  const rotation = clamp(angle, -2*dt, 2*dt);
  turn(rover,rotation);
  if (rotation !== angle) {
    rover.steer = Math.sign(angle);
    return;
  }
  rover.steer = 0;
  const remaining = waypoint ? range : range-PARK;
  // Lower time compression progressively. Always cover the final metres at 1×.
  const limit = [0, 120, 3000, 75000];
  const i = limit.findLastIndex(d => remaining > d+.01);
  rover.rate = RATES[i];
  rover.speed = Math.min(24, Math.sqrt(28*remaining));
  const metres = Math.min(remaining-limit[i], rover.speed*dt*rover.rate);
  if (rover.world.settlements?.length) {
    const route = detour(rover,Math.min(remaining,Math.max(metres,4500)));
    if (!route) return stop(rover);
    if (route.length) {
      rover.route = [...(rover.route ?? []), ...route];
      rover.speed = 0;
      return;
    }
  }
  travel(rover,Math.min(metres,home.range-PARK));
  if (metres === remaining) {
    if (waypoint) rover.route.pop();
    else stop(rover);
  }
}

/** Advance one real-time interval. Time compression affects travel, leaving steering responsive. */
export function drive(rover, lander, dt, {right = 0, forward = 0} = {}, maxSpeedMps = Infinity) {
  if (rover.airtime) {
    const t = rover.airtime = Math.max(0,rover.airtime-dt);
    rover.lift = t*(LAUNCH_SPEED - .5*rover.world.gravity*t);
  }
  if (rover.returning) {
    if (!right && !forward) return driveHome(rover,lander,dt);
    stop(rover);
  }
  if (forward) rover.cruise = false;
  rover.steer = right;
  const racer = rover.racer;
  if (right) turn(rover,right*dt*(racer ? 2 : 1.65)/(1+.039*Math.abs(rover.speed)));
  const limit = Math.min(maxSpeedMps,racer ? 46 : rover.limited ? 6 : rover.protected ? 24 : 32);
  const target = rover.cruise ? limit : forward*(forward > 0 ? limit : Math.min(10, limit));
  let seconds = dt*rover.rate;
  if (rover.speed*target < 0) {
    // Count braking and reversing separately in the odometer.
    const brake = racer ? 25 : 18;
    const braking = Math.min(seconds, Math.abs(rover.speed)/brake);
    if (!move(rover,lander,braking,0,brake)) return;
    seconds -= braking;
  }
  if (seconds > 0) move(rover,lander,seconds,target,target ? (racer ? 19 : 9) : 12);
}

// Sweep a free drive up to the outside rail. A vehicle beneath a bridge, above
// a tunnel, or already within the rails at touchdown can still drive away.
function roadsideClearance({world,up,forward},metres) {
  const road = world.motorway, edge = road.lanes.barrier+3, sign = Math.sign(metres);
  const length = Math.abs(metres);
  for (let d = 0; d < length;) {
    const at = advance(up,forward,sign*d,world.radius).up;
    const hit = road.project(at);
    if (!hit) d += 1500;
    else if (hit.distance <= edge+.01) {
      if (!d && hit.distance <= edge) return metres;
      // A step can end within the 1 cm tolerance. Allow the next step away from the rail.
      if (!d && road.project(advance(up,forward,sign,world.radius).up).distance > hit.distance) {
        d = 1;
        continue;
      }
      if (Math.abs(hit.height-world.height(at)) < 4) return sign*Math.max(0,d-.1);
      d += 3;
    } else {
      let gap = hit.distance-edge;
      for (const j of road.junctions) {
        if (j.town || Math.abs(hit.s-j.stop.s) > 2*gap+30) continue;
        gap = Math.min(gap,j.parkingClearance(hit.s,hit.offset));
      }
      if (!d && gap < 0) return metres; // Let a vehicle landed in a footprint escape.
      if (gap <= .01) {
        if (d) return sign*Math.max(0,d-.1);
        const next = road.project(advance(up,forward,.1*sign,world.radius).up);
        if (road.junctions.some(j => !j.town && j.parkingClearance(next.s,next.offset) < gap)) return 0;
        gap = .1;
      }
      d += gap;
    }
  }
  return metres;
}

function move(rover, lander, seconds, target, acceleration) {
  const start = rover.speed, delta = target-start;
  const ramp = Math.min(seconds,Math.abs(delta)/acceleration);
  rover.speed = start + clamp(delta,-acceleration*seconds,acceleration*seconds);
  if (Math.abs(rover.speed) < 1e-10) rover.speed = 0;
  const metres = ramp*(start+rover.speed)*.5 + (seconds-ramp)*target;
  if (!metres) return true;
  let clear = unobstructed(rover,lander,metres);
  if (rover.world.motorway && !rover.airtime) clear = roadsideClearance(rover,clear);
  if (rover.world.settlements?.length) {
    const end = advance(rover.up,rover.forward,clear,rover.world.radius);
    const fraction = streetClearance(rover.world,rover.up,end.up);
    if (fraction < 1) clear = Math.sign(clear)*Math.max(0,Math.abs(clear)*fraction-.05);
  }
  travel(rover,clear);
  if (clear !== metres) stop(rover);
  return clear === metres;
}
