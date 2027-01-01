import { clamp } from 'vidgen/music-time';
import { createTraffic, followLane, laneClear, motorwaySpeed, stepTraffic } from 'vidgen/planet-motorway-traffic';
import { stop } from './mars-explorer-rover.mjs';

const buffer = 4; // Keep both axles and the nose clear of the end of the deck.
const validDirection = d => d === 1 || d === -1;
const laneGuidance = 800, minimumNotice = 240, mergeApproach = 300, taper = 100; // Metres before the slip, even at 130 km/h.

export const fullRangeKm = 560;
export const reserveKmh = 70;

/** Range in metres, with extra drag above cruise speed. */
export function batteryRange(kmh) {
  return fullRangeKm*1000/(1+.6*Math.max(0,(kmh/110)**2-1));
}

export function useBattery(trip,metres,speed) {
  trip.battery = Math.max(0,trip.battery-metres/batteryRange(speed*3.6));
}

export function motorwayTrip(road,s = road.showcase,direction = 1) {
  if (!Number.isFinite(s) || !validDirection(direction)) return;
  const lane = road.lanes.count-1;
  const travelled = direction > 0 ? s : road.length-s;
  const trip = {s:clamp(s,buffer,road.length-buffer),direction,lane,
    offset:direction*road.lanes.centers[lane],lateral:0,cruiseKmh:110,free:false,
    battery:clamp(1-travelled/(fullRangeKm*1000))};
  trip.traffic = createTraffic(road,trip);
  return trip;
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

export function plannedRoute(road,{navigation,direction,hubPath}) {
  if (hubPath) return hubPath;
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
  return trip.navigation?.metres != null || ((path?.exitS ?? trip.exitS)-trip.s)*trip.direction <= laneGuidance;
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
  if (turn.distance <= laneGuidance) requestLane(road,trip,rover,1);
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
      if (returning || gap <= 0 || gap < taper && lane !== centers.length-1) return;
    } else if (!Number.isFinite(metres) || s !== path.exitS || metres < 0 || metres >= path.length ||
        (returning ? metres < path.arrival : metres > path.arrival) ||
        offset !== direction*centers.at(-1) || lateral !== 0 || lane !== centers.length-1 ||
        speed > path.sample(metres).limit/3.6 || atStop(road,trip) && speed || free && !atStop(road,trip)) return;
    if (navigation.merging === true && returning && metres >= path.length-mergeApproach)
      trip.navigation.merging = true;
    if (navigation.cafe === true && !free && target === 'service' && atStop(road,trip))
      trip.navigation.cafe = true;
  }
  trip.traffic = data.traffic === false ? false : createTraffic(road,trafficDriver(road,trip,speed),data.traffic);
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
  if (atStop(road,trip) || !trip.hubPath && !remaining(road,trip)) stop(rover);
}

export function adjustCruise(trip,rover,delta) {
  trip.cruiseKmh = clamp(trip.cruiseKmh+delta,60,130);
  rover.cruise = true;
}

// Track the station alongside a slip, relinquishing the lane once clear of the split.
// Reserve a gap while still on the straight approach to the taper.
function trafficDriver(road,trip,speed,joinLane = null) {
  const {navigation:nav,offset,lane} = trip;
  let {s,direction} = trip, away = false, ramp = false;
  if (nav?.metres != null) {
    const path = plannedRoute(road,trip);
    direction = path.returnDirection;
    const distance = nav.returning ? path.length-nav.metres : nav.metres;
    const split = nav.returning ? path.joinS : path.exitS;
    s = split+Math.sign(nav.station-split)*Math.min(Math.abs(nav.station-split),distance);
    away = distance > (nav.returning ? mergeApproach : taper);
    ramp = nav.returning && !nav.merging && distance > taper;
  }
  return {s,direction,lane,offset:nav?.metres != null ? direction*road.lanes.centers[1] : offset,
    speed,away,ramp,joinLane:ramp ? 1 : joinLane};
}

export function setTraffic(road,trip,enabled) {
  if (enabled === !!trip.traffic) return;
  trip.traffic = enabled && createTraffic(road,trafficDriver(road,trip,0));
  trip.blocked = 0;
  trip.following = false;
  if (!enabled && guidedLane(road,trip)) trip.lane = 1;
}

/** Test both blind spots before committing to the requested lane. */
export function requestLane(road,trip,rover,lane) {
  if (lane !== trip.lane && trip.traffic && !laneClear(road,trip.traffic.cars,trafficDriver(road,trip,rover.speed),lane)) {
    trip.blocked = 1.6;
    return false;
  }
  trip.blocked = 0;
  trip.lane = lane;
  return true;
}

/** Advance in seconds. Network trips return unused time at each link, hub or service boundary.
 * A hub is a guided path with no arrival station unless this is the final stop. */
export function driveMotorway(road,trip,rover,seconds,{right = 0,forward = 0} = {},rate = 1) {
  let path = plannedRoute(road,trip);
  const nav = trip.navigation, outside = trip.hubPath ? 1 : road.lanes.count-1;
  const network = trip.hubPath || trip.exitS != null;
  if (forward) rover.cruise = false;
  while (seconds > 0) {
    const access = path && nav.metres !== null;
    const edge = access ? (nav.returning ? path.length : path.arrival ?? path.length)-nav.metres
      : path || network ? ((path?.exitS ?? trip.exitS)-trip.s)*trip.direction : remaining(road,trip);
    // Longer substeps are confined to empty high-speed links, away from ramps.
    const dt = Math.min(seconds,trip.exitS != null && !trip.traffic && !access && edge > 800 ? .5 : .1);
    seconds -= dt;
    const start = rover.speed;
    let clearance = Infinity, approachBrake = 0;
    let cap = access ? path.sample(nav.metres).speed : motorwaySpeed(road,trip,remaining(road,trip));
    const guided = (network || path) && edge <= laneGuidance;
    const wanted = !guided && right < 0 ? 0 : outside;
    // Recheck on each substep, including the first one after a merge. Never queue a released key.
    const seeking = !access && (guided || right) && !requestLane(road,trip,rover,wanted);
    if (trip.traffic) {
      trip.blocked = Math.max(0,(trip.blocked || 0)-dt/rate);
      const driver = trafficDriver(road,trip,start,seeking ? wanted : null);
      // Once accepted, protect the gap all the way through the taper, even after a reload.
      if (!driver.away && driver.ramp && laneClear(road,trip.traffic.cars,driver,outside)) {
        nav.merging = true;
        driver.ramp = false;
        driver.joinLane = null;
      }
      const wait = !driver.away && (driver.ramp || guided && seeking);
      const pace = stepTraffic(road,trip.traffic,driver,dt);
      clearance = pace.space;
      if (wait) {
        const room = Math.max(0,edge-taper-2);
        clearance = Math.min(clearance,room);
        cap = Math.min(cap,Math.sqrt(4*room));
        approachBrake = start*start/(2*Math.max(.01,room));
      }
      trip.following = wait || pace.speed < Math.min(cap,trip.cruiseKmh/3.6);
      cap = Math.min(cap,pace.speed);
    }
    if (edge === 0) {
      if (!trip.traffic) break;
      continue;
    }
    if (access && !nav.returning && path.arrival != null) cap = Math.min(cap,Math.sqrt(4*edge));
    else if (path && !access && edge < 350) cap = Math.min(cap,Math.sqrt(path.sample(0).speed**2+4*edge));
    if (!trip.battery) cap = Math.min(cap,reserveKmh/3.6);
    const target = Math.min(cap,rover.cruise ? trip.cruiseKmh/3.6 : forward > 0 ? Infinity : 0);
    const brake = forward < 0 ? 8 : rover.cruise || start >= cap ? 3 : 1.1;
    rover.speed = start+clamp(target-start,-Math.max(brake,approachBrake)*dt,3.6*dt);
    rover.speed = Math.min(rover.speed,Math.sqrt(16*Math.max(0,clearance)));
    const distance = Math.min(edge,Math.max(0,clearance),dt*(start+rover.speed)/2);
    if (!distance) {
      if (!trip.traffic) break;
      continue;
    }
    if (access) {
      nav.metres += distance;
      if (distance === edge) {
        if (!nav.returning) nav.metres = path.arrival ?? path.length;
        else {
          trip.s = path.joinS;
          trip.direction = path.returnDirection;
          trip.offset = trip.direction*road.lanes.centers[outside];
          delete trip.navigation;
          path = null;
        }
      } else {
        rover.speed = Math.min(rover.speed,path.sample(nav.metres).speed);
        if (!nav.returning && path.arrival != null) rover.speed = Math.min(rover.speed,Math.sqrt(4*(path.arrival-nav.metres)));
      }
    } else {
      followLane(road,trip,distance);
      if (!trip.traffic && (path || network) && ((path?.exitS ?? trip.exitS)-trip.s)*trip.direction <= laneGuidance)
        trip.lane = outside;
      if ((path || network) && distance === edge) {
        trip.s = path?.exitS ?? trip.exitS;
        trip.offset = trip.direction*road.lanes.centers[outside];
        trip.lateral = 0;
        if (nav) nav.metres = 0;
      }
      if (network) rover.speed = Math.min(rover.speed,road.profile(trip.s).limit/3.6);
    }
    useBattery(trip,distance,(start+rover.speed)/2);
    rover.odometer += distance;
    rover.travel += distance;
    if (network && distance === edge) break;
  }
  positionCar(road,trip,rover);
  return seconds;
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
