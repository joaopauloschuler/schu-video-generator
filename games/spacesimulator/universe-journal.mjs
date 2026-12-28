import { clamp, rng } from '../../src/vidgen/data/web/modules/music-time.js';
import { check, integer, plainName } from './universe-industry.mjs';

export const THUMB_LIMIT=12000;
const SPECIES_LIMIT=16, PHOTO_LIMIT=5;
export const PIGMENTS=['Coral','Amethyst','Gold','Turquoise','Rose','Ice'];

export const PIGMENT_COLORS=[0xff8447,0xac63ff,0xffcc35,0x21efdf,0xff457d,0x84ceff];

/** A common inherited pattern. Climate pressure is a signed fraction supplied by the habitat. */
export function evolution(lineage,month,pressure=0) {
  let seed=17;
  for (const letter of lineage) seed=(Math.imul(31,seed)+letter.codePointAt(0))>>>0;
  const r=rng(seed);
  const century=Math.floor(month/1200);
  const shift=clamp(pressure,-1,1);
  // Independent, slow cycles in marking count and span keep distant descendants distinct.
  const bands=10+Math.round(3*Math.sin(century*(.28+r()*.4))+2*shift+3*(r()-.5));
  const span=100+Math.round(17*Math.sin(century*(.22+r()*.29))+14*shift+8*(r()-.5));
  const pigment=(Math.floor(century*(.32+r()*.16))+Math.round(shift*2)+PIGMENTS.length)%PIGMENTS.length;
  return {bands,span,pigment};
}

function observation(raw,minMonth,month) {
  const {thumb,range,pressure}=raw;
  check(typeof thumb==='string' && thumb.length<=THUMB_LIMIT &&
    /^data:image\/jpeg;base64,\/9j\/[A-Za-z0-9+/]+=*$/u.test(thumb),'Invalid field photo.');
  check(integer(raw.month,minMonth,month) && integer(range,0,100000));
  check(Number.isFinite(pressure) && Math.abs(pressure)<=1);
  const stage=plainName(raw.stage), behavior=plainName(raw.behavior), location=plainName(raw.location);
  return {stage,behavior,location,month:raw.month,range,pressure,thumb};
}

function lineageId(key) {
  check(typeof key==='string' && /^[a-z0-9-]{1,48}$/.test(key),'Unknown lineage.');
  return key;
}

/** Voyage v1 predates expeditions. Keep the original sighting and a small album per lineage. */
export function restoreJournal(raw=[],month) {
  check(Array.isArray(raw) && raw.length<=SPECIES_LIMIT);
  const ids=new Set();
  return raw.map(entry=>{
    const {lineage,studied,photos}=entry;
    check(!ids.has(lineageId(lineage)) && typeof studied==='boolean');
    ids.add(lineage);
    check(Array.isArray(photos) && integer(photos.length,studied?2:1,PHOTO_LIMIT));
    const album=photos.map((photo,i)=>observation(photo,i?photos[i-1].month:0,month));
    if (studied) check(album.some(photo=>comparison(entry,album[0],photo)?.distinct));
    return {lineage,name:plainName(entry.name),kind:plainName(entry.kind),studied,photos:album};
  });
}

export const discovery=(v,lineage)=>v.journal.find(item=>item.lineage===lineage);
export const traits=(entry,photo)=>evolution(entry.lineage,photo.month,photo.pressure);

export function comparison(entry,a,b) {
  if (!a || !b || a===b) return null;
  const first=traits(entry,a),last=traits(entry,b);
  const changes=Object.keys(first).filter(key=>first[key]!==last[key]);
  return {
    first,last,changes,months:b.month-a.month,
    distinct:a.stage!==b.stage || a.behavior!==b.behavior || !!changes.length,
  };
}

function nameTaken(v,label,entry) {
  return v.journal.some(other=>other!==entry && other.name.toLowerCase()===label.toLowerCase());
}

/** Validate before changing the voyage. Repeated frames never evict the original or last contrast. */
export function catalog(v,{lineage,kind,photo}) {
  const sighting=observation({...photo,month:v.genesis.month},0,v.genesis.month);
  const entry=discovery(v,lineage);
  if (!entry) {
    check(v.journal.length<SPECIES_LIMIT,'Journal full. Download the photo to keep it.');
    kind=plainName(kind);
    let name=kind;
    for (let i=2;nameTaken(v,name);i++) {
      const suffix=' '+i;
      name=kind.slice(0,64-suffix.length).trimEnd()+suffix;
    }
    const record={lineage:lineageId(lineage),name,kind,studied:false,photos:[sighting]};
    v.journal.unshift(record);
    return;
  }
  const photos=entry.photos;
  photos.push(sighting);
  if (photos.length>PHOTO_LIMIT) {
    const contrast=photos.findLast(p=>comparison(entry,photos[0],p)?.distinct);
    photos.splice(contrast===photos[1]?2:1,1);
  }
  v.journal.splice(v.journal.indexOf(entry),1);
  v.journal.unshift(entry);
}

export function study(v,{lineage,a,b,settlement}) {
  const {player:p,flight:f}=v;
  const fieldLab=settlement===v.here && v.genesis.colonies[settlement];
  check(fieldLab || p.room===f.blueprint.root || f.blueprint.parts.some(part=>part.id===p.room && part.type==='science'),
    'Take the photos to the bridge or a science lab.');
  const entry=discovery(v,lineage);
  check(entry && !entry.studied,'Select an unstudied lineage.');
  const {photos}=entry;
  check(integer(a,0,b-1) && integer(b,1,photos.length-1) && comparison(entry,photos[a],photos[b]).distinct,
    'Compare different life stages, behaviors or traits.');
  entry.studied=true;
}

export function nameSpecies(v,{lineage,name}) {
  const entry=discovery(v,lineage);
  check(entry,'Photograph this species first.');
  const label=plainName(name);
  check(!nameTaken(v,label,entry),'Another species has that name.');
  entry.name=label;
}
