import { stats } from './yard-blueprint.mjs';
import { STEP, board, repair, resolveHatch, startEVA } from './yard-flight.mjs';
import { damage } from './yard-service.mjs';
import { buildHull, isolate, pressureZone, route } from './universe-hull.mjs';

const hulls = new WeakMap();
export function hullOf(v) {
  const bp = v.flight.blueprint;
  if (!hulls.has(bp)) hulls.set(bp,buildHull(bp));
  return hulls.get(bp);
}

function check(ok, message) {
  if (!ok) throw new Error(message);
}

export function atRoom(room, seated = false) {
  return { room,seated,offset:[0,0,0],velocity:[0,0,0],yaw:0,pitch:0,roll:0,ring:false };
}

export function canCross(v, from, to) {
  return !!hullOf(v).byId.get(from)?.doors.some(d => d.to === to && !v.closed.includes(d.id));
}

/** The walker supplies the offset on the other side of the shared door in room-local metres. */
export function crossDoor(v, to, offset = [0,0,0]) {
  const p = v.player;
  check(!v.flight.eva && !p.seated && !p.ring,'Return to the deck first.');
  check(canCross(v,p.room,to),'Choose an open door to the next room.');
  check(Array.isArray(offset) && offset.length === 3 && [0,1,2].every(i => Math.abs(offset[i]) <= 1 &&
    Number.isFinite(offset[i])),'Stay inside the room.');
  p.room = to;
  p.offset = [...offset];
}

const officers = [
  { id:'ana',name:'Ana Reis',role:'Engineer' },
  { id:'sol',name:'Sol Kim',role:'Navigator' },
  { id:'teo',name:'Teo Singh',role:'Medic' },
];

export function muster(hull) {
  const berths = hull.rooms.reduce((sum,r) => sum+stats(r.part).crew,0);
  return officers.slice(0,Math.max(1,berths-1)).map((person,i) => {
    const station = ['reactor','bridge','habitat'][i];
    const room = hull.rooms.find(r => r.type === station)?.id ?? hull.root;
    return {
      ...person,remote:berths < 2,room,next:null,progress:0,
      job:i === 1 ? 'helm' : 'patrol',target:i === 1 ? hull.root : room,work:0,
    };
  });
}

export function shipStatus(v) {
  const fault = v.incident;
  const vacuum = new Set(fault?.vacuum);
  const root = v.flight.blueprint.root;
  const blackout = fault?.kind === 'blackout';
  const pilots = v.crew.filter(c => c.job === 'helm' && c.room === root && !c.next);
  const pilot = pilots.find(c => c.id === 'sol') ?? pilots[0];
  return {
    vacuum,blackout,helm:!blackout && !vacuum.has(root),
    navigator:pilot?.id ?? null,
    isolated:fault?.kind === 'breach' && hullOf(v).byId.get(fault.id).doors.every(d => v.closed.includes(d.id)),
  };
}

export function startIncident(v, kind, drill = false) {
  check(!v.incident,'Resolve the current alarm first.');
  check(!v.transit && !v.flight.eva,'Run drills aboard in orbit.');
  check(kind === 'breach' || kind === 'blackout','Select a pressure or electrical drill.');
  const hull = hullOf(v);
  const types = kind === 'breach' ? ['cargo','habitat','hull','airlock'] : ['reactor','solar','battery'];
  const id = types.map(type => hull.rooms.find(r => r.type === type)).find(Boolean)?.id ?? hull.root;
  // A drill trips a real breaker or opens a test seal on the selected module.
  damage(v.flight,id,kind === 'blackout' ? 0.9 : 0.65);
  v.autopilot = true;
  v.incident = { kind,id,drill,age:0,vacuum:kind === 'breach' ? [id] : [] };
  return v.incident;
}

function spread(v) {
  const hull = hullOf(v), fault = v.incident;
  const zone = pressureZone(hull,fault.id,new Set(v.closed));
  if (zone.size === fault.vacuum.length) return;
  const next = new Set(fault.vacuum);
  for (const id of fault.vacuum) {
    for (const { to } of hull.byId.get(id).doors) if (zone.has(to)) next.add(to);
  }
  fault.vacuum = [...next];
  if (next.has(hull.root)) v.autopilot = true;
}

function seal(v) {
  const fault = v.incident;
  check(fault?.kind === 'breach','No pressure leak to isolate.');
  v.closed = [...isolate(hullOf(v),fault.id)];
  fault.vacuum = [fault.id];
  // Anyone in the doorway backs out before the doors close.
  for (const c of v.crew) {
    if (c.next && !canCross(v,c.room,c.next)) {
      c.next = null;
      c.progress = 0;
    }
  }
}

function finishRepair(v, id) {
  const replaced = !v.flight.health[id];
  v.flight.health[id] = 1;
  if (v.incident?.id === id) {
    v.incident = null;
    v.closed = [];
  }
  finishAssignments(v);
  return replaced ? 'Replaced' : 'Repaired';
}

export function finishAssignments(v) {
  for (const c of v.crew) {
    if (c.job === 'repair' && v.flight.health[c.target] === 1) {
      c.job = 'station';
      c.target = c.next ?? c.room;
      c.work = 0;
    }
  }
}

function patch(v, id) {
  const f = v.flight, p = v.player;
  if (f.eva) {
    const result = repair(f,id);
    finishRepair(v,id);
    return result;
  }
  check(!p.seated && !p.ring && p.room === id,'Visit the damaged module or approach on EVA.');
  check(f.health[id] < 1,'This module is healthy.');
  return finishRepair(v,id);
}

const jobs = ['helm','station','patrol','repair'];
function assign(v, { crew,job,id }) {
  const person = v.crew.find(c => c.id === crew), hull = hullOf(v);
  check(person && jobs.includes(job),'Choose a crew member and assignment.');
  const target = job === 'helm' ? hull.root : job === 'patrol' ? person.room : id;
  check(hull.byId.has(target),'Choose a module.');
  if (job === 'repair') check(v.flight.health[target] < 1,'Choose a damaged module.');
  Object.assign(person,{ job,target,work:0 });
  return person;
}

function crewStep(v, c) {
  const hull = hullOf(v);
  if (c.next) {
    const suited = v.incident?.vacuum.includes(c.next) || v.incident?.vacuum.includes(c.room);
    c.progress += STEP * (suited ? 0.8 : 1.6);
    if (c.progress >= 1) {
      c.room = c.next;
      c.next = null;
      c.progress = 0;
    }
    return;
  }
  if (c.job === 'patrol' && c.room === c.target) {
    c.work += STEP;
    if (c.work >= 4) {
      const i = hull.rooms.findIndex(r => r.id === c.room);
      c.target = hull.rooms[(i+1)%hull.rooms.length].id;
      c.work = 0;
    }
    return;
  }
  // After isolation the crew can operate the patch kit from the sealed door.
  const sealed = c.job === 'repair' && v.closed.length && v.incident.id === c.target;
  const doors = hull.byId.get(c.target).doors;
  const across = sealed && doors.some(d => d.to === c.room);
  if (c.room === c.target || across) {
    if (c.job === 'repair') {
      c.work += STEP;
      if (c.work >= repairTime(c)) finishRepair(v,c.target);
    }
    return;
  }
  const closed = new Set(v.closed);
  if (sealed) {
    const paths = doors.map(d => route(hull,c.room,d.to,{ closed })).filter(path => path.length);
    c.next = paths.sort((a,b) => a.length-b.length)[0]?.[1] ?? null;
  } else c.next = route(hull,c.room,c.target,{ closed })[1] ?? null;
}

export const repairTime = c => c.id === 'ana' ? 2.5 : 6;

export function stepWatch(v) {
  const fault = v.incident;
  if (fault) {
    fault.age++;
    if (fault.kind === 'breach' && fault.age % 120 === 0 && !v.closed.length) spread(v);
  }
  for (const c of v.crew) crewStep(v,c);
}

/** All these commands work without power, including a manual hatch cycle. */
export function watchAction(v, cmd) {
  const f = v.flight, p = v.player;
  switch (cmd.op) {
    case 'leave':
      check(p.seated,'Already out of the seat.');
      p.seated = false;
      v.autopilot = true;
      break;
    case 'sit':
      check(!f.eva && !p.ring && p.room === f.blueprint.root,'Return to the command module.');
      v.player = atRoom(p.room,true);
      break;
    case 'eva':
      check(!v.transit && !p.seated && !p.ring,'Leave the seat and visit a hatch in orbit.');
      check(resolveHatch(f,p.room)?.id === p.room,'Visit a working hatch first.');
      startEVA(f,p.room);
      v.player = atRoom(p.room);
      break;
    case 'board':
      board(f);
      break;
    case 'assign': return assign(v,cmd);
    case 'repair': return patch(v,cmd.id);
    case 'drill': return startIncident(v,cmd.kind,true);
    case 'isolate': seal(v); break;
    case 'open': v.closed = []; break;
    default: throw new Error('Unknown ship command.');
  }
}
