import { validateBlueprint } from './yard-blueprint.mjs';
import { portFuel } from './universe-ports.mjs';
import { analyze } from './yard-engineering.mjs';
import { check, integer, plainName, RESOURCES, WORLDS, DEPOT_LIMIT, emptyStock, pay } from './universe-industry.mjs';

export const MAX_FREIGHTERS = 6;
const profiles = new WeakMap();
const standard = Object.freeze({
  name:'Swift packet',capacity:64,months:24,fuel:8,cost:Object.freeze({ ore:32,parts:40 }),
});

/** Rate a Shipyard blueprint with the autonomous tender pod fitted to every freighter. */
export function freighterStats(blueprint = null) {
  if (blueprint === null) return standard;
  const bp = validateBlueprint(blueprint);
  if (profiles.has(bp)) return profiles.get(bp);
  const stats = analyze(bp,{ mode:'engineering',budget:Number.MAX_SAFE_INTEGER });
  check(stats.canLaunch,stats.errors.join(' '));
  check(stats.acceleration > 0 && stats.deltaV > 0,'Fit a working rocket drive and matching tank.');
  const capacity = Math.min(128,16+Math.floor(stats.payloadKg/80));
  const months = Math.max(10,Math.ceil(48/(1+Math.sqrt(stats.deltaV/3000)+Math.sqrt(stats.acceleration/24))));
  const fuel = Math.min(32,3+Math.ceil(stats.massKg/4000));
  const cost = { ore:12+Math.min(100,Math.ceil(stats.dryMassKg/400)),
    parts:16+Math.min(120,Math.ceil(stats.cost/1200)) };
  const profile = Object.freeze({ name:bp.name,capacity,months,fuel,cost:Object.freeze(cost) });
  profiles.set(bp,profile);
  return profile;
}

export function launchFreighter(g, home, { blueprint = null,name }) {
  check(g.freighters.length < MAX_FREIGHTERS,'Retire a freighter to free a fleet slot.');
  const bp = blueprint === null ? null : validateBlueprint(blueprint);
  const stats = freighterStats(bp);
  let id = 1;
  while (g.freighters.some(ship => ship.id === id)) id++;
  const ship = { id,home,blueprint:bp,name:plainName(name ?? stats.name),order:null,flight:null,delivered:0 };
  pay(g.colonies[home].stock,stats.cost);
  g.freighters.push(ship);
  return { id,cost:stats.cost };
}

function checkOrder(g, ship, { to,resource,amount }, returning = false) {
  check(WORLDS.includes(to) && to !== ship.home && g.colonies[to],'Select another settled world.');
  check(RESOURCES.includes(resource),'Select a resource to ship.');
  const { capacity } = freighterStats(ship.blueprint);
  check(returning ? amount === 0 : integer(amount,1,capacity),`Ship 1 to ${capacity} units per trip.`);
  return { to,resource,amount };
}

/** Holds arriving later reserve real warehouse space, including during local production. */
export function reservations(g) {
  const incoming = { mars:emptyStock(), proxima:emptyStock() };
  for (const { flight } of g.freighters) {
    if (flight && flight.amount) incoming[flight.to][flight.resource] += flight.amount;
  }
  return incoming;
}

const duration = (g, profile) => g.accord === 'exchange' ? Math.ceil(profile.months/2) : profile.months;

function queued(g, ship, incoming, fuel) {
  const { to,resource,amount } = ship.order;
  const stock = g.colonies[ship.home].stock;
  if (g.colonies[to].stock[resource]+incoming[to][resource]+amount > DEPOT_LIMIT) {
    return 'Waiting for destination storage.';
  }
  if (stock.fuel < fuel + (resource === 'fuel' ? amount : 0)) return 'Waiting for fuel.';
  if (stock[resource] < amount) return `Waiting for ${resource}.`;
  return null;
}

function depart(g, ship, incoming) {
  if (!ship.order || ship.flight) return;
  const stats = freighterStats(ship.blueprint);
  const fuel = portFuel(g,ship.home,stats.fuel);
  if (queued(g,ship,incoming,fuel)) return;
  const { to,resource,amount } = ship.order;
  const stock = g.colonies[ship.home].stock;
  stock.fuel -= fuel;
  stock[resource] -= amount;
  incoming[to][resource] += amount;
  const months = duration(g,stats);
  ship.flight = { ...ship.order,arrive:g.month+months,returns:g.month+2*months };
}

/** Process deliveries before assigning any new cargo. A stopped ship still finishes its trip. */
export function stepFreight(g, incoming) {
  for (const ship of g.freighters) {
    const flight = ship.flight;
    if (!flight) continue;
    if (flight.arrive === g.month) {
      const { to,resource,amount } = flight;
      g.colonies[to].stock[resource] += amount;
      incoming[to][resource] -= amount;
      ship.delivered += amount;
      flight.amount = 0;
    }
    if (flight.returns === g.month) ship.flight = null;
  }
  for (const ship of g.freighters) depart(g,ship,incoming);
}

function findShip(g, id) {
  const ship = g.freighters.find(item => item.id === id);
  check(ship,'Choose a freighter.');
  return ship;
}

/** Show the current leg independently of any change to the next sailing. */
export function freighterReport(g, id) {
  const ship = findShip(g,id);
  const profile = freighterStats(ship.blueprint);
  const { flight,order } = ship;
  const fuel = portFuel(g,ship.home,profile.fuel);
  let status = 'idle', eta = null, reason = null;
  if (flight) {
    status = flight.amount ? 'outbound' : 'return';
    eta = flight.amount ? flight.arrive : flight.returns;
  } else if (order) {
    status = 'queued';
    reason = queued(g,ship,reservations(g),fuel);
  }
  return { ...profile,fuel,name:ship.name,months:duration(g,profile),status,eta,reason };
}

export function fleetCommand(g, cmd) {
  const ship = findShip(g,cmd.id);
  if (cmd.op === 'retire') {
    check(!ship.flight,'Stop the order and wait for the return flight.');
    g.freighters.splice(g.freighters.indexOf(ship),1);
    return {};
  }
  if (cmd.op === 'stop') {
    check(ship.order,'No standing order to stop.');
    ship.order = null;
  } else {
    ship.order = checkOrder(g,ship,cmd);
    depart(g,ship,reservations(g));
  }
  return { report:freighterReport(g,ship.id) };
}

export function restoreFreighters(g, list) {
  check(Array.isArray(list) && list.length <= MAX_FREIGHTERS);
  const ids = new Set();
  return Array.from(list,raw => {
    const { id,home,delivered,order,flight } = raw;
    check(integer(id,1,MAX_FREIGHTERS) && !ids.has(id));
    ids.add(id);
    check(WORLDS.includes(home) && g.colonies[home]);
    const blueprint = raw.blueprint === null ? null : validateBlueprint(raw.blueprint);
    const stats = freighterStats(blueprint);
    check(integer(delivered,0,g.month*stats.capacity));
    const ship = { id,home,blueprint,name:plainName(raw.name),order:null,flight:null,delivered };
    if (order !== null) ship.order = checkOrder(g,ship,order);
    if (flight !== null) {
      const { arrive,returns } = flight;
      check(integer(arrive,1,Number.MAX_SAFE_INTEGER) && integer(returns,g.month+1,g.month+2*stats.months));
      const months = returns-arrive;
      // An agreement changes new trips only. A ship can still be on the older timetable.
      check(months === stats.months || months === duration(g,stats));
      check(integer(arrive-months,Math.max(g.colonies.mars?.founded,g.colonies.proxima?.founded),g.month));
      const route = checkOrder(g,ship,flight,arrive <= g.month);
      ship.flight = { ...route,arrive,returns };
    }
    return ship;
  });
}
