import { Vector3 } from 'three';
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
  if (!rover.world.climate.thermal) return;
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
  Object.assign(rover, {speed: 0, steer: 0, cruise: false, returning: false, rate: 1});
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
  const {turn: angle, range} = navigation(rover,lander);
  if (range <= PARK+.01 || range <= BOARD && !rover.speed) return stop(rover);
  const rotation = clamp(angle, -2*dt, 2*dt);
  turn(rover,rotation);
  if (rotation !== angle) {
    rover.steer = Math.sign(angle);
    return;
  }
  rover.steer = 0;
  const remaining = range - PARK;
  // Lower time compression progressively. Always cover the final metres at 1×.
  const limit = [0, 120, 3000, 75000];
  const i = limit.findLastIndex(d => remaining > d+.01);
  rover.rate = RATES[i];
  rover.speed = Math.min(24, Math.sqrt(28*remaining));
  const metres = Math.min(remaining-limit[i], rover.speed*dt*rover.rate);
  travel(rover,metres);
  if (metres === remaining) stop(rover);
}

/** Advance one real-time interval. Time compression affects travel, leaving steering responsive. */
export function drive(rover, lander, dt, {right = 0, forward = 0} = {}) {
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
  if (right) turn(rover,right*dt*1.65/(1+.039*Math.abs(rover.speed)));
  const limit = rover.limited ? 6 : rover.protected ? 24 : 32;
  const target = rover.cruise ? limit : forward*(forward > 0 ? limit : Math.min(10, limit));
  let seconds = dt*rover.rate;
  if (rover.speed*target < 0) {
    // Count braking and reversing separately in the odometer.
    const braking = Math.min(seconds, Math.abs(rover.speed)/18);
    if (!move(rover,lander,braking,0,18)) return;
    seconds -= braking;
  }
  if (seconds > 0) move(rover,lander,seconds,target,target ? 9 : 12);
}

function move(rover, lander, seconds, target, acceleration) {
  const start = rover.speed, delta = target-start;
  const ramp = Math.min(seconds,Math.abs(delta)/acceleration);
  rover.speed = start + clamp(delta,-acceleration*seconds,acceleration*seconds);
  if (Math.abs(rover.speed) < 1e-10) rover.speed = 0;
  const metres = ramp*(start+rover.speed)*.5 + (seconds-ramp)*target;
  if (!metres) return true;
  let clear = unobstructed(rover,lander,metres);
  if (rover.world.settlements?.length) {
    const end = advance(rover.up,rover.forward,clear,rover.world.radius);
    const fraction = streetClearance(rover.world,rover.up,end.up);
    if (fraction < 1) clear = Math.sign(clear)*Math.max(0,Math.abs(clear)*fraction-.05);
  }
  travel(rover,clear);
  if (clear !== metres) stop(rover);
  return clear === metres;
}
