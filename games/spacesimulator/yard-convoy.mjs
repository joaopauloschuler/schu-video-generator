import { starter } from './yard-blueprint.mjs';

/** Add two independent, persistent ships, or roll back if the fleet is full. */
export function quickStart(fleet, kind, mode) {
  const host = fleet.launch(starter(kind),{ mode });
  let tug;
  try {
    if (kind==='carrier') {
      fleet.stow(host.id,starter('tug'));
      return host;
    }
    tug = fleet.launch(starter('tug'),{ mode });
    return fleet.rendezvous(tug.id,host.id);
  } catch (error) {
    if (tug) fleet.retire(tug.id);
    fleet.retire(host.id);
    throw error;
  }
}

export function incoming(fleet,ship) {
  return fleet.list.find(other => other.target?.targetId===ship.id);
}

/** A rendezvous involves both assemblies, including docked visitors and their cargo. */
export function approachPilot(fleet,ship) {
  while (ship.mount) ship = fleet.get(ship.mount.hostId);
  return ship.target ? ship : incoming(fleet,ship);
}

const visitors = (fleet,id) => fleet.children(id).filter(other => other.mount.kind==='dock');

/** Leave ongoing approaches intact until the pilot explicitly ends them. */
export function destinations(fleet,ship) {
  const eligible = other => !other.mount && !other.target && !other.flight.eva &&
    other.flight.environment==='orbit' && !incoming(fleet,other) && fleet.ports(other.id).length;
  if (!eligible(ship) || visitors(fleet,ship.id).length) return [];
  return fleet.list.filter(other => other!==ship && other.location===ship.location && eligible(other));
}

/** Bind an actual fleet entry to the deck clock. The UI owns the panel and the view. */
export function convoy(fleet,ship,carrier=null) {
  const { id, flight } = ship;
  let assisted = false, nextSave = flight.elapsed + 3;
  function nearby() {
    const hostId = ship.target?.targetId ?? ship.mount?.hostId ?? carrier?.id;
    if (!hostId) return visitors(fleet,id);
    return [fleet.get(hostId), ...visitors(fleet,hostId).filter(other => other!==ship)];
  }

  function checkpoint() {
    nextSave = flight.elapsed + 3;
    fleet.save();
    if (!ship.target || flight.eva) assisted = false;
  }

  function step(session,input) {
    if (assisted && (input.throttle || input.brake || input.pitch || input.yaw || input.roll ||
        input.forward || input.right || input.up)) {
      assisted = false;
      session.notice('Manual control');
    }
    const event = fleet.step(id,assisted ? { autoDock:true } : input);
    if (carrier) {
      fleet.step(carrier.id);
      const distance = Math.hypot(...flight.position.map((v,i) => v-carrier.flight.position[i]));
      if (distance>75) {
        carrier = null;
        if (session.view.view==='formation') session.setView('chase');
      }
    }
    if (event) {
      assisted = false;
      session.cut();
      session.pause();
      if (event.type==='impact') {
        session.select(event.partId);
        const hit = fleet.get(event.targetId);
        session.notice('Impact at '+event.speedMps.toFixed(2)+' m/s · '+event.partId+
          ' hit '+hit.name+' ('+event.targetPartId+'). Check Systems.',true,8500);
      } else {
        session.setView('formation');
        session.notice('Docked · '+fleet.get(event.hostId).name);
      }
      session.showContext();
    }
    if (event || flight.result || flight.elapsed>=nextSave) checkpoint();
  }

  return {
    get assisted() { return assisted; },
    assist(value) { assisted = value; },
    checkpoint, step, nearby,
  };
}
