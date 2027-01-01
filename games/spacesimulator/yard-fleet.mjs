import { blueprintId, stats, validateBlueprint } from './yard-blueprint.mjs';
import { createFlight, restoreFlight, stepFlight, STEP } from './yard-flight.mjs';
import { vehicle } from './yard-engineering.mjs';
import { approach, collide, guidance } from './yard-docking.mjs';
import { capture, follow, part, refit, replenish, separate, weigh, weld } from './yard-assembly.mjs';

export { CAPTURE } from './yard-docking.mjs';
const KEY = 'schu-space-simulator/shipyard-fleet';
const LIMIT = 32;
const MAX_LENGTH = 3 * 1024 * 1024;

function check(condition, message = 'Invalid fleet data.') {
  if (!condition) throw new Error(message);
}

function title(value) {
  check(typeof value === 'string' && value.trim() && value.length <= 64 && !/[\p{Cc}<>]/u.test(value),
    'Use a plain name of 1 to 64 characters.');
  return value.trim();
}

function free(ship) {
  check(!ship.mount, 'Release this vessel first.');
  check(!ship.flight.eva, 'Board before changing the assembly.');
  check(ship.flight.environment === 'orbit', 'This operation needs an orbital vessel.');
}

function depot(ship) {
  return ship.flight.blueprint.parts.some(p => p.type === 'arm' && ship.flight.health[p.id]);
}

/** Persistent instances. Fleet actions checkpoint immediately. The flight loop calls save periodically. */
export function createFleet(storage) {
  const ships = new Map();
  let persisted = null, saved = false;
  const list = () => [...ships.values()];
  const children = id => list().filter(ship => ship.mount?.hostId === id);
  const get = id => {
    check(ships.has(id), 'Choose a vessel in your fleet.');
    return ships.get(id);
  };

  // Only free hulls can host docked ships. A docked carrier may itself hold folded craft.
  function move(ship, dt = 0) {
    const attached = children(ship.id);
    follow(ship.flight,attached);
    for (const child of attached) {
      child.flight.elapsed += dt;
      move(child,dt);
    }
  }

  function refresh(ship) {
    const attached = children(ship.id);
    for (const child of attached) weigh(child.flight,children(child.id));
    weigh(ship.flight,attached);
    move(ship);
  }

  function ports(id) {
    const ship = get(id);
    const used = new Set(children(id).map(child => child.mount.partId));
    return ship.flight.blueprint.parts.filter(p =>
      p.type === 'dock' && ship.flight.health[p.id] && !used.has(p.id) && ship.mount?.portId !== p.id);
  }

  function pair(ship) {
    if (!ship.target) return null;
    const { targetId, portId, targetPortId } = ship.target;
    const host = get(targetId);
    if (ship.location !== host.location) return null;
    const port = part(ship.flight,portId), socket = part(host.flight,targetPortId);
    if (port?.type !== 'dock' || socket?.type !== 'dock') return null;
    return { host, port, socket };
  }

  function cancel(id) {
    for (const ship of ships.values()) if (ship.id === id || ship.target?.targetId === id) ship.target = null;
  }

  function restore(data) {
    check(data.version === 1 && Array.isArray(data.ships) && data.ships.length <= LIMIT);
    for (const raw of data.ships) {
      const { id, mount, target } = raw;
      check(typeof id === 'string' && /^[\w-]{1,64}$/.test(id) && !ships.has(id));
      const flight = restoreFlight({ ...raw.flight, loads:[] });
      const ship = { id, name:title(raw.name), location:title(raw.location), flight, mount, target };
      // The voyage validates this parked Earth trajectory on return to the helm.
      if (raw.earthPose!==undefined) ship.earthPose=raw.earthPose;
      ships.set(id,ship);
    }
    const paired = new Set();
    for (const ship of ships.values()) {
      const { mount, flight, id, target } = ship;
      if (mount) {
        const host = get(mount.hostId);
        const block = part(host.flight,mount.partId);
        check(host !== ship && !flight.eva && ship.location === host.location &&
          flight.environment === 'orbit' && host.flight.environment === 'orbit');
        check(children(host.id).filter(c => c.mount.partId === mount.partId).length === 1);
        if (mount.kind === 'dock') {
          check(!host.mount && block?.type === 'dock' && part(flight,mount.portId)?.type === 'dock');
        } else {
          check(mount.kind === 'cargo' && block?.type === 'cargo' && !children(id).length &&
            vehicle(flight.blueprint,flight).report.massKg <= stats(block).payloadKg);
        }
      }
      if (target) {
        const { host, socket } = pair(ship);
        check(!mount && !host.mount && ship !== host && !paired.has(id) && !paired.has(host.id));
        check(flight.environment === 'orbit' && host.flight.environment === 'orbit' && ship.location === host.location);
        check(!children(id).some(child => child.mount.kind === 'dock') &&
          !children(host.id).some(child => child.mount.partId === socket.id));
        paired.add(id);
        paired.add(host.id);
      }
    }
    for (const ship of ships.values()) if (!ship.mount) refresh(ship);
  }

  try {
    const raw = storage().getItem(KEY);
    if (raw && raw.length <= MAX_LENGTH) {
      restore(JSON.parse(raw));
      persisted = raw;
      saved = true;
    }
  } catch { ships.clear(); }

  function save() {
    saved = false;
    try {
      const target = storage();
      if (target.getItem(KEY) !== persisted) return false;
      // Loads and transient instrument readings are derived, never trusted on restore.
      for (const ship of ships.values()) if (ship.target && !pair(ship)) ship.target = null;
      const entries = list().map(ship => ({ ...ship, flight:{ ...ship.flight, loads:[], readings:null } }));
      const text = JSON.stringify({ version:1, ships:entries });
      if (text.length > MAX_LENGTH) return false;
      if (text !== persisted) target.setItem(KEY,text);
      persisted = text;
      saved = true;
    } catch { /* Storage is unavailable. Keep the fleet playable in memory. */ }
    return saved;
  }

  function changed(ship) {
    save();
    return ship;
  }

  function build(bp, options) {
    check(ships.size < LIMIT, 'Retire a vessel to make room in the fleet.');
    const flight = createFlight(bp, { ...options, loads:[] });
    const base = title(options.name ?? bp.name);
    let name = base;
    for (let i=2; list().some(ship => ship.name === name); i++) name = base.slice(0,60) + ' ' + i;
    const location = title(options.location ?? (flight.environment === 'air' ? 'Earth airspace' : 'Earth orbit'));
    return { id:blueprintId(), name, flight, location, target:null, mount:null };
  }

  function dock(ship, { host, port, socket }) {
    capture(host.flight,ship.flight);
    ship.mount = { kind:'dock', hostId:host.id, partId:socket.id, portId:port.id };
    ship.target = null;
    refresh(host);
    changed(ship);
    return { type:'docked', hostId:host.id };
  }

  function step(id, controls = {}) {
    const ship = get(id), f = ship.flight;
    check(!ship.mount, 'Release this vessel before flying.');
    const match = pair(ship);
    if (!match) {
      ship.target = null;
      stepFlight(f,controls);
      move(ship,STEP);
      return null;
    }
    const { host, port, socket } = match;
    const target = host.flight;
    const before = { position:f.position, quaternion:f.quaternion, sweep:f.sweep };
    const others = [host, ...children(host.id).filter(c => c.mount.kind === 'dock')].map(({ id,flight:body }) =>
      ({ id, body, prior:{ position:body.position, quaternion:body.quaternion, sweep:body.sweep } }));
    const command = controls.autoDock && !f.eva ? guidance(f,target,port,socket).controls : controls;
    stepFlight(f,command);
    stepFlight(target);
    move(host,STEP);
    const event = collide(f,target,before,others);
    move(ship,STEP);
    if (event) {
      refresh(host);
      return event;
    }
    if (guidance(f,target,port,socket).canCapture) return dock(ship,match);
    return null;
  }

  return {
    get list() { return list(); },
    get saved() { return saved; },
    current:() => storage().getItem(KEY)===persisted,
    get, children, ports, step, save,
    exchange(id,parked) {
      const ship = get(id);
      free(ship);
      check(!children(id).length && !ship.target && !list().some(s=>s.target?.targetId===id),
        'Release attached craft and end approaches first.');
      check(!ships.has(parked.id), 'Flagship already in the fleet.');
      ships.delete(id);
      ships.set(parked.id,parked);
      return changed(parked);
    },
    launch(bp, options = {}) {
      const ship = build(bp, options);
      ships.set(ship.id,ship);
      return changed(ship);
    },
    rename(id,name) {
      const ship = get(id);
      ship.name = title(name);
      return changed(ship);
    },
    retire(id) {
      const ship = get(id);
      check(!ship.mount && !children(id).length, 'Release all vessels before retiring.');
      cancel(id);
      ships.delete(id);
      return changed(ship);
    },
    refit(id,bp) {
      const ship = get(id);
      free(ship);
      check(!children(id).length, 'Release attached vessels before refitting.');
      refit(ship.flight,validateBlueprint(bp));
      cancel(id);
      return changed(ship);
    },
    rendezvous(id,targetId,{ portId, targetPortId, rangeM = 12 } = {}) {
      const ship = get(id), host = get(targetId);
      free(ship);
      free(host);
      check(ship !== host, 'Choose another vessel to dock with.');
      check(ship.location === host.location, 'Choose a vessel at the same location.');
      check(!children(id).some(c => c.mount.kind === 'dock'), 'Undock visitors before starting an approach.');
      check(Number.isFinite(rangeM) && rangeM >= 0 && rangeM <= 10000, 'Choose a range from 0 to 10,000 m.');
      const port = ports(id).find(p => !portId || portId === p.id);
      const socket = ports(targetId).find(p => !targetPortId || targetPortId === p.id);
      check(port && socket, 'Both vessels need a free working docking port.');
      cancel(id);
      cancel(targetId);
      approach(ship.flight, host.flight, port, socket, rangeM);
      ship.target = { targetId, portId:port.id, targetPortId:socket.id };
      move(ship);
      return changed(ship);
    },
    cancel(id) {
      const ship = get(id);
      cancel(id);
      return changed(ship);
    },
    guidance(id) {
      const ship = get(id), match = pair(ship);
      return match && guidance(ship.flight,match.host.flight,match.port,match.socket);
    },
    stow(id,source,{ bayId, name } = {}) {
      const host = get(id);
      free(host);
      const existing = typeof source === 'string';
      const guest = existing ? get(source) : build(source,{
        name, mode:host.flight.mode, environment:host.flight.environment, location:host.location,
      });
      if (existing) {
        check(guest.mount?.hostId === id && guest.mount.kind === 'dock', 'Dock with the carrier before stowing.');
        check(!children(guest.id).length, 'Unload this vessel before stowing.');
      }
      const mass = vehicle(guest.flight.blueprint,guest.flight).report.massKg;
      const used = new Set(children(id).map(c => c.mount.partId));
      const bay = host.flight.blueprint.parts.find(p => p.type === 'cargo' && (!bayId || p.id === bayId) &&
        !used.has(p.id) && stats(p).payloadKg * host.flight.health[p.id] >= mass);
      check(bay, 'Fit a free cargo bay rated for at least ' + Math.ceil(mass) + ' kg.');
      guest.mount = { kind:'cargo', hostId:id, partId:bay.id };
      ships.set(guest.id,guest);
      refresh(host);
      return changed(guest);
    },
    release(id) {
      const ship = get(id), mount = ship.mount;
      check(mount, 'Choose a docked or stowed vessel.');
      const host = get(mount.hostId);
      free(host);
      cancel(host.id);
      refresh(host);
      separate(host.flight,ship,children(host.id).filter(s => s !== ship));
      ship.mount = null;
      if (mount.kind === 'dock') ship.target = { targetId:host.id, portId:mount.portId, targetPortId:mount.partId };
      move(host);
      move(ship);
      return changed(ship);
    },
    service(id) {
      const ship = get(id);
      const host = ship.mount?.kind === 'dock' ? get(ship.mount.hostId) : ship;
      free(host);
      check(ship.mount?.kind !== 'cargo' && depot(host), 'Dock at a depot with a working assembly arm.');
      replenish(ship.flight);
      refresh(host);
      return changed(ship);
    },
    join(id) {
      const ship = get(id);
      check(ship.mount?.kind === 'dock', 'Dock the module before welding.');
      const host = get(ship.mount.hostId);
      free(host);
      const ids = weld(host.flight,ship);
      for (const child of children(id)) {
        child.mount.hostId = host.id;
        child.mount.partId = ids.get(child.mount.partId);
      }
      ships.delete(id);
      refresh(host);
      return changed(host);
    },
  };
}
