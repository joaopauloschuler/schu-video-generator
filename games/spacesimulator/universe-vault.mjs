import { DOCKED, GLYPHS, RHYTHM } from './universe-signal.mjs';
import { integer } from './universe-industry.mjs';
import { look } from './universe-walk.mjs';

export const MACHINES=[
  {
    name:'Seed',side:'West',x:-12,z:0,yaw:Math.PI/2,
    faces:RHYTHM, heights:[0,0,0], order:[0,1,2],
    prompt:'Echo the three seals on the drums.',
    clue:'Read the glowing shapes from left to right.',
    discovery:'Windows in the suspended gardens blink back our rhythm. Someone lives here.',
  },{
    name:'Mirror',side:'East',x:12,z:0,yaw:-Math.PI/2,
    faces:RHYTHM, heights:[0,0,0], order:[2,1,0],
    prompt:'Reflect the seals as the radio did.',
    clue:'Read in reverse, starting with the seal on the right.',
    discovery:'The ship unfolds a mirror drive. At the helm, switch off autopilot and pulse forward with M.',
  },{
    name:'Crown',side:'North',x:0,z:-12,yaw:0,
    faces:[2,1,3], heights:[0,-.77,.77], order:[2,0,1],
    prompt:'Follow the seals down from the crown.',
    clue:'Read the highest drum first, then the middle height, then the lowest.',
    discovery:'A thousand voices speak as one. “Our star is swallowing our gardens. Can your sky hold two peoples?”',
  },
];

export function createArchive() {
  return {x:0,z:13,yaw:0,pitch:.105,stage:0,stroke:0,hints:0,visited:false};
}

// The four galleries meet over a well. Each rail is set back from the
// centerline by three metres. Leave shoulder room at the ends and edges.
const onBridge=(x,z)=>Math.max(Math.abs(x),Math.abs(z))<=14 && Math.min(Math.abs(x),Math.abs(z))<=2.6;
export function restoreArchive(raw,v) {
  if (raw===undefined) return createArchive();
  const {x,z,yaw,pitch,stage,stroke,hints,visited}=raw;
  if (![x,z,yaw,pitch].every(Number.isFinite) || !onBridge(x,z) ||
      Math.abs(yaw)>Math.PI || Math.abs(pitch)>Math.PI/2 ||
      !integer(stage,0,MACHINES.length) || !integer(stroke,0,2) || !integer(hints,0,2) ||
      typeof visited!=='boolean' || (stage===MACHINES.length && (stroke || hints)) ||
      ((stage || stroke || hints) && v.contact.gate!==DOCKED) || (stage>=2 && !v.upgrades.mirror) ||
      (visited && (v.genesis.accord==='none' || stage!==MACHINES.length))) {
    throw new Error('Invalid archive checkpoint.');
  }
  return {x,z,yaw,pitch,stage,stroke,hints,visited};
}

export const targetMachine=a=>MACHINES[Math.min(a.stage,MACHINES.length-1)];
export const nearby=a=>MACHINES.find(m=>Math.hypot(m.x-a.x,m.z-a.z)<=3.5);

export function requireDock(v) {
  if (v.here!=='ember' || v.contact.gate!==DOCKED) throw new Error('Dock at the Meridian first.');
}
export function requireCouncil(v) {
  requireDock(v);
  const a=v.archive;
  if (a.stage!==MACHINES.length || nearby(a)!==targetMachine(a)) throw new Error('Answer the Crown first.');
  if (v.genesis.accord!=='none') throw new Error('The council has already heard our answer.');
}

export function hintFor(a) {
  const m=targetMachine(a);
  if (a.hints<2) return a.hints ? m.clue : m.prompt;
  return m.order.map(i=>GLYPHS[m.faces[i]]).join(' → ');
}

export function strike(v,{op,glyph}) {
  requireDock(v);
  const a=v.archive, m=MACHINES[a.stage];
  if (!m || nearby(a)!==m) throw new Error('Approach the active machine.');
  if (op!=='archiveHint' && !integer(glyph,1,3)) throw new Error('Choose a glyph.');
  if (op==='archiveHint' || glyph!==m.faces[m.order[a.stroke]]) {
    a.hints=Math.min(2,a.hints+1);
    return false;
  }
  if (++a.stroke===m.faces.length) {
    a.stroke=a.hints=0;
    a.stage++;
  }
  return true;
}

export function walkGallery(a,{right,forward,yaw,pitch},dt) {
  look(a,-yaw*dt*2.6,pitch*dt*2.6);
  const s=Math.sin(a.yaw), c=Math.cos(a.yaw);
  const pace=dt*5/Math.max(1,Math.hypot(right,forward));
  const x=a.x+pace*(c*right-s*forward), z=a.z-pace*(s*right+c*forward);
  if (onBridge(x,a.z)) a.x=x;
  if (onBridge(a.x,z)) a.z=z;
}

// Guidance walks the same visible bridges as manual control, passing through
// the crossing if the destination is on the other axis.
export function galleryRoute(a) {
  const m=targetMachine(a);
  return [(m.x ? Math.abs(a.z) : Math.abs(a.x))>2.6 && {x:0,z:0},m].filter(Boolean);
}

export function followGallery(a,route,dt) {
  const next=route[0], dx=next.x-a.x,dz=next.z-a.z;
  const distance=Math.hypot(dx,dz), pace=dt*6;
  const close=distance<=pace;
  const heading=distance<3 && route.length===1 ? next.yaw : Math.atan2(-dx,-dz);
  const turn=heading-a.yaw;
  const error=Math.atan2(Math.sin(turn),Math.cos(turn));
  const adjust=n=>Math.max(-dt*3.6,Math.min(dt*3.6,n));
  look(a,adjust(error),adjust(.095-a.pitch));
  if (close) {
    a.x=next.x;
    a.z=next.z;
    if (route.length>1 || Math.abs(error)<.02 && Math.abs(a.pitch-.095)<.02) route.shift();
  } else {
    a.x+=pace*dx/distance;
    a.z+=pace*dz/distance;
  }
  return !route.length;
}
