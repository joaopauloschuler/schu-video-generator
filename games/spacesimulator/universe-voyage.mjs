import { destination } from '../../src/vidgen/data/web/modules/planet-worlds.js';
import { rememberGreeting } from './universe-sea.mjs';
import { stepAscent } from './universe-ascent.mjs';
import { catalog, nameSpecies, study } from './universe-journal.mjs';
import { sameDesign, starter, stats } from './yard-blueprint.mjs';
import { startCourse } from './yard-course.mjs';
import { missionTime } from './missions.mjs';
import { STEP, createFlight, restoreFlight, placeInOrbit, stepFlight, worldDirection } from './yard-flight.mjs';
import {
  BUILDINGS, GREEN, KIT, PLOTS, advanceGenesis, colonyReport, createGenesis, performGenesis, previewGenesis, prospects, setAccord,
} from './universe-genesis.mjs';
import { atRoom, finishAssignments, hullOf, muster, shipStatus, stepWatch, watchAction } from './universe-watch.mjs';
import { destinationName, depart, kitAboard, stepTransit } from './universe-transit.mjs';
import { beginApproach, createContact, DOCKED, receive } from './universe-signal.mjs';
import { MACHINES, createArchive, requireCouncil, requireDock, strike } from './universe-vault.mjs';
import { createVoyageStore, earthPose, restoreVoyage, resumeOrbit } from './universe-save.mjs';
import { operationKey, shipyardIssue } from './universe-operations.mjs';

export { STEP };
export { hullOf, shipStatus, canCross, crossDoor, repairTime } from './universe-watch.mjs';
export { destinationName, DESTINATIONS, course, kitAboard } from './universe-transit.mjs';
export { createVoyageStore, restoreVoyage };
export { SHIPYARD_FLIGHT, shipyardIssue } from './universe-operations.mjs';

/** Share one store with existing storage-based games. Opening the board never writes. */
export function createVoyageSession(storage,{store=createVoyageStore(storage),initial}={}) {
  store.prepare(initial,()=>createVoyage(undefined,'earth'));
  let draft,failed;
  const current=()=>draft ?? store.voyage;

  /** Synchronous writes from any adapter join this edit, including a game that catches storage errors. */
  function update(change) {
    if (draft) throw new Error('Voyage edit already in progress.');
    if (!store.voyage) throw new Error(store.reason || 'No voyage available.');
    draft=restoreVoyage(store.voyage,{strict:true});
    failed=null;
    try {
      const result=change(draft,records());
      if (result?.then) throw new Error('Finish voyage edits synchronously.');
      if (failed) throw failed;
      if (!store.save(draft)) throw new Error(store.reason);
      return store.voyage;
    } finally { draft=null; }
  }

  function adapter(beforeWrite) {
    function write(key,value) {
      function edit(v) {
        try {
          if (!operationKey(key)) throw new Error('Unknown voyage record.');
          const slots=v.operations.records;
          const previous=store.record(v,key);
          beforeWrite?.(v,key,value,previous);
          if (value===null) delete slots[key];
          else slots[key]=value;
        } catch (error) {
          failed=error;
          throw error;
        }
      }
      if (draft) edit(draft);
      else update(edit);
    }
    const target={
      getItem:key=>operationKey(key) ? store.record(current(),key) : null,
      setItem:(key,value)=>write(key,String(value)),
      removeItem:key=>write(key,null),
    };
    return ()=>target;
  }

  const records=adapter();
  return {store,storage:records,adapter,update,get voyage(){return current();}};
}

export function createVoyage(blueprint = starter('flagship'), here = 'saturn') {
  if (!destination(here)) throw new Error('Choose a starting orbit.');
  return beginVoyage(createFlight(blueprint,{ environment:'orbit' }),here);
}

function beginVoyage(flight,here) {
  const v = {
    version:1,flight,journal:[],greetings:{},genesis:createGenesis(),contact:createContact(),archive:createArchive(),
    here,transit:null,autopilot:false,
    player:atRoom(flight.blueprint.root,true),incident:null,closed:[],
    events:{ breach:false,blackout:false },upgrades:{ ember:false,mirror:false },
  };
  v.crew = muster(hullOf(v));
  return v;
}

/** Transfer the helm only in a clear orbit with the player in the command seat. */
export function helmIssue(v,here) {
  if (!v) return 'Open the voyage at the helm first.';
  const issue=localIssue(v);
  if (issue) return issue;
  if (v.flight.environment!=='orbit' || v.flight.grounded || v.flight.result || v.flight.loads.length) {
    return 'Return the ship to free orbit first.';
  }
  if (!v.player.seated) return 'Return to the helm first.';
  if (v.here!==here) return 'Fly to '+destinationName(here)+' first.';
}

function requireEarth(v) {
  const issue=helmIssue(v,'earth');
  if (issue) throw new Error(issue);
}

export function voyagePlace(v) {
  return v.transit ? 'En route to '+destinationName(v.transit.to) : destinationName(v.here)+' orbit';
}

export function explorerURL(world) {
  return 'mars-explorer.html?world='+world.id+(world.climate?'&orbit':'');
}

/** Run one relative approach. The voyage keeps its orbital frame and pays for every attempt. */
export function voyageCourse(store,id) {
  let current=store.voyage;
  if (!current) throw new Error(store.reason || 'Start a voyage in Earth orbit first.');
  requireEarth(current);
  const source=current.flight;
  const course=startCourse(source.blueprint,id,{source});
  const {flight}=course;

  function save() {
    if (current!==store.voyage) throw new Error('Voyage changed. Reopen the mission board.');
    requireEarth(current);
    if (flight.blueprint!==source.blueprint || flight.eva) throw new Error('Keep the ship and crew together during docking.');
    const {position,velocity,quaternion,omega}=source;
    const next={...current,flight:restoreFlight({
      ...flight,position,velocity,quaternion,omega,elapsed:source.elapsed+flight.elapsed,result:null,
    })};
    if (flight.result==='Docked') {
      const best=Math.min(current.kestrel?.[id] ?? Infinity,missionTime(flight));
      next.kestrel={...current.kestrel,[id]:best};
    }
    if (!store.save(next)) throw new Error(store.reason);
    current=next;
  }
  return {course,save};
}

/** Resume the exact Earth pose until departure. Arrivals start in circular orbit. */
export function earthFlight(v) {
  requireEarth(v);
  const {flight,earthPose}=restoreVoyage(v);
  if (earthPose) return resumeOrbit(flight,earthPose);
  placeInOrbit(flight);
  return flight;
}

/** Transfer a live Earth flight into the local orbital frame, retaining the campaign. */
export function voyageFromEarth(raw,previous=null) {
  const flight=restoreFlight(raw);
  if (!flight.site || flight.environment!=='orbit' || flight.eva || flight.loads.length) {
    throw new Error('Return to Earth orbit and board an undocked ship first.');
  }
  const pose=earthPose(flight);
  for (const key of ['site','grounded','altitudeGravity','gravity']) delete flight[key];
  Object.assign(flight,{ position:[0,0,0],velocity:[0,0,0],omega:[0,0,0] });
  const v=previous ? restoreVoyage(previous) : beginVoyage(flight,'earth');
  requireEarth(v);
  const changed=!sameDesign(v.flight.blueprint,flight.blueprint);
  v.flight=flight;
  v.earthPose=pose;
  if (changed) {
    v.player=atRoom(flight.blueprint.root,true);
    v.crew=muster(hullOf(v));
  }
  // A pilot may have completed an officer's repair during a Shipyard spacewalk.
  finishAssignments(v);
  return v;
}

export function glassLakeVoyage() {
  const v=createVoyage();
  const order=command=>performVoyage(v,{op:'genesis',command});
  order({op:'scan',rock:'cinder'});
  order({op:'mine',rock:'cinder',seam:0});
  performVoyage(v,{op:'depart',to:'mars'});
  performVoyage(v,{op:'skip'});
  order({op:'found'});
  return v;
}

/** The caller runs one fixed-step accumulator. No calendar time elapses just by piloting. */
export function stepVoyage(v, controls = {}) {
  if (shipyardIssue(v)) return v;
  const f = v.flight;
  const manual = !v.autopilot && v.player.seated && (!v.incident || shipStatus(v).helm);
  const input = f.eva || manual ? controls : {};
  const ascent=!v.incident && !v.transit && !f.eva && controls.ascent;
  if (ascent) stepAscent(f,ascent,controls);
  if (!ascent || ascent.pose.loan) stepFlight(f,ascent?{}:input);
  stepWatch(v);
  if (v.transit) stepTransit(v);
  return v;
}

function localIssue(v) {
  const parked=shipyardIssue(v);
  if (parked) return parked;
  if (v.transit) return 'Wait for arrival or skip the crossing.';
  if (v.flight.eva) return 'Board the ship first.';
  if (v.incident) return 'Resolve the alarm first.';
}

function local(v) {
  const issue=localIssue(v);
  if (issue) throw new Error(issue);
}

export function previewOrder(v, command) {
  try {
    local(v);
    return previewGenesis(v.genesis,v.here,command);
  } catch (error) { return { ok:false,reason:error.message }; }
}

function replenish(v) {
  local(v);
  if (v.here !== 'saturn' && !v.genesis.colonies[v.here]) throw new Error('Visit Saturn or a settled world.');
  const f = v.flight;
  const tanks = f.blueprint.parts.filter(p => f.health[p.id] && f.fuelKg[p.id] < stats(p).fuelKg);
  if (!tanks.length) throw new Error('No working tanks need fuel.');
  advanceGenesis(v.genesis,1);
  for (const p of tanks) f.fuelKg[p.id] = stats(p).fuelKg;
  return { months:1 };
}

/** Actions mutate one voyage and throw a player-facing error if unavailable. */
export function performVoyage(v, cmd) {
  const parked=shipyardIssue(v);
  if (parked) throw new Error(parked);
  switch (cmd.op) {
    case 'greeting': local(v); return rememberGreeting(v,cmd);
    case 'sighting': local(v); return catalog(v,cmd);
    case 'species': return nameSpecies(v,cmd);
    case 'study': local(v); return study(v,cmd);
    case 'genesis':
      local(v);
      return performGenesis(v.genesis,v.here,cmd.command);
    case 'tune': case 'lock': case 'hint': case 'echo': case 'reply':
      local(v);
      receive(v,cmd);
      if (cmd.op==='reply') unlockEmber(v);
      return;
    case 'approach':
      local(v);
      return beginApproach(v);
    case 'archive':
      local(v);
      requireDock(v);
      return beginApproach(v);
    case 'strike': case 'archiveHint': {
      local(v);
      const matched=strike(v,cmd);
      if (matched && v.archive.stage===2 && !v.archive.stroke) installMirror(v);
      return matched;
    }
    case 'accord':
      local(v);
      requireCouncil(v);
      return setAccord(v.genesis,cmd.accord);
    case 'homecoming':
      local(v);
      if (v.here!=='proxima' || v.genesis.accord==='none' || v.archive.stage!==MACHINES.length) {
        throw new Error('Return to Proxima b with the agreement first.');
      }
      v.archive.visited=true;
      return;
    case 'mirrorPulse': {
      local(v);
      if (!v.upgrades.mirror) throw new Error('Decipher the Mirror first.');
      if (v.autopilot || !v.player.seated || !shipStatus(v).helm) throw new Error('Switch to manual flight first.');
      const dv=worldDirection(v.flight,[0,0,-60]);
      v.flight.velocity=v.flight.velocity.map((n,i)=>n+dv[i]);
      return;
    }
    case 'refuel': return replenish(v);
    case 'depart': return depart(v,cmd.to);
    case 'skip': return stepTransit(v,true);
    case 'autopilot':
      if (!v.player.seated || v.transit || !shipStatus(v).helm) throw new Error('Manual control unavailable.');
      v.autopilot = !v.autopilot;
      return v.autopilot;
    default: return watchAction(v,cmd);
  }
}

export function unlockEmber(v) {
  if (!v.genesis.colonies.proxima) throw new Error('Establish the Proxima settlement first.');
  if (!v.contact.reply) v.contact=createContact(true);
  v.upgrades.ember = true;
}

export function installMirror(v) {
  if (v.here !== 'ember' || v.transit) throw new Error('Enter Ember orbit first.');
  v.upgrades.mirror = true;
}

const order = (title,command) => ({ panel:'genesis',title,command });
const travel = to => ({ panel:'navigation',title:'Fly to '+destinationName(to),to });

// A large settlement can consume all of the hub's food or oxygen every month.
function supplyObjective(v, mars) {
  const { rates,freePower } = colonyReport(v.genesis,'mars');
  for (const [key,building] of [['food','farm'],['oxygen','life']]) {
    if (mars.stock[key]+v.genesis.hold[key] >= KIT[key] || rates[key] > 0) continue;
    const type = freePower + BUILDINGS[building].power < 0 ? 'reactor' : building;
    const free = PLOTS.filter(p => !p.orbit && !mars.buildings.some(b => b.plot === p.id));
    const plot = free.find(p => p.bonus === type) ?? free[0];
    if (!plot) return order('Free a surface plot on Mars for '+BUILDINGS[type].name);
    const command = { op:'build',type,plot:plot.id };
    if (previewOrder(v,command).ok) return order('Build '+BUILDINGS[type].name+' on Mars',command);
  }
}

/** A suggestion, never a scripted lock. Follow actual cargo, construction and location. */
export function objective(v) {
  if (v.transit) return { panel:'navigation',title:'En route to '+destinationName(v.transit.to) };
  if (v.incident) {
    const { kind,id } = v.incident;
    const job = kind === 'breach' ? 'Patch leak' : 'Restore power';
    return { panel:'crew',title:job+' · '+hullOf(v).byId.get(id).name,id };
  }
  if (v.flight.eva) return { panel:'eva',title:'Reel in to return aboard' };
  const g = v.genesis, { mars,proxima } = g.colonies;
  if (!mars) {
    if (g.hold.ore < KIT.ore) {
      const rock = prospects(g,v.here).find(r => !r.seams || r.seams.some(s => s.remaining && s.yield.ore));
      if (!rock) return travel('saturn');
      if (!rock.seams) return order('Survey '+rock.name,{ op:'scan',rock:rock.id });
      const seam = rock.seams.findIndex(s => s.remaining && s.yield.ore);
      return order('Mine ore on '+rock.name,{ op:'mine',rock:rock.id,seam });
    }
    return v.here === 'mars' ? order('Found a colony on Mars',{ op:'found' }) : travel('mars');
  }
  if (!proxima) {
    if (kitAboard(g)) return v.here === 'proxima' ? order('Settle Proxima b',{ op:'found' }) : travel('proxima');
    if (v.here !== 'mars') return travel('mars');
    const embark = { op:'embark' };
    if (previewOrder(v,embark).ok) return order('Embark settlers for Proxima',embark);
    const supply = supplyObjective(v,mars);
    if (supply) return supply;
    const factory = { op:'build',type:'factory',plot:25 };
    if (!mars.buildings.some(b => b.type === 'factory') && previewOrder(v,factory).ok) {
      return order('Build an orbital factory',factory);
    }
    return order('Advance one year for supplies',{ op:'advance',months:12 });
  }
  if (v.upgrades.ember && g.accord==='none') {
    if (v.here !== 'ember') return travel('ember');
    if (v.contact.gate!==DOCKED) return { panel:'approach',title:'Approach the broken ring' };
    return { panel:'approach',title:v.archive.stage===MACHINES.length ?
      'Return to the council' : 'Explore the Meridian archive' };
  }
  if (v.archive.stage===MACHINES.length && g.accord!=='none' && !v.archive.visited) {
    if (v.here!=='proxima') return travel('proxima');
    return { panel:'surface',world:'proxima',title:'See the new skyline' };
  }
  if (!proxima.buildings.some(b => b.type === 'observatory')) return { ...order('Build a radio observatory on Proxima b'),world:'proxima' };
  if (!v.upgrades.ember && v.here==='proxima') return { panel:'radio',title:'Investigate the signal' };
  if (proxima.progress<GREEN && !proxima.buildings.some(b => b.type === 'climate')) {
    return { ...order('Build a climate array on Proxima b'),world:'proxima' };
  }
  if (!v.upgrades.ember) return { panel:'radio',title:'Investigate the signal' };
  return order('Manage the colonies');
}
