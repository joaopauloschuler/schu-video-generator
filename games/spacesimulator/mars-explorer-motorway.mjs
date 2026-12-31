import { clamp } from 'vidgen/music-time';
import { stop } from './mars-explorer-rover.mjs';

const buffer = 4; // Keep both axles and the nose clear of the end of the deck.
const validDirection = d => d === 1 || d === -1;

export function motorwayTrip(road,s = road.showcase,direction = 1) {
  if (!Number.isFinite(s) || !validDirection(direction)) return;
  const lane = road.lanes.count-1;
  return {s:clamp(s,buffer,road.length-buffer),direction,lane,
    offset:direction*road.lanes.centers[lane],lateral:0,cruiseKmh:110,free:false};
}

/** Validate station, lateral motion and speed separately from the ordinary rover save. */
export function readTrip(road,data) {
  if (!data) return;
  const {s,direction,lane,offset,lateral,cruiseKmh,free,speed,cruise} = data;
  const centers = road.lanes.centers;
  if (!validDirection(direction) || !Number.isFinite(s) || s < buffer || s > road.length-buffer ||
      !Number.isInteger(lane) || centers[lane] == null || !Number.isFinite(offset) ||
      direction*offset < centers[0] || direction*offset > centers.at(-1) ||
      !Number.isFinite(lateral) || Math.abs(lateral) > .3 ||
      !Number.isFinite(speed) || speed < 0 || speed > road.profile(s).limit/3.6 ||
      !Number.isInteger(cruiseKmh) || cruiseKmh < 60 || cruiseKmh > 130) return;
  return {s,direction,lane,offset,lateral,cruiseKmh,free:free === true,speed,cruise:cruise === true};
}

export function remaining(road,{s,direction}) {
  return Math.max(0,(direction > 0 ? road.length-s : s)-buffer);
}

/** Use signed offsets in the survey frame and a driver-relative lane index on both sides. */
export function positionCar(road,trip,rover) {
  const {s,direction,offset,lateral} = trip;
  const deck = road.sample(s,offset);
  const norm = Math.hypot(1,lateral);
  rover.up = deck.up;
  rover.forward = deck.forward.map((v,i) => (direction*v+lateral*deck.right[i])/norm);
  rover.racer = true;
  rover.steer = clamp(direction*(deck.curve*7+lateral*1.4),-1,1);
  if (!remaining(road,trip)) stop(rover);
}

export function adjustCruise(trip,rover,delta) {
  trip.cruiseKmh = clamp(trip.cruiseKmh+delta,60,130);
  rover.cruise = true;
}

// Compute the braking envelope from upcoming signs, looking through short limit zones.
function speedCap(road,trip) {
  const {s,direction} = trip;
  const i = road.limits.findIndex(p => s < p.end);
  let speed2 = Math.min((road.limits[i].limit/3.6)**2,4*remaining(road,trip));
  for (let j = i+direction; road.limits[j]; j += direction) {
    const zone = road.limits[j];
    const distance = direction > 0 ? zone.start-s : s-zone.end;
    if (4*(distance-5) >= speed2) break;
    speed2 = Math.min(speed2,(zone.limit/3.6)**2+4*Math.max(0,distance-5));
  }
  return Math.sqrt(speed2);
}

/** Advance in seconds. A critically damped lane change runs in distance so a stopped car cannot slide. */
export function driveMotorway(road,trip,rover,seconds,{right = 0,forward = 0} = {}) {
  const {direction} = trip;
  if (right) trip.lane = right < 0 ? 0 : road.lanes.count-1;
  if (forward) rover.cruise = false;
  const goal = direction*road.lanes.centers[trip.lane];
  while (seconds > 0 && remaining(road,trip)) {
    const dt = Math.min(seconds,.1);
    seconds -= dt;
    const cap = speedCap(road,trip);
    const target = Math.min(cap,rover.cruise ? trip.cruiseKmh/3.6 : forward > 0 ? Infinity : 0);
    const start = rover.speed;
    const brake = forward < 0 ? 8 : rover.cruise || start >= cap ? 3 : 1.1;
    rover.speed = start+clamp(target-start,-brake*dt,3.6*dt);
    const distance = Math.min(remaining(road,trip),dt*(start+rover.speed)/2);
    if (!distance) break;
    const error = trip.offset-goal;
    const k = 1/18, slope = trip.lateral+k*error, decay = Math.exp(-k*distance);
    trip.offset = goal+(error+slope*distance)*decay;
    trip.lateral = (trip.lateral-k*slope*distance)*decay;
    trip.s += distance*direction;
    rover.odometer += distance;
    rover.travel += distance;
  }
  positionCar(road,trip,rover);
}

/** A level pull-off clear of the guardrail, with room ahead and behind for the camera. */
export function vergePose(road,{s,direction}) {
  if ([-45,0,45].some(delta => road.profile(s+delta).structure !== 'pass')) return;
  const {up,forward} = road.sample(s,23*direction);
  return {up,forward:forward.map(v => v*direction)};
}
