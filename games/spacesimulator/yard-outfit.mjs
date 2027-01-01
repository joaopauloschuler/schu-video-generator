import { stats } from './yard-blueprint.mjs';
import { destinations } from './yard-convoy.mjs';
import { portDirection } from './yard-approach.mjs';
import { button, node, number } from './yard-ui.mjs';
import { ask } from './yard-shelf.mjs';

const working = (ship,type) => ship.flight.blueprint.parts.filter(p => p.type===type && ship.flight.health[p.id]);

function freeBays(fleet,host) {
  const used = new Set(fleet.children(host.id).map(s => s.mount.partId));
  return working(host,'cargo').filter(p => !used.has(p.id));
}

function choice(id,text,options) {
  const list = node('select');
  list.id = id;
  list.setAttribute('aria-label',text);
  list.append(...options);
  return list;
}

function ports(fleet,id) {
  return fleet.ports(id).map(p => new Option(p.id+' · '+portDirection(p),p.id));
}

function approach(fleet,ship,panel,action,fly) {
  const destinationsList = destinations(fleet,ship);
  if (!destinationsList.length) {
    const hint = !fleet.ports(ship.id).length ? 'Fit or repair a docking port to approach another vessel.' :
      fleet.children(ship.id).some(s => s.mount.kind==='dock') ? 'Release visitors before starting an approach.' :
      'Commission another orbital vessel with a working port to dock.';
    panel.append(node('p',hint));
    return;
  }
  const target = choice('dockTarget','Docking target',destinationsList.map(s => new Option(s.name,s.id)));
  const own = choice('dockPort','Your port',ports(fleet,ship.id));
  const socket = choice('dockSocket','Target port',ports(fleet,target.value));
  target.onchange = () => socket.replaceChildren(...ports(fleet,target.value));
  const line = node('div','','fleet-line');
  line.append(own,'→',socket);
  const start = action('approach','Approach at 12 m',() => {
    const pair = { portId:own.value, targetPortId:socket.value };
    fly(fleet.rendezvous(ship.id,target.value,pair));
  },'focus');
  panel.append(node('h3','Rendezvous'),target,line,start);
}

function cargo(fleet,ship,panel,action,refresh,yard) {
  const bays = freeBays(fleet,ship);
  if (!bays.length) return;
  const capacity = Math.max(...bays.map(p => stats(p).payloadKg*ship.flight.health[p.id]));
  const designs = [yard.bp,...yard.library.list];
  const source = choice('stowDesign','Design to stow',designs.map((bp,i) =>
    new Option((i ? 'Library' : 'Draft')+' · '+bp.name,i)));
  const stow = action('stow','Build & stow · 1 month',() => {
    const child = fleet.stow(ship.id,designs[source.selectedIndex]);
    refresh(ship,'Stowed '+child.name);
  },'box');
  panel.append(node('h3','Cargo bay · '+number(Math.floor(capacity))+' kg'),source,stow);
}

/** One set of operations serves both the roster and the flight panel. */
export function outfit(panel,ship,{ fleet,yard,action,fly,refresh }) {
  const { mount,id,flight } = ship;
  if (flight.eva || flight.environment!=='orbit') {
    panel.append(node('p',flight.eva ? 'Board to use orbital services.' : 'Docking and refits require orbit.'));
    return;
  }
  const host = mount ? fleet.get(mount.hostId) : ship;
  function release(child) {
    const carrier = child.mount.kind==='cargo' ? fleet.get(child.mount.hostId) : null;
    fly(fleet.release(child.id),carrier);
  }
  if (mount) {
    const cargo = mount.kind==='cargo';
    panel.append(node('h3',cargo ? 'Stowed aboard' : 'Docked to'),node('strong',host.name));
    if (host.mount || host.flight.eva) {
      panel.append(node('p',host.mount ? 'Undock the carrier before launch.' : 'Board the host vessel first.'));
    } else {
      const launch = action('release',cargo ? 'Launch craft' : 'Undock',() => release(ship),'up');
      launch.className = 'primary';
      panel.append(launch);
    }
    panel.append(action('flyHost','Take control of host',() => fly(host)));
    if (cargo || host.flight.eva) return;
  }
  if (working(host,'arm').length) {
    panel.append(action('service','Repair & refuel · 1 month',() => {
      fleet.service(id);
      refresh(ship,'Serviced · tanks and battery full');
    },'tools'));
  }
  if (mount) {
    if (freeBays(fleet,host).length) {
      panel.append(action('stowVisitor','Stow in bay',() => {
        fleet.stow(host.id,id);
        fly(host);
      },'box'));
    }
    const weld = action('weld','Weld to host',async () => {
      const message = 'Permanently add all '+flight.blueprint.parts.length+' blocks of “'+ship.name+
        '” to “'+host.name+'”. You will lose the separate vessel.';
      if (await ask('Weld these ships?',message,'Weld')) fly(fleet.join(id));
    },'plus');
    weld.className = 'warn';
    panel.append(weld);
    return;
  }
  if (ship.target) {
    panel.append(action('cancelApproach','End approach',() => refresh(fleet.cancel(id))));
    return;
  }
  for (const child of fleet.children(id)) {
    const cargo = child.mount.kind==='cargo';
    const launch = action('',cargo ? 'Launch craft' : 'Inspect visitor',() =>
      cargo ? release(child) : fly(child),cargo ? 'up' : 'eye');
    launch.dataset.mount = child.id;
    if (cargo) launch.className = 'primary';
    panel.append(node('h3',cargo ? 'Stowed craft' : 'Docked visitor'),node('strong',child.name),launch);
  }
  approach(fleet,ship,panel,action,fly);
  cargo(fleet,ship,panel,action,refresh,yard);
}
