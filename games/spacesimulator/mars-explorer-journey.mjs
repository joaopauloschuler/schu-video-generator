import { Vector3 } from 'three';
import { streets } from 'vidgen/planet-motorway-junctions';
import { RATES } from './mars-explorer-rover.mjs';
import { atStop, batteryRange, continueDrive, driveDeck, driveMotorway, guidedLane, motorwayTrip,
  plannedRoute, positionCar, readTrip, requestLane, selectExit, setTraffic, upcomingTurns } from './mars-explorer-motorway.mjs';

// A leg starts at the incoming trim, follows the hub through the rotary, then
// follows the outbound link. Survey only the current link, even on a world lap.
function itinerary(network,path,origin,target) {
  const {graph,trim} = network;
  const legs = [];
  let start = 0, incoming = origin;
  for (const [i,id] of path.entries()) {
    const next = path[i+1];
    const link = graph.adjacency.get(id)?.find(l => l.to === next);
    if (!link && i < path.length-1) return;
    const hub = network.hub(graph.byId.get(id));
    const route = hub.route(incoming,link?.edge ?? target);
    if (!route) return;
    legs.push({hub,route,link,start});
    start += route.length;
    if (link) {
      incoming = link.edge;
      start += incoming.length-2*trim;
    } else route.arrival = route.length;
  }
  return legs;
}

function enterHub(j,metres = 0) {
  const {battery,cruiseKmh} = j.trip;
  j.road = null;
  j.trip = {hubPath:j.legs[j.index].route,navigation:{metres},battery,cruiseKmh,
    direction:1,lane:1,lateral:0,traffic:false};
}

function trafficEnabled(j) {
  return j.trafficEnabled && j.rate <= 20;
}

function chargeDistance(road,trip) {
  const path = plannedRoute(road,trip);
  return path ? path.length-Math.abs(path.joinS-path.exitS) : 0;
}

// At 130 km/h the full battery still covers 450 km. Leave enough range
// for the worst spacing between chargers, even on consecutive short links.
function planCharge(j,rover) {
  const {road,trip} = j;
  if (!road || trip.navigation) return;
  const range = batteryRange(130);
  if (j.remaining < (trip.battery-.04)*range) return;
  const turn = upcomingTurns(road,trip).find(({junction,distance}) =>
    junction.stop.charge && distance >= (trip.battery-.4)*range);
  if (!turn) return;
  const {cruise} = rover;
  selectExit(road,trip,rover,turn.junction.stop.s,'service');
  rover.cruise = cruise;
}

function enterLink(j,rover) {
  const {edge,sign} = j.legs[j.index].link, {trim} = j.network;
  const road = j.road = j.network.edgeRoad(edge);
  const trip = motorwayTrip(road,sign === 1 ? trim : road.length-trim,sign);
  trip.exitS = road.length-trip.s;
  trip.battery = j.trip.battery;
  trip.cruiseKmh = j.trip.cruiseKmh;
  j.trip = trip;
  setTraffic(road,trip,trafficEnabled(j));
  planCharge(j,rover);
}

function journey(network,path,{from,to,origin,target,lap,rate,traffic}) {
  if (!Array.isArray(path) || !path.length || path.length > 1024 || path[0] !== from || path.at(-1) !== to ||
      ![0,1,-1].includes(lap) || !RATES.includes(rate) || typeof traffic !== 'boolean') return;
  if (!path.every(id => network.graph.byId.has(id))) return;
  if (lap && path.join('/') !== network.graph.lap(lap).join('/')) return;
  const legs = itinerary(network,path,origin,target);
  if (!legs) return;
  return {
    network,legs,path,from,to,origin,target,lap,rate,trafficEnabled:traffic,
    index:0,extra:0,charges:0,free:false,trip:{battery:1,cruiseKmh:110},
    get hub() { return this.road ? null : this.legs[this.index].hub; },
    get deck() { return driveDeck(this.road ?? this.hub,this.trip); },
    get arrived() { return !this.road && atStop(this.hub,this.trip); },
    get next() { return this.arrived ? this.to : this.path[this.index+1]; },
    get exits() { return network.graph.adjacency.get(this.next) ?? []; },
    get traffic() {
      if (!this.trip.traffic) return false;
      const {trim} = network;
      return {cars:this.trip.traffic.cars.filter(c => c.s >= trim && c.s <= this.road.length-trim)};
    },
    get metres() {
      const {start,route} = this.legs[this.index], {s,direction,navigation} = this.trip;
      const along = !this.road ? 0 : route.length+(direction > 0 ? s : this.road.length-s)-network.trim;
      return this.extra+start+along+(navigation?.metres ?? 0);
    },
    get length() {
      const last = this.legs.at(-1);
      return last.start+last.route.length+this.extra+(this.road ? chargeDistance(this.road,this.trip) : 0);
    },
    get remaining() { return Math.max(0,this.length-this.metres); },
    get nextMetres() {
      const next = this.legs[this.index+1];
      return next ? next.start+this.extra+(this.road ? chargeDistance(this.road,this.trip) : 0)-this.metres : this.remaining;
    },
  };
}

/** Use the first city on W1. Some stops along the lap are offshore relays. */
export function journeyDefaults(network) {
  const {graph} = network, loop = graph.lap(), from = loop[0];
  const yard = network.hub(graph.byId.get(from)).town.shipyard;
  const to = yard ? 'tokyo' : loop.find(id => id !== from && graph.byId.get(id).kind === 'city')
    ?? graph.cities.find(city => city.id !== from).id;
  return {from,to,origin:yard ? 'shipyard' : 'city'};
}

/** Start at a city facility. A lap returns to the departure facility by default. */
export function startJourney(network,options = {}) {
  if (!network) return;
  const {graph} = network, defaults = journeyDefaults(network);
  const {lap = 0,from = defaults.from,to = lap ? from : defaults.to,origin = lap ? defaults.origin : 'city',
    target = lap ? origin : 'city',rate = 1,traffic = true} = options;
  const path = lap ? graph.lap(lap) : graph.route(from,to);
  const j = journey(network,path,{from,to,origin,target,lap,rate,traffic});
  if (j) enterHub(j);
  return j;
}

/** Keep the current turn and link. An optional neighbour fixes the next exit before routing onward. */
export function planTurn(j,to,target = 'city',via) {
  if (!j?.next || j.free || via != null && !j.exits.some(link => link.to === via)) return false;
  const {network,next,arrived} = j;
  const tail = network.graph.route(via ?? next,to);
  if (!tail.length) return false;
  if (via != null) tail.unshift(next);
  const path = arrived ? tail : j.path.slice(0,j.index+1).concat(tail);
  const from = arrived ? j.to : j.from, origin = arrived ? j.target : j.origin;
  const plan = journey(network,path,{from,to,origin,target,rate:j.rate,traffic:j.trafficEnabled,lap:0});
  if (!plan) return;
  if (!arrived) Object.assign(plan,{index:j.index,extra:j.extra,road:j.road,trip:j.trip});
  return plan;
}

export function routeJourney(j,rover,to,target = 'city',via) {
  const plan = planTurn(j,to,target,via);
  if (!plan) return false;
  const {path,from,origin} = plan;
  if (j.arrived) {
    plan.trip = j.trip;
    enterHub(plan);
    Object.assign(j,{index:0,extra:0,charges:0,trip:plan.trip});
    rover.cruise = true;
    positionCar(plan.hub,plan.trip,rover);
  }
  Object.assign(j,{legs:plan.legs,path,from,to,origin,target,lap:0});
  planCharge(j,rover);
  return true;
}

export function setJourneyRate(j,rover,rate) {
  if (!j || j.arrived || !RATES.includes(rate)) return false;
  j.rate = rate;
  if (rate !== 1) rover.cruise = true;
  if (j.road) setTraffic(j.road,j.trip,trafficEnabled(j));
  return true;
}

export function journeyLane(j,rover,lane) {
  return !!j?.road && [0,1].includes(lane) && !guidedLane(j.road,j.trip) &&
    requestLane(j.road,j.trip,rover,lane);
}

/** Consume the complete interval across links, service loops and hubs. */
export function driveJourney(j,rover,seconds,stick,charge) {
  if (j.arrived) return;
  if (j.rate > 1 && (!rover.cruise || stick?.forward)) setJourneyRate(j,rover,1);
  seconds *= j.rate;
  while (seconds > 0) {
    const {trip,road,hub} = j;
    const cruise = rover.cruise && !stick?.forward;
    const detour = road && trip.navigation?.returning ? chargeDistance(road,trip) : 0;
    seconds = driveMotorway(road ?? hub,trip,rover,seconds,stick,j.rate);
    if (j.arrived) {
      j.rate = 1;
      break;
    }
    if (!road && trip.navigation.metres === trip.hubPath.length) enterLink(j,rover);
    else if (road && trip.s === trip.exitS) {
      j.index++;
      enterHub(j);
    } else if (road && atStop(road,trip)) {
      charge(trip);
      j.charges++;
      continueDrive(road,trip,rover);
      rover.cruise = cruise;
    } else if (detour && !trip.navigation) {
      j.extra += detour;
      planCharge(j,rover);
    } else if (!road || trip.navigation?.metres !== 0) break;
    positionCar(j.road ?? j.hub,j.trip,rover);
  }
}

/** Store only itinerary IDs and driver state. Rebuild every survey and deck on load. */
export function saveJourney(j,rover) {
  const {from,to,origin,target,lap,rate,trafficEnabled:traffic,path,index,extra,charges,free,road,trip} = j;
  const driver = {speed:free ? 0 : rover.speed,cruise:!free && rover.cruise};
  return {from,to,origin,target,lap,rate,traffic,path,index,extra,charges,free,link:!!road,
    trip:road ? {...trip,...driver} : {...driver,metres:trip.navigation.metres,
      hubLength:j.hub.town?.shipyard ? trip.hubPath.length : undefined,
      cruiseKmh:trip.cruiseKmh,battery:trip.battery}};
}

// The saved distance follows the 3D street chords. Keep the common motorway
// approaches fixed and rescale only the replaced streets at either end.
function airportStreets(hub,town) {
  let previous, length = 0, arrival;
  for (const point of streets(hub,town,'airport',true)) {
    const position = new Vector3(...point.up).multiplyScalar(hub.radius+point.height);
    if (previous) length += previous.distanceTo(position);
    if (point.arrival) arrival = length;
    previous = position;
  }
  return {entry:arrival,exit:length-arrival};
}

function restoreAirportTrip(j,trip,route) {
  const {hub,index,origin,target,path} = j;
  const from = !index && origin === 'airport', to = index === path.length-1 && target === 'airport';
  if (trip.hubLength != null || !hub.town?.shipyard || !from && !to) return trip;
  if (!Number.isFinite(trip.metres) || !Number.isFinite(trip.speed)) return;
  const old = airportStreets(hub,{...hub.town,shipyard:null}), now = airportStreets(hub,hub.town);
  const shift = from ? now.exit-old.exit : 0;
  const remaining = route.length-shift-(to ? now.entry-old.entry : 0)-trip.metres;
  if (remaining < -.00001) return;
  let metres = trip.metres+shift;
  if (remaining < .00001) metres = route.length;
  else if (from && trip.metres < old.exit) metres = trip.metres/old.exit*now.exit;
  else if (to && remaining < old.entry) metres = route.length-remaining/old.entry*now.entry;
  const speed = trip.speed <= 35/3.6 ? Math.min(trip.speed,route.sample(metres).speed) : trip.speed;
  return {...trip,metres,speed};
}

export function readJourney(network,data) {
  if (!network || !data) return;
  const {index,extra,charges,link,free} = data;
  let {trip} = data;
  if (!trip || !Number.isInteger(index) || index < 0 || index >= data.path?.length ||
      !Number.isSafeInteger(charges) || charges < 0 || !Number.isFinite(extra) || extra < 0 || extra > charges*500 ||
      typeof link !== 'boolean' || typeof free !== 'boolean' || typeof trip.cruise !== 'boolean') return;
  const j = journey(network,data.path,data);
  if (!j) return;
  Object.assign(j,{index,extra,charges,free});
  const {route,link:outgoing} = j.legs[index];
  if (link) {
    if (!outgoing || trip.direction !== outgoing.sign || trip.free || free ||
        !!trip.traffic !== trafficEnabled(j) || trip.s < network.trim || trip.s > outgoing.edge.length-network.trim) return;
    j.road = network.edgeRoad(outgoing.edge);
    const exitS = outgoing.sign > 0 ? j.road.length-network.trim : network.trim;
    if (trip.s === exitS || trip.exitS !== exitS ||
        Math.abs(trip.s-exitS) < 100 && trip.lane !== 1) return;
    j.trip = readTrip(j.road,trip);
    if (!j.trip || atStop(j.road,j.trip)) return;
    j.trip.exitS = exitS;
  } else {
    trip = restoreAirportTrip(j,trip,route);
    if (!trip) return;
    const {metres,speed,cruiseKmh,battery} = trip;
    if (![metres,speed,battery].every(Number.isFinite) || metres < 0 || metres > route.length ||
        battery < 0 || battery > 1 || speed < 0 || speed > route.sample(metres).speed+.00001 ||
        !Number.isInteger(cruiseKmh) || cruiseKmh < 60 || cruiseKmh > 130 ||
        outgoing && metres === route.length) return;
    j.trip = trip;
    enterHub(j,metres);
    if (j.arrived ? speed || trip.cruise || j.rate !== 1 : free) return;
  }
  j.trip.speed = trip.speed;
  j.trip.cruise = trip.cruise;
  return j;
}
