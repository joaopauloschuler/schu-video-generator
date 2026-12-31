// A moving window around one driver, in motorway stations (m) and speeds (m/s).
import {hash,seedKey} from "./planet-noise.js";

const {abs,min,max,sqrt} = Math;
const radius = 720, standstill = 11;
export const trafficCapacity = 40;

/** Speed cap in m/s for upcoming signs, including a stop at the optional distance. */
export function motorwaySpeed(road,{s,direction},distance = Infinity) {
  const zones = road.limits;
  let i = 0, hi = zones.length;
  while (i+1 < hi) {
    const mid = (i+hi)>>1;
    if (s < zones[mid].start) hi = mid;
    else i = mid;
  }
  let speed2 = min((zones[i].limit/3.6)**2,4*distance);
  for (let j = i+direction; zones[j]; j += direction) {
    const zone = zones[j], ahead = direction > 0 ? zone.start-s : s-zone.end;
    if (4*(ahead-5) >= speed2) break;
    speed2 = min(speed2,(zone.limit/3.6)**2+4*max(0,ahead-5));
  }
  return sqrt(speed2);
}

/** Damped steering in distance so a stopped vehicle cannot slide. */
export function followLane(road,car,distance) {
  const goal = car.direction*road.lanes.centers[car.lane];
  const error = car.offset-goal;
  const k = 1/18, slope = car.lateral+k*error, decay = Math.exp(-k*distance);
  car.offset = goal+(error+slope*distance)*decay;
  car.lateral = (car.lateral-k*slope*distance)*decay;
  car.s += distance*car.direction;
}

function spawn(road,state,s,direction,lane,kind,kmh) {
  if (s < 8 || s > road.length-8 || state.cars.length >= trafficCapacity) return;
  const id = ++state.serial, roll = hash(id+seedKey(road.seed))>>>0;
  lane ??= roll%3 ? 1 : 0;
  kind ??= lane && roll%4 === 0 ? "lorry" : roll%5 < 2 ? "estate" : "car";
  kmh ??= kind === "lorry" ? 85+roll%6 : lane ? 99+roll%29 : 121+roll%10;
  const car = {s,direction,lane,id,kind,kmh,braking:false,
    offset:direction*road.lanes.centers[lane],lateral:0};
  car.speed = min(kmh/3.6,motorwaySpeed(road,car));
  state.cars.push(car);
}

// Reserve both lanes during a lane change. Lengths include a margin for yaw on bends.
const half = car => car.kind === "lorry" ? 6.4 : 2.8;
const gap = (a,b) => abs(a.s-b.s)-half(a)-half(b);
const occupies = (road,car,lane) => car.lane === lane ||
  abs(car.direction*car.offset-road.lanes.centers[car.lane]) > .22;

// Leave room for an instant stop (Space) even when the leader is accelerating.
const stoppingDistance = speed => speed*speed/16;
function safe(behind,ahead,space) {
  const speed = behind.speed;
  return space > standstill+max(1.1*speed,stoppingDistance(speed))+max(0,speed*speed-ahead.speed*ahead.speed)/7;
}

/** Check front and rear closing speeds, including vehicles still crossing the paint. */
export function laneClear(road,cars,car,lane) {
  for (const other of cars) {
    if (car === other || car.direction !== other.direction || !occupies(road,other,lane)) continue;
    const space = gap(car,other);
    if (car.direction*(other.s-car.s) > 0 ? !safe(car,other,space) : !safe(other,car,space)) return false;
  }
  return true;
}

function restore(road,driver,data) {
  if (!Number.isSafeInteger(data?.serial) || data.serial < 0 || !Array.isArray(data.cars)
      || data.cars.length > trafficCapacity) return;
  const cars = [];
  for (const item of data.cars) {
    if (!item) return;
    const {s,direction,lane,offset,lateral,speed,braking,kind,kmh,id} = item;
    if (![s,offset,lateral,speed].every(Number.isFinite) || s < 0 || s > road.length ||
        abs(s-driver.s) > radius+10 || ![1,-1].includes(direction) ||
        ![0,1].includes(lane) || direction*offset < road.lanes.centers[0] ||
        direction*offset > road.lanes.centers[1] || abs(lateral) > .1 ||
        !Number.isInteger(kmh) || kmh < 85 || kmh > 130 || speed < 0 || speed*3.6 > min(kmh,road.profile(s).limit)+.001 ||
        !["lorry","estate","car"].includes(kind) || !Number.isInteger(id) || id <= 0 || id > data.serial ||
        cars.some(c => c.id === id)) return;
    const car = {s,direction,lane,offset,lateral,speed,braking:braking === true,kind,kmh,id};
    const conflict = c => direction === c.direction && gap(car,c) < 3 &&
      (occupies(road,car,c.lane) || occupies(road,c,lane));
    if (cars.some(conflict) || !driver.away && !driver.ramp && conflict(driver)) return;
    cars.push(car);
  }
  return {cars,serial:data.serial};
}

/** Seed or restore the nearby stream. Supply a driver with s, direction, lane, offset and speed. */
export function createTraffic(road,driver,data) {
  const saved = restore(road,driver,data);
  if (saved) return saved;
  const {s,direction} = driver;
  const state = {cars:[],serial:0};
  const add = (delta,sign,...args) => spawn(road,state,s+direction*delta,direction*sign,...args);
  if (driver.lane === 1 && !occupies(road,driver,0)) add(3,1,0,"car",129);
  add(83,1,1,"estate",99);
  add(235,1,1,"lorry",88);
  add(29,-1,0,"car",125);
  add(77,-1,1,"lorry",89);
  for (const sign of [-1,1]) {
    for (let d = sign > 0 ? 380 : 199; d < radius; d += 137) add(d,sign);
    for (let d = 165; d < radius; d += 132) add(-d,sign);
  }
  return state;
}

function replenish(road,state,s) {
  const {cars} = state;
  let count = 0, east = s, west = s, eastRear = s, westRear = s;
  for (const car of cars) {
    if (abs(car.s-s) > radius) continue;
    cars[count++] = car;
    if (car.direction > 0) {
      east = max(east,car.s);
      eastRear = min(eastRear,car.s);
    } else {
      west = min(west,car.s);
      westRear = max(westRear,car.s);
    }
  }
  cars.length = count;
  // Insert only outside the view, never in a new gap beside the driver.
  const spacing = 105+(hash(state.serial)>>>0)%75;
  if (s+radius-east > spacing) spawn(road,state,s+radius,1);
  if (west-s+radius > spacing) spawn(road,state,s-radius,-1);
  if (eastRear-s+radius > spacing) spawn(road,state,s-radius,1);
  if (s+radius-westRear > spacing) spawn(road,state,s+radius,-1);
}

function chooseLane(road,cars,car) {
  if (occupies(road,car,1-car.lane)) return;
  let pass = false;
  for (const other of cars) {
    if (other.direction !== car.direction || !occupies(road,other,1)) continue;
    const ahead = (other.s-car.s)*car.direction;
    if (ahead > 0 && ahead < (car.lane ? 115 : 155) && car.kmh/3.6 > other.speed+1) {
      pass = true;
      break;
    }
  }
  const lane = pass ? 0 : 1;
  if (lane !== car.lane && laneClear(road,cars,car,lane)) car.lane = lane;
}

function pace(road,cars,car) {
  let speed = Infinity, space = Infinity;
  for (const other of cars) {
    if (car === other || car.direction !== other.direction) continue;
    const ahead = (other.s-car.s)*car.direction;
    if (ahead > 320) continue;
    // On a guided approach, let the car alongside run ahead, while
    // subsequent traffic leaves a gap behind the merging driver.
    if (car.joining && occupies(road,other,1) && ahead <= 0 && -ahead < 20+other.speed)
      speed = min(speed,max(0,other.speed-8));
    if (ahead <= 0) continue;
    const following = !other.ramp && (occupies(road,other,car.lane) || occupies(road,car,other.lane));
    const yielding = other.joining && occupies(road,car,1) && ahead >= 20+car.speed;
    const entering = car.joining && occupies(road,other,1);
    if (!following && !entering && !yielding) continue;
    const distance = gap(car,other)-standstill;
    if (following && !car.ramp) space = min(space,distance);
    const headway = max(1.65*other.speed,other.speed*other.speed/14);
    speed = min(speed,max(0,other.speed+(distance-headway)/2.8));
  }
  return {speed,space};
}

/** Advance one substep (up to 0.1 s). The driver may be away from the deck or seeking
 * a gap on the right. Return the driver's target speed and hard travel clearance. */
export function stepTraffic(road,state,driver,dt) {
  replenish(road,state,driver.s);
  const {cars} = state;
  const count = cars.length;
  if (!driver.away) cars.push(driver);
  for (let i = 0; i < count; i++) chooseLane(road,cars,cars[i]);
  const response = driver.away ? {speed:Infinity,space:Infinity} : pace(road,cars,driver);
  for (let i = 0; i < count; i++) {
    const car = cars[i], {speed,space} = pace(road,cars,car);
    const target = min(speed,motorwaySpeed(road,car),car.kmh/3.6);
    const next = min(car.speed+dt*2,max(car.speed-dt*3,target),sqrt(16*max(0,space)));
    car.braking = next < car.speed-dt*.4 || next < .1;
    const distance = min(max(0,space),dt*(next+car.speed)/2);
    car.speed = next;
    followLane(road,car,distance);
  }
  cars.length = count;
  for (let i = count-1; i >= 0; i--) {
    if (cars[i].s <= 0 || cars[i].s >= road.length) cars.splice(i,1);
  }
  return response;
}
