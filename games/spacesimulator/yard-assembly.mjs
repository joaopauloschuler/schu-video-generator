import { Euler, MathUtils, Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { PITCH, forward, orient, rotated, stats, validateBlueprint } from './yard-blueprint.mjs';
import { createFlight, pointVelocity, setLoads, worldDirection, worldPoint } from './yard-flight.mjs';
import { vehicle } from './yard-engineering.mjs';
import { retainWheels } from './yard-service.mjs';
import { tripReactor } from './yard-thermal.mjs';
import { bounds } from './yard-spatial.mjs';
import { centre, joint, rotation } from './yard-docking.mjs';

export const part = (f,id) => f.blueprint.parts.find(p => p.id === id);
const dry = f => vehicle(f.blueprint, f).report.dryMassKg;

function mounting(host, guest) {
  const { mount, flight } = guest;
  const block = part(host, mount.partId);
  const ship = vehicle(flight.blueprint, flight);
  const folded = mount.kind === 'cargo';
  const { turn, origin } = folded ? { turn:rotation(block), origin:centre(block) } :
    joint(part(flight, mount.portId), block);
  const com = folded ? origin : ship.com.applyQuaternion(turn).add(origin);
  return { turn, origin, load:{ id:block.id, at:com.toArray(), massKg:ship.report.massKg } };
}

/** Treat each mounted assembly as one load. A folded craft is centred inside its bay. */
export function weigh(host, children) {
  setLoads(host, children.map(child => mounting(host,child).load));
}

export function follow(host, children) {
  if (!children.length) return;
  const com = vehicle(host.blueprint,host).com.toArray();
  for (const guest of children) {
    const { turn, origin, load } = mounting(host,guest);
    const f = guest.flight;
    f.position = worldPoint(host, origin.toArray());
    f.quaternion = new Quaternion(...host.quaternion).multiply(turn).toArray();
    f.velocity = pointVelocity(host, load.at, com);
    f.omega = new Vector3(...host.omega).applyQuaternion(turn.invert()).toArray();
    f.readings = null;
  }
}

/** Capture dissipates relative motion. The combined centre follows total linear momentum. */
export function capture(host, guest) {
  const a = vehicle(host.blueprint,host).report.massKg;
  const b = vehicle(guest.blueprint,guest).report.massKg;
  host.velocity = host.velocity.map((v,i) => (v*a + guest.velocity[i]*b) / (a+b));
}

export function separate(host, guest, remaining) {
  const f = guest.flight, block = part(host,guest.mount.partId);
  const before = vehicle(host.blueprint,host);
  const carried = vehicle(f.blueprint,f);
  const folded = guest.mount.kind === 'cargo';
  const direction = folded ? new Vector3(0,1,0).applyQuaternion(rotation(block)) : new Vector3(...forward(block));
  if (folded) {
    // The bay deploys a folded craft clear of the carrier before firing its springs.
    const top = Math.max(...host.blueprint.parts.map(p => centre(p).dot(direction) + PITCH/2));
    const lift = top - centre(block).dot(direction) - bounds(f.blueprint).min.y + 1;
    f.position = worldPoint(host, centre(block).addScaledVector(direction,lift).toArray());
  }
  weigh(host,remaining);
  const after = vehicle(host.blueprint,host);
  host.velocity = pointVelocity(host,after.com.toArray(),before.com.toArray());
  const kick = worldDirection(host,direction.multiplyScalar(0.8).toArray());
  for (let i=0; i<3; i++) {
    f.velocity[i] += kick[i] * after.report.massKg / before.report.massKg;
    host.velocity[i] -= kick[i] * carried.report.massKg / before.report.massKg;
  }
}

/** Preserve the service record on matching blocks, including resized or repositioned ones. */
export function refit(f, bp) {
  if (bp.id !== f.blueprint.id) throw new Error('Open this vessel in the editor before refitting it.');
  const fresh = createFlight(bp, { mode:f.mode, environment:f.environment, budget:f.budget });
  let retained = 0;
  for (const block of fresh.blueprint.parts) {
    const id = block.id;
    const previous = part(f,id);
    if (previous?.type !== block.type) continue;
    fresh.health[id] = f.health[id];
    const capacity = stats(block).wheelCapacityNms;
    if (capacity) retained += f.health[id]*Math.min(capacity,stats(previous).wheelCapacityNms);
    if (id in fresh.fuelKg) fresh.fuelKg[id] = Math.min(fresh.fuelKg[id], f.fuelKg[id]);
    if (fresh.thermalKWh && id in fresh.thermalKWh) {
      fresh.thermalKWh[id] = Math.min(f.thermalKWh[id],stats(block).thermalKWh*f.health[id]);
    }
  }
  if (fresh.thermalKWh) f.thermalKWh = fresh.thermalKWh;
  else delete f.thermalKWh;
  if (fresh.altitudeGravity) f.altitudeGravity = true;
  for (const key of ['sweep','sweepTarget','sun','field','bypassRecovery','thermalReactor','holdHeat']) {
    if (key in fresh) f[key] ??= fresh[key];
    else delete f[key];
  }
  retainWheels(f,vehicle(f.blueprint,f).report.wheelCapacityNms,retained);
  f.blueprint = fresh.blueprint;
  f.health = fresh.health;
  f.fuelKg = fresh.fuelKg;
  tripReactor(f);
  f.batteryKWh = Math.min(f.batteryKWh, vehicle(f.blueprint,f).report.batteryKWh);
  f.readings = null;
}

const grid = v => v.toArray().map(n => Math.round(n) || 0);
const degrees = q => new Euler().setFromQuaternion(q).toArray().slice(0,3)
  .map(n => ((Math.round(MathUtils.radToDeg(n)/90) + 4) % 4) * 90);

// Weld the facing flanges, swivelling each docking ring onto an exposed side.
// Both blocks retain their hardware, mass, health and a usable docking face.
function swivel(port, parts) {
  for (const axis of ['x','y','z']) for (const turns of [1,-1]) {
    const candidate = { ...port, rotation:rotated(port,axis,turns) };
    const face = forward(candidate);
    if (!parts.some(p => p.at.every((n,i) => n === port.at[i] + face[i]))) return candidate;
  }
  throw new Error('Clear a side of each mating port before welding.');
}

/** Consume a docked module into the host grid, preserving its inventories under fresh part IDs. */
export function weld(host, guest) {
  const f = guest.flight;
  const socket = part(host,guest.mount.partId), port = part(f,guest.mount.portId);
  const { turn, origin } = joint(port,socket);
  const parts = [...host.blueprint.parts], health = { ...host.health }, fuelKg = { ...host.fuelKg };
  const ids = new Map();
  let index = 0;
  for (const block of f.blueprint.parts) {
    let id;
    do { id = 'm' + ++index; } while (Object.hasOwn(health,id));
    const at = grid(centre(block).applyQuaternion(turn).add(origin).divideScalar(PITCH));
    const rotationDeg = degrees(turn.clone().multiply(rotation(block)));
    parts.push({ ...block, id, at, rotation:rotationDeg });
    ids.set(block.id,id);
    health[id] = f.health[block.id];
    if (Object.hasOwn(f.fuelKg,block.id)) fuelKg[id] = f.fuelKg[block.id];
  }
  const other = parts.find(p => p.id === ids.get(port.id));
  const blueprint = validateBlueprint({ ...host.blueprint,
    parts:parts.map(p => p === socket || p === other ? swivel(p,parts) : p) });
  const a = dry(host), b = dry(f);
  const incomingSpin = orient({rotation:degrees(turn)},f.wheelMomentumNms);
  host.wheelMomentumNms = host.wheelMomentumNms.map((n,i) => n+incomingSpin[i]);
  Object.assign(host, { blueprint, health, fuelKg, readings:null,
    heat:(host.heat*a + f.heat*b)/(a+b), batteryKWh:host.batteryKWh + f.batteryKWh,
    budget:Math.min(Number.MAX_VALUE, host.budget + f.budget) });
  for (const key of ['sweep','sweepTarget','sun','field','bypassRecovery']) if (key in f) host[key] ??= f[key];
  if (f.thermalKWh) {
    host.thermalKWh ??= {};
    for (const [id,stored] of Object.entries(f.thermalKWh)) host.thermalKWh[ids.get(id)] = stored;
    host.holdHeat ||= f.holdHeat;
  }
  // Joining two banks must never restart a shut-down reactor.
  if (f.thermalReactor) {
    const incoming = f.thermalReactor;
    const bank = host.thermalReactor ??= { ...incoming };
    bank.level = Math.min(bank.level,incoming.level);
    if (bank.status==='running') bank.status = incoming.status;
  }
  tripReactor(host);
  return ids;
}

/** Dockside supplies are external. All tank contents are restored by propellant type. */
export function replenish(f) {
  for (const block of f.blueprint.parts) {
    f.health[block.id] = 1;
    if (Object.hasOwn(f.fuelKg,block.id)) f.fuelKg[block.id] = stats(block).fuelKg;
  }
  f.batteryKWh = vehicle(f.blueprint,f).report.batteryKWh;
  f.heat = 0;
  f.readings = null;
}
