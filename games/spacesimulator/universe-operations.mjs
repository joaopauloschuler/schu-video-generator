import { destination, WORLDS } from '../../src/vidgen/data/web/modules/planet-worlds.js';
import { cities } from '../../src/vidgen/data/web/modules/planet-civilization-data.js';
import { destinationName, integer, known } from './universe-industry.mjs';
import { MISSIONS } from './missions.mjs';
import { ROUTE, expedition } from './expedition.mjs';
import { odyssey } from './odyssey.mjs';
import { marsJourney } from './mars.mjs';
import { europaJourney } from './europa.mjs';
import { titanAtlas, titanExploration, titanJourney } from './titan.mjs';
import { proximaJourney } from './proxima.mjs';
import { validName } from './mars-explorer-atlas.mjs';
import { createFleet } from './yard-fleet.mjs';
import { readCheckpoint } from './yard-checkpoint.mjs';
import { trialNames } from './yard-expedition.mjs';
import { COURSES } from './yard-course.mjs';

const PREFIX='schu-space-simulator/';
export const GLASS_LAKE=Object.freeze({kind:'glass-lake',id:'glass-lake',here:'mars'});
export const SHIPYARD_FLIGHT=PREFIX+'shipyard-flight';
const FLEET=PREFIX+'shipyard-fleet', DISCOVERIES='schu.explorer.discoveries.v1';
export const journeys=Object.freeze({odyssey,mars:marsJourney,europa:europaJourney,titan:titanJourney,titanFree:titanExploration,proxima:proximaJourney});

/** The site flight owns the actual ship until Shipyard checks it back in. */
export function shipyardIssue(v) {
  if (v.operations?.records?.[SHIPYARD_FLIGHT]) return 'Resume the ship in Shipyard and return it to orbit first.';
}
const slots=new Map([
  ...Object.entries(journeys).map(([id,open])=>[PREFIX+(id==='titanFree'?'titan-free':id),open]),
  [PREFIX+'expedition',expedition],[FLEET,createFleet],
]);
const scores=new Set(MISSIONS.map(({id})=>PREFIX+'v1/'+id));
const ATLAS=PREFIX+'titan-atlas';
const LIMIT=512, MAX_TOTAL=4*1024*1024;
const plain=x=>x && typeof x==='object' && !Array.isArray(x);
const bounded=(n,max)=>Number.isFinite(n) && Math.abs(n)<=max;
const best=n=>n>0 && bounded(n,1e12);
const address=id=>typeof id==='string' && destination(id)?.systemSeed!=null;
const route=id=>({earth:'alpine',moon:'hadley',mars:'marineris'}[id] ?? 'frontier');

function circuit(world,id) {
  if (id.startsWith('town-')) {
    const [lat,lon]=id.slice(5).split(',').map(Number);
    return bounded(lat,90) && bounded(lon,180) && id==='town-'+lat+','+lon;
  }
  if (id.startsWith(route(world)+'-')) return /^\d{1,6}$/.test(id.slice(route(world).length+1));
  if (world==='earth') return id==='prairie' || cities.some(city=>city.id===id);
  return world==='moon' && id==='crisium' || id.startsWith(world+'-') && /^[a-z]{3,16}$/.test(id.slice(world.length+1));
}

function explorerKey(key) {
  const match=/^schu\.([a-z0-9-]+)-explorer\.(.+)$/.exec(key);
  if (!match) return;
  const [,world,slot]=match;
  const base=destination(world);
  if (!base) return;
  if (!base.surface) return slot==='glide.v1' ? 'glide' : undefined;
  if (slot.startsWith('lap.') && circuit(world,slot.slice(4))) return 'lap';
  if (slot==='motorway.'+route(world)+'.v1') return 'motorway';
  if (['journey.v1','settlements.v1','expedition.v1','clock.v1'].includes(slot)) return slot.split('.')[0];
}

function pose(p) {
  const unit=a=>Array.isArray(a) && a.length===3 && a.every(Number.isFinite) && Math.abs(Math.hypot(...a)-1)<1e-8;
  return unit(p?.up) && unit(p.forward) && Math.abs(p.up.reduce((dot,n,i)=>dot+n*p.forward[i],0))<1e-8;
}

export function validGlide(s) {
  return pose(s) && pose(s.platform) && bounded(s.site?.lat,90) && bounded(s.site.lon,180) &&
    typeof s.assist==='boolean' && typeof s.recovering==='boolean' &&
    ['descent','glide','ascent','docked'].includes(s.mode) && bounded(s.progress,1) && s.progress>=0 &&
    [1,20,500,5000].includes(s.rate) && bounded(s.speed,500) && s.speed>=0 &&
    bounded(s.climbMS,500) && bounded(s.bank,2) && bounded(s.depth,10) &&
    (s.mode!=='ascent' || bounded(s.exitDepth,10)) && bounded(s.sampleWh,4) && s.sampleWh>=0 &&
    bounded(s.travel,1e18) && bounded(s.elapsed,1e12) && s.elapsed>=0 && bounded(s.windAngle,1e12);
}

// Explorer rebuilds the road, terrain, aircraft and race from these records on arrival.
function explorerRecord(slot,data) {
  if (slot==='lap') return best(data);
  if (slot==='glide') return validGlide(data);
  if (slot==='clock') return [data.seconds,data.solarSeconds,data.rate].every(Number.isFinite);
  if (slot==='settlements') return Array.isArray(data) && data.length<=24 &&
    data.every(t=>validName(t?.name) && bounded(t.lat,90) && bounded(t.lon,180) &&
      bounded(t.heading,360) && t.heading>=0 && integer(t.level,1,3));
  const {site,lander,rover,motorway,journey,clock}=data;
  if (!pose(lander) || typeof site?.id!=='string' || site.id.length>100 ||
      !bounded(site.lat,90) || !bounded(site.lon,180)) return false;
  if (rover!==null && (!pose(rover) || !bounded(rover.odometer,Number.MAX_SAFE_INTEGER) ||
      rover.odometer<0 || !bounded(rover.travel,rover.odometer+.001))) return false;
  if (slot==='expedition') return !journey && !motorway;
  if (!rover) return false;
  if (slot==='motorway') return !journey && Number.isFinite(motorway?.s) && [1,-1].includes(motorway.direction);
  return !motorway && Array.isArray(journey?.path) && integer(journey.index,0,journey.path.length-1) &&
    journey.path.every(id=>typeof id==='string') && plain(journey.trip) &&
    [clock?.seconds,clock?.solarSeconds,clock?.rate].every(Number.isFinite);
}

/** Keep the original key and text so existing validators and their stale-write checks still apply. */
function validRecord(key,text) {
  if (typeof text!=='string' || key.length>160 ||
      text.length>(key===FLEET?3*1024*1024:key===SHIPYARD_FLIGHT?1024*1024:128*1024)) return false;
  try {
    const storage=()=>({getItem:name=>name===key?text:null});
    if (slots.has(key)) return slots.get(key)(storage).saved;
    if (key===ATLAS) {
      const atlas=titanAtlas(storage);
      return !!atlas.survey && atlas.saved;
    }
    if (key===SHIPYARD_FLIGHT) return !!readCheckpoint(text);
    const data=JSON.parse(text);
    if (scores.has(key)) return best(data);
    if (key===DISCOVERIES) return Array.isArray(data.recent) && data.recent.length<=16 && data.recent.every(address) &&
      Array.isArray(data.names) && data.names.length<=512 &&
      data.names.every(pair=>Array.isArray(pair) && pair.length===2 && address(pair[0]) && validName(pair[1]));
    const slot=explorerKey(key);
    return slot && explorerRecord(slot,data);
  } catch { return false; }
}

// Checkpoints are immutable strings. Rebuilding an unchanged fleet and generating
// distant planets on every autosave would interrupt the simulation.
const checked=new WeakMap();

export function operationKey(key) {
  return typeof key==='string' && key.length<=160 && (slots.has(key) || scores.has(key) ||
    key===SHIPYARD_FLIGHT || key===ATLAS || key===DISCOVERIES || !!explorerKey(key));
}

function activity({kind,id,here,stage,elapsed}) {
  if (!destinationName(here) || typeof id!=='string' || !/^[\w-]{1,64}$/.test(id)) return;
  if (stage!==undefined && (typeof stage!=='string' || !/^[\w -]{1,64}$/.test(stage))) return;
  if (elapsed!==undefined && (!bounded(elapsed,1e12) || elapsed<0)) return;
  const valid=kind==='mission' && scores.has(PREFIX+'v1/'+id) ||
    kind==='campaign' && known(journeys,id) ||
    kind==='expedition' && ROUTE.some(leg=>leg.ids.includes(id)) ||
    kind==='trial' && known(trialNames,id) ||
    kind==='kestrel' && COURSES.some(course=>course.id===id) ||
    kind==='shipyard' || kind==='explorer' && id===here && destination(id) ||
    kind==='glass-lake' && here==='mars' && id==='glass-lake';
  if (valid) return {kind,id,here,...(stage!==undefined && {stage}),...(elapsed!==undefined && {elapsed})};
}

export function emptyOperations() {
  return {records:{},active:null,progress:{}};
}

/** Ignore a damaged optional slot on load. Refuse an invalid edit before replacing good data. */
export function restoreOperations(raw,strict=false) {
  const result=emptyOperations();
  function accept(ok) {
    if (!ok && strict) throw new Error('Invalid voyage activity or storage limit reached.');
    return ok;
  }
  if (!accept(plain(raw))) return result;
  if (raw.active!=null) {
    const active=activity(raw.active);
    if (accept(active)) result.active=active;
  }
  if (raw.progress!=null && accept(plain(raw.progress))) {
    for (const [id,entry] of Object.entries(raw.progress)) {
      if (accept((known(journeys,id) || scores.has(PREFIX+'v1/'+id) || id==='expedition' ||
          known(trialNames,id) || COURSES.some(course=>id==='yard-'+course.id)) &&
          integer(entry?.attempts,0,1e9) && integer(entry.completed,0,entry.attempts))) {
        result.progress[id]={attempts:entry.attempts,completed:entry.completed};
      }
    }
  }
  if (!accept(plain(raw.records))) return result;
  let count=0,total=0;
  const previous=checked.get(raw.records);
  for (const [key,text] of Object.entries(raw.records)) {
    const unchanged=previous && Object.hasOwn(previous,key) && previous[key]===text;
    if (!accept(count<LIMIT && (unchanged || validRecord(key,text)) && total+text.length<=MAX_TOTAL)) continue;
    result.records[key]=text;
    total+=text.length;
    count++;
  }
  checked.set(result.records,{...result.records});
  return result;
}

/** Enumerate real Storage to include seeded worlds, settlement circuits and regional drives. */
export function legacyOperations(target) {
  const keys=new Set([...slots.keys(),...scores,ATLAS,DISCOVERIES,SHIPYARD_FLIGHT]);
  if (typeof target.key==='function') {
    for (let i=0;i<target.length;i++) {
      const key=target.key(i);
      if (operationKey(key)) keys.add(key);
    }
  } else {
    // A minimal getItem/setItem adapter may not expose a key index.
    for (const {id} of WORLDS) {
      for (const suffix of ['settlements','journey','expedition','motorway.'+route(id)]) {
        keys.add('schu.'+id+'-explorer.'+suffix+'.v1');
      }
    }
  }
  const observed=new Map(),operations=emptyOperations();
  let count=0,total=0,overflow=false;
  function adopt(key,slots) {
    const text=target.getItem(key);
    observed.set(key,text);
    if (!validRecord(key,text)) return;
    if (count>=LIMIT || total+text.length>MAX_TOTAL) {
      overflow=true;
      return;
    }
    operations.records[key]=slots[key]=text;
    count++;
    total+=text.length;
  }
  for (const key of keys) adopt(key,operations.records);
  checked.set(operations.records,{...operations.records});
  function read(key,slots) {
    if (typeof target.key!=='function' && !observed.has(key)) adopt(key,slots);
  }
  function changed(current) {
    // A different tab can discover a world or set its first lap after enumeration.
    if (typeof current.key==='function') {
      for (let i=0;i<current.length;i++) {
        const key=current.key(i);
        if (!observed.has(key) && operationKey(key)) return true;
      }
    }
    for (const [key,text] of observed) if (current.getItem(key)!==text) return true;
    return false;
  }
  return {operations,observed,read,changed,get overflow(){return overflow;}};
}
