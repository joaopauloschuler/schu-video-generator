import { integer } from './universe-industry.mjs';

export const CHANNEL = 54;
export const GLYPHS = Object.freeze([null,'Seed','Mirror','Crown']);
export const GLYPH_PATHS=Object.freeze([
  '', 'M16 2L27 16 16 30 5 16Z M16 13V19',
  'M12 4L2 16 12 28Z M20 4L30 16 20 28Z',
  'M3 8L10 16 16 3 22 16 29 8 24 25H8Z M11 29H21',
]);
export const CALLS = [
  { call:[1,2,3], gap:1 },
  { call:[1,2,3,2], gap:1, reverse:true },
  { call:[2,3,1,2,3], gap:2, reverse:true },
];
export const SHUTTERS = 3;
export const DOCKED = SHUTTERS+1;

export function response(round) {
  const {call,reverse}=CALLS[round];
  return reverse ? [...call].reverse() : [...call];
}

export const RHYTHM=Object.freeze(CALLS.map(({gap},i)=>response(i)[gap]));

export function pulse(time) {
  const phase=time%6;
  if (phase>=4.5) return 0;
  const count=RHYTHM[Math.floor(phase/1.5)];
  return Math.sin(Math.PI*count*(phase%1.5)/1.5)**6;
}

export function createContact(known=false) {
  return known
    ? {channel:CHANNEL,locked:true,round:CALLS.length,hints:0,reply:'veil',gate:0}
    : {channel:12,locked:false,round:0,hints:0,reply:null,gate:0};
}

/** Old voyages could already know Ember. Keep their coordinates and assume no map was shared. */
export function restoreContact(raw,v) {
  if (raw===undefined) return createContact(v.upgrades.ember);
  const {channel,locked,round,hints,reply,gate}=raw;
  if (!integer(channel,0,80) || typeof locked!=='boolean' || !integer(round,0,CALLS.length) ||
      !integer(hints,0,2) || ![null,'open','veil'].includes(reply) || !integer(gate,0,DOCKED) ||
      (locked ? channel!==CHANNEL : round>0) || (round===CALLS.length && hints!==0) ||
      (!v.genesis.colonies.proxima && (locked || hints || channel!==12)) ||
      (!!reply!==v.upgrades.ember) || (reply ? round!==CALLS.length : gate>0)) {
    throw new Error('Invalid contact data.');
  }
  return {channel,locked,round,hints,reply,gate};
}

export const listening = v => !!v.genesis.colonies.proxima?.buildings.some(b=>b.type==='observatory');
export const coherence = channel => 1/(1+((CHANNEL-channel)/5)**2);

function check(ok,message='That transmission has already passed.') {
  if (!ok) throw new Error(message);
}

/** The same Proxima array can be operated from the surface, bridge or lab. */
export function receive(v,{op,channel,glyph,reply}) {
  check(listening(v),'Build a radio observatory on Proxima b.');
  const c=v.contact;
  check(!c.reply);
  if (op==='tune') {
    check(!c.locked && integer(channel,0,80),'Tune within the receiver band.');
    c.channel=channel;
    return;
  }
  if (op==='reply') {
    check(c.round===CALLS.length && ['open','veil'].includes(reply),'Complete the echo first.');
    c.reply=reply;
    return;
  }
  check(c.round<CALLS.length);
  if (op==='lock') {
    check(!c.locked);
    if (Math.abs(c.channel-CHANNEL)<=1) {
      Object.assign(c,{locked:true,channel:CHANNEL,hints:0});
      return;
    }
  } else if (op==='echo') {
    check(c.locked && integer(glyph,1,3),'Lock on to the carrier and choose a pulse.');
    if (response(c.round)[CALLS[c.round].gap]===glyph) {
      c.round++;
      c.hints=0;
      return;
    }
  } else check(op==='hint');
  c.hints=Math.min(2,c.hints+1);
}

export function beginApproach(v) {
  check(v.here==='ember' && v.upgrades.ember,'Fly to Ember first.');
  v.autopilot=true;
  // Magnetic rails catch the hull, including ships with no powered drives.
  Object.assign(v.flight,{velocity:[0,0,0],omega:[0,0,0],quaternion:[0,0,0,1]});
}
