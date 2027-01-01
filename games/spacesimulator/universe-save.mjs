import { restoreGreetings } from './universe-sea.mjs';
import { tripCheckpoint } from './universe-trip.mjs';
import { restoreJournal } from './universe-journal.mjs';
import { restoreContact } from './universe-signal.mjs';
import { restoreArchive } from './universe-vault.mjs';
import { restoreFlight } from './yard-flight.mjs';
import { COURSES } from './yard-course.mjs';
import { MAX_MONTH, restoreGenesis } from './universe-genesis.mjs';
import { isolate, pressureZone } from './universe-hull.mjs';
import { canCross, hullOf, muster, repairTime } from './universe-watch.mjs';
import { destinationName, itinerary, kitAboard } from './universe-transit.mjs';
import { GLASS_LAKE, emptyOperations, legacyOperations, restoreOperations, SHIPYARD_FLIGHT } from './universe-operations.mjs';

const KEY = 'schu-space-simulator/universe';
const MAX_LENGTH = 2 * 1024 * 1024;
const MAX_COMBINED = 7 * 1024 * 1024;
const flag = x => typeof x === 'boolean';
const integer = (n, max) => Number.isSafeInteger(n) && n >= 0 && n <= max;
const bounded = (n, max) => Number.isFinite(n) && Math.abs(n) <= max;

function check(ok) {
  if (!ok) throw new Error('Invalid voyage data.');
}

function vector(a, limit) {
  check(Array.isArray(a) && a.length === 3 && [0,1,2].every(i => bounded(a[i],limit)));
  return [...a];
}

function restorePlayer(v, raw) {
  const { room,seated,yaw,pitch,roll,ring } = raw;
  const hull = hullOf(v), { eva } = v.flight;
  check(hull.byId.has(room) && flag(seated) && flag(ring));
  check([yaw,pitch,roll].every(n => bounded(n,1e9)));
  check(!seated || room === hull.root && !ring);
  check(!ring || hull.byId.get(room).type === 'ring');
  check(!eva || !seated && !ring && room === eva.hatchId);
  check(v.autopilot || seated);
  return {
    room,seated,yaw,pitch,roll,ring,
    offset:vector(raw.offset,ring ? 128 : 1),velocity:vector(raw.velocity,100),
  };
}

function restoreFault(v, raw, closed) {
  const hull = hullOf(v);
  check(Array.isArray(closed) && closed.length <= 6);
  if (!raw || raw.kind !== 'breach') check(!closed.length);
  if (raw === null) return null;
  const { id,kind,drill,age,vacuum } = raw;
  check(hull.byId.has(id) && v.flight.health[id] < 1 && flag(drill) && integer(age,1e15));
  check(kind === 'breach' || kind === 'blackout');
  check(drill || v.events[kind]);
  const doors = isolate(hull,id);
  if (closed.length) {
    check(kind === 'breach' && closed.length === doors.size && new Set(closed).size === doors.size);
    check(closed.every(key => doors.has(key)));
    v.closed = [...closed];
  }
  check(Array.isArray(vacuum) && vacuum.length <= hull.rooms.length && new Set(vacuum).size === vacuum.length);
  if (kind === 'blackout') check(!vacuum.length);
  else {
    const zone = pressureZone(hull,id,new Set(v.closed));
    check(vacuum.includes(id) && vacuum.every(room => zone.has(room)));
  }
  return { kind,id,drill,age,vacuum:[...vacuum] };
}

function restoreCrew(v, raw) {
  const hull = hullOf(v), officers = muster(hull);
  check(Array.isArray(raw) && raw.length === officers.length);
  return officers.map((person,i) => {
    const { id,room,job,target,next,progress,work } = raw[i];
    check(id === person.id && hull.byId.has(room) && hull.byId.has(target));
    check(['helm','station','patrol','repair'].includes(job));
    check(job !== 'helm' || target === hull.root);
    check(job !== 'repair' || v.flight.health[target] < 1);
    check(Number.isFinite(progress) && progress >= 0 && progress < 1);
    check(next === null ? progress === 0 : canCross(v,room,next));
    check(Number.isFinite(work) && work >= 0 && work < (job === 'repair' ? repairTime(person) : 4));
    return { ...person,room,job,target,next,progress,work };
  });
}

function restoreTransit(v, raw) {
  if (raw === null) return null;
  check(v.autopilot && !v.flight.eva && !v.incident);
  const { to,drive,navigator,start,elapsed } = raw;
  check(destinationName(to) && to !== v.here && (to !== 'ember' || v.upgrades.ember));
  if (to === 'proxima' && !v.genesis.colonies.proxima) check(v.genesis.colonies.mars && kitAboard(v.genesis));
  check(['tender','main','sail','mirror'].includes(drive) && (drive === 'mirror') === v.upgrades.mirror);
  check(navigator === null || v.crew.some(c => c.id === navigator));
  const { months,ticks } = itinerary(v.here,to,drive,navigator);
  check(raw.months === months && raw.ticks === ticks && integer(start,MAX_MONTH-months) && integer(elapsed,ticks-1));
  check(start+Math.floor(elapsed*months/ticks) === v.genesis.month);
  return { to,drive,navigator,start,months,ticks,elapsed };
}

/** Only the Earth coordinates are parked. Ship systems belong to the voyage flight. */
export function earthPose({ site,position,velocity,quaternion,omega,gravity }) {
  check(site !== undefined);
  return { site,position,velocity,quaternion,omega,...(gravity!==undefined && {gravity}) };
}

export function resumeOrbit(flight,pose) {
  return restoreFlight({ ...flight,...earthPose(pose),grounded:false });
}

/** Reconstruct bounded plain data. Optional activity records cannot invalidate the ship. */
export function restoreVoyage(raw,{strict=false}={}) {
  check(raw?.version === 1 && destinationName(raw.here) && flag(raw.autopilot));
  const flight = restoreFlight(raw.flight), genesis = restoreGenesis(raw.genesis);
  check(flight.environment === 'orbit' && !flight.site && !flight.loads.length);
  const { breach,blackout } = raw.events, { ember,mirror } = raw.upgrades;
  check([breach,blackout,ember,mirror].every(flag));
  check(!blackout || breach);
  check(!breach || genesis.colonies.mars);
  check(!genesis.colonies.proxima || breach);
  check(raw.here !== 'proxima' || breach && (genesis.colonies.proxima || kitAboard(genesis)));
  check(!ember || genesis.colonies.proxima);
  check(ember || !mirror && raw.here !== 'ember');
  const v = {
    version:1,flight,genesis,here:raw.here,autopilot:raw.autopilot,
    events:{ breach,blackout },upgrades:{ ember,mirror },closed:[],
  };
  v.greetings = restoreGreetings(raw.greetings,genesis);
  v.journal = restoreJournal(raw.journal,genesis.month);
  v.contact = restoreContact(raw.contact,v);
  v.archive = restoreArchive(raw.archive,v);
  v.player = restorePlayer(v,raw.player);
  v.incident = restoreFault(v,raw.incident,raw.closed);
  v.crew = restoreCrew(v,raw.crew);
  v.transit = restoreTransit(v,raw.transit);
  if (raw.fleetId!==undefined) {
    check(typeof raw.fleetId==='string' && /^[\w-]{1,64}$/.test(raw.fleetId));
    v.fleetId=raw.fleetId;
  }
  if (raw.kestrel!==undefined) {
    check(raw.kestrel && typeof raw.kestrel==='object' && !Array.isArray(raw.kestrel));
    v.kestrel={};
    for (const [id,time] of Object.entries(raw.kestrel)) {
      check(COURSES.some(course=>course.id===id) && bounded(time,1e12) && time>0);
      v.kestrel[id]=time;
    }
  }
  if (raw.earthPose!==undefined) {
    check(v.here==='earth' && !v.transit);
    v.earthPose = earthPose(resumeOrbit(flight,raw.earthPose));
  }
  if (raw.operations!==undefined) {
    v.operations=restoreOperations(raw.operations,strict);
    // A damaged reservation must never release a second, flyable copy at the helm.
    if (raw.operations?.active?.kind==='shipyard' || raw.operations?.records?.[SHIPYARD_FLIGHT]!==undefined) {
      check(v.operations.records[SHIPYARD_FLIGHT] && v.here==='earth' && !v.transit && !v.incident &&
        !v.flight.eva && v.player.seated);
    }
  }
  if (raw.trip!==undefined) {
    v.trip=tripCheckpoint(raw.trip);
    if (strict) check(raw.trip===null || v.trip);
  }
  return v;
}

function lakeVoyage(raw) {
  const v=restoreVoyage(raw);
  check(v.here==='mars' && v.genesis.colonies.mars && !v.transit && !v.incident && !v.flight.eva);
  v.trip??=null;
  return v;
}

// Preserve the current campaign and merge only sightings and signals that fit its calendar.
function parkLake(v,lake) {
  if (lake.trip && !v.trip) v.trip=lake.trip;
  const mars=v.genesis.colonies.mars;
  if (!mars) return;
  const signal=lake.greetings.mars;
  if (!v.greetings.mars && signal && signal.month>=mars.founded && signal.month<=v.genesis.month) {
    v.greetings.mars=signal;
  }
  for (const entry of lake.journal) {
    if (!entry.lineage.startsWith('mars-') || entry.photos[0].month<mars.founded ||
        entry.photos.at(-1).month>v.genesis.month || v.journal.some(item=>
          item.lineage===entry.lineage || item.name.toLowerCase()===entry.name.toLowerCase())) continue;
    try { v.journal=restoreJournal([...v.journal,entry],v.genesis.month); }
    catch { break; } // Keep the existing album if it has reached its species limit.
  }
}

/** Guard the last observed contents, including a deliberate replacement after a failed restore. */
export function createVoyageStore(storage = () => globalThis.localStorage) {
  let voyage = null, previous = null, saved = false, invalid = false, reason = '';
  let readable=false, legacy=null, fresh=false;
  try {
    previous = storage().getItem(KEY);
    readable=true;
    if (previous !== null) {
      invalid = true;
      check(previous.length <= MAX_COMBINED);
      const data=JSON.parse(previous);
      check(previous.length<=MAX_LENGTH || data?.operations!==undefined);
      voyage = restoreVoyage(data);
      saved = true;
      invalid = false;
    }
  } catch {
    reason = !invalid ? 'Local storage unavailable.' :
      'Could not read this voyage. Start a new voyage to replace it.';
  }

  // Adopting an old save is read-only until the first explicit checkpoint. The
  // presence of operations (even empty) retires all legacy keys for this voyage.
  function prepare(initial,fallback) {
    if (invalid || !readable || voyage?.operations) return;
    let lake;
    try {
      const target=storage();
      legacy=legacyOperations(target);
      const text=target.getItem(KEY+'/glass-lake');
      if (text && text.length<=MAX_LENGTH) {
        try { lake=lakeVoyage(JSON.parse(text)); } catch { /* Ignore only the damaged trip. */ }
      }
      legacy.observed.set(KEY+'/glass-lake',text);
    } catch {
      readable=saved=false;
      voyage=null;
      reason='Unable to read saved activities. Reload to resume.';
      return;
    }
    fresh=!voyage && !initial && !lake;
    voyage??=initial ? initial() : lake ?? fallback();
    voyage.operations=legacy.operations;
    if (lake && lake!==voyage) parkLake(voyage,lake);
    if (lake===voyage && lake.trip) voyage.operations.active={...GLASS_LAKE};
  }

  function record(v,id) {
    if (!v?.operations) return null;
    const {records}=v.operations;
    legacy?.read(id,records);
    return records[id] ?? null;
  }

  function conflict(target,replace=false) {
    if (!replace && legacy?.changed(target) || target.getItem(KEY)!==previous) {
      return 'Voyage changed in another tab. Reload to resume.';
    }
  }

  /** Check a paused flight or a pending offer without writing or adopting a different snapshot. */
  function issue() {
    if (!readable || invalid) return reason;
    try { return conflict(storage()); }
    catch { return 'Local storage unavailable.'; }
  }

  function save(v, { replace = false } = {}) {
    saved = false;
    if (!readable || invalid && !replace) return false;
    if (legacy?.overflow && !replace) {
      reason='Saved activities exceed the voyage limit. No changes saved.';
      return false;
    }
    try {
      const target = storage();
      const next=restoreVoyage(v,{strict:true});
      if (replace) {
        next.operations=emptyOperations();
        delete next.trip;
      } else if (voyage?.operations && !next.operations) {
        next.operations=restoreOperations(voyage.operations,true);
        if (next.trip===undefined && voyage.trip) next.trip=tripCheckpoint(voyage.trip);
      }
      const text = JSON.stringify(next);
      check(text.length <= (next.operations ? MAX_COMBINED : MAX_LENGTH));
      const issue=conflict(target,replace);
      if (issue) {
        reason=issue;
        return false;
      }
      if (text !== previous) target.setItem(KEY,text);
      previous = text;
      fresh=false;
      legacy=null;
      if (next.operations) v.operations=next.operations;
      if (replace) delete v.trip;
      else if (v.trip===undefined && next.trip) v.trip=next.trip;
      voyage = v;
      reason = '';
      invalid = false;
      saved = true;
    } catch { reason = 'Unable to save this voyage locally.'; }
    return saved;
  }

  return {
    save,prepare,record,issue,
    get voyage() { return voyage; },
    get saved() { return saved; },
    get fresh() { return fresh; },
    get invalid() { return invalid; },
    get reason() { return reason; },
  };
}
