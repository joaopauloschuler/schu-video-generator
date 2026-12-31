import { clamp } from 'vidgen/music-time';
import { stop } from './mars-explorer-rover.mjs';

const buffer = 4; // Keep both axles and the nose clear of the end of the deck.
const validDirection = d => d === 1 || d === -1;
const laneGuidance = 800, minimumNotice = 240; // Metres before the slip, even at 130 km/h.

export const fullRangeKm = 560;
export const reserveKmh = 70;

/** Battery fraction for the distance driven in metres, with extra drag above cruise speed. */
export function useBattery(trip,metres,speed) {
  const drag = 1+.6*Math.max(0,(speed*3.6/110)**2-1);
  trip.battery = Math.max(0,trip.battery-drag*metres/(fullRangeKm*1000));
}

export function motorwayTrip(road,s = road.showcase,direction = 1) {
  if (!Number.isFinite(s) || !validDirection(direction)) return;
  const lane = road.lanes.count-1;
  const travelled = direction > 0 ? s : road.length-s;
  return {s:clamp(s,buffer,road.length-buffer),direction,lane,
    offset:direction*road.lanes.centers[lane],lateral:0,cruiseKmh:110,free:false,
    battery:clamp(1-travelled/(fullRangeKm*1000))};
}

/** Reachable turns in driving order, measured to the split rather than the bridge. */
export function upcomingTurns(road,{s,direction,navigation},notice = minimumNotice) {
  const turns = [];
  for (const junction of road.junctions) {
    const distance = direction*(junction.exitS(direction)-s);
    // A driver already lined up can still choose another street at that exit.
    if (distance >= notice || distance > 0 && junction.stop.s === navigation?.station)
      turns.push({junction,distance});
  }
  return direction > 0 ? turns : turns.reverse();
}

export function plannedRoute(road,{navigation,direction}) {
  if (!navigation) return;
  const junction = road.junctions.find(j => j.stop.s === navigation.station);
  return junction?.route(direction,navigation.target,navigation.returnDirection);
}

export function atStop(road,trip) {
  const nav = trip?.navigation;
  return nav?.metres != null && !nav.returning && nav.metres === plannedRoute(road,trip)?.arrival;
}

export function guidedLane(road,trip) {
  const path = plannedRoute(road,trip);
  return !!path && (trip.navigation.metres != null || (path.exitS-trip.s)*trip.direction <= laneGuidance);
}

/** Select a stop or clear the route with a null station, only before leaving the motorway. */
export function selectExit(road,trip,rover,station,target) {
  if (!trip || trip.free || trip.navigation?.metres != null) return false;
  if (station === null) {
    delete trip.navigation;
    return true;
  }
  const turn = upcomingTurns(road,trip).find(t => t.junction.stop.s === station);
  if (!turn?.junction.targets.includes(target)) return false;
  trip.navigation = {station,target,metres:null,returning:false,returnDirection:trip.direction};
  rover.cruise = true;
  if (turn.distance <= laneGuidance) trip.lane = road.lanes.count-1;
  return true;
}

export function continueDrive(road,trip,rover,direction = trip.direction) {
  if (trip.free || !atStop(road,trip) || !validDirection(direction)) return false;
  const navigation = {...trip.navigation,returnDirection:direction,returning:true};
  const path = plannedRoute(road,{...trip,navigation});
  if (!path) return false;
  delete navigation.cafe;
  navigation.metres = path.arrival;
  trip.navigation = navigation;
  rover.cruise = true;
  return true;
}

/** Validate station, lateral motion and speed separately from the ordinary rover save. */
export function readTrip(road,data) {
  if (!data) return;
  const {s,direction,lane,offset,lateral,cruiseKmh,free,speed,cruise,navigation,battery = 1} = data;
  const centers = road.lanes.centers;
  if (!validDirection(direction) || !Number.isFinite(s) || s < buffer || s > road.length-buffer ||
      !Number.isInteger(lane) || centers[lane] == null || !Number.isFinite(offset) ||
      direction*offset < centers[0] || direction*offset > centers.at(-1) ||
      !Number.isFinite(lateral) || Math.abs(lateral) > .3 ||
      !Number.isFinite(speed) || speed < 0 || speed > road.profile(s).limit/3.6 ||
      !Number.isFinite(battery) || battery < 0 || battery > 1 ||
      !Number.isInteger(cruiseKmh) || cruiseKmh < 60 || cruiseKmh > 130) return;
  const trip = {s,direction,lane,offset,lateral,cruiseKmh,battery,free:free === true,speed,cruise:cruise === true};
  if (navigation != null) {
    const {station,target,metres,returning,returnDirection} = navigation;
    if (typeof target !== 'string' || typeof returning !== 'boolean' || !validDirection(returnDirection) ||
        !returning && direction !== returnDirection) return;
    trip.navigation = {station,target,metres,returning,returnDirection};
    const path = plannedRoute(road,trip);
    if (!path) return;
    if (metres === null) {
      const gap = direction*(path.exitS-s);
      if (returning || gap <= 0 || gap <= laneGuidance && lane !== centers.length-1) return;
    } else if (!Number.isFinite(metres) || s !== path.exitS || metres < 0 || metres >= path.length ||
        (returning ? metres < path.arrival : metres > path.arrival) ||
        offset !== direction*centers.at(-1) || lateral !== 0 || lane !== centers.length-1 ||
        speed > path.sample(metres).limit/3.6 || atStop(road,trip) && speed || free && !atStop(road,trip)) return;
    if (navigation.cafe === true && !free && target === 'service' && atStop(road,trip))
      trip.navigation.cafe = true;
  }
  return trip;
}

export function remaining(road,{s,direction}) {
  return Math.max(0,(direction > 0 ? road.length-s : s)-buffer);
}

/** The deck frame on a slip already faces the driver, in either travel direction. */
export function driveDeck(road,trip) {
  const {s,direction,offset,navigation} = trip;
  if (navigation?.metres != null) return plannedRoute(road,trip).sample(navigation.metres);
  const deck = road.sample(s,offset);
  if (direction === 1) return deck;
  return {...deck,forward:deck.forward.map(v => -v),right:deck.right.map(v => -v),
    grade:-deck.grade,curve:-deck.curve};
}

export function positionCar(road,trip,rover) {
  const deck = driveDeck(road,trip);
  const lateral = trip.direction*trip.lateral, norm = Math.hypot(1,lateral);
  rover.up = deck.up;
  rover.forward = deck.forward.map((v,i) => (v+lateral*deck.right[i])/norm);
  rover.racer = true;
  rover.steer = clamp(deck.curve*7+lateral*1.4,-1,1);
  if (!remaining(road,trip) || atStop(road,trip)) stop(rover);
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

function followLane(road,trip,distance) {
  const goal = trip.direction*road.lanes.centers[trip.lane];
  const error = trip.offset-goal;
  const k = 1/18, slope = trip.lateral+k*error, decay = Math.exp(-k*distance);
  trip.offset = goal+(error+slope*distance)*decay;
  trip.lateral = (trip.lateral-k*slope*distance)*decay;
  trip.s += distance*trip.direction;
}

/** Advance in seconds. A critically damped lane change runs in distance so a stopped car cannot slide. */
export function driveMotorway(road,trip,rover,seconds,{right = 0,forward = 0} = {}) {
  let path = plannedRoute(road,trip);
  const nav = trip.navigation, outside = road.lanes.count-1;
  if (right && !guidedLane(road,trip)) trip.lane = right < 0 ? 0 : outside;
  if (forward) rover.cruise = false;
  while (seconds > 0 && remaining(road,trip)) {
    const access = path && nav.metres !== null;
    const edge = !path ? remaining(road,trip) : access ? (nav.returning ? path.length : path.arrival)-nav.metres
      : (path.exitS-trip.s)*trip.direction;
    if (edge === 0) break;
    const dt = Math.min(seconds,.1);
    seconds -= dt;
    let cap = access ? path.sample(nav.metres).speed : speedCap(road,trip);
    if (access && !nav.returning) cap = Math.min(cap,Math.sqrt(4*edge));
    else if (path && !access && edge < 350) cap = Math.min(cap,Math.sqrt(path.sample(0).speed**2+4*edge));
    if (!trip.battery) cap = Math.min(cap,reserveKmh/3.6);
    const target = Math.min(cap,rover.cruise ? trip.cruiseKmh/3.6 : forward > 0 ? Infinity : 0);
    const start = rover.speed;
    const brake = forward < 0 ? 8 : rover.cruise || start >= cap ? 3 : 1.1;
    rover.speed = start+clamp(target-start,-brake*dt,3.6*dt);
    const distance = Math.min(edge,dt*(start+rover.speed)/2);
    if (!distance) break;
    if (access) {
      nav.metres += distance;
      if (distance === edge) {
        if (!nav.returning) nav.metres = path.arrival;
        else {
          trip.s = path.joinS;
          trip.direction = path.returnDirection;
          trip.offset = trip.direction*road.lanes.centers[outside];
          delete trip.navigation;
          path = null;
        }
      } else {
        rover.speed = Math.min(rover.speed,path.sample(nav.metres).speed);
        if (!nav.returning) rover.speed = Math.min(rover.speed,Math.sqrt(4*(path.arrival-nav.metres)));
      }
    } else {
      followLane(road,trip,distance);
      if (path && (path.exitS-trip.s)*trip.direction <= laneGuidance) trip.lane = outside;
      if (path && distance === edge) {
        trip.s = path.exitS;
        trip.offset = trip.direction*road.lanes.centers[outside];
        trip.lateral = nav.metres = 0;
      }
    }
    useBattery(trip,distance,(start+rover.speed)/2);
    rover.odometer += distance;
    rover.travel += distance;
  }
  positionCar(road,trip,rover);
}

/** A level pull-off clear of the guardrail, with room ahead and behind for the camera. */
export function vergePose(road,trip) {
  const {s,direction} = trip;
  if (trip.navigation?.metres != null) {
    if (atStop(road,trip)) return driveDeck(road,trip);
    return;
  }
  // Both the exit and the merge cross the 23 m parking offset.
  if (road.junctions.some(j => s >= j.exitS(1) && s <= j.exitS(-1))) return;
  if ([-45,0,45].some(delta => road.profile(s+delta).structure !== 'pass')) return;
  const {up,forward} = road.sample(s,23*direction);
  return {up,forward:forward.map(v => v*direction)};
}
