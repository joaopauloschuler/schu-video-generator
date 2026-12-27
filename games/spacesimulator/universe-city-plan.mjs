import { MathUtils } from '../../src/vidgen/data/three/three.core.js';
import { PLOTS, GREEN, colonyReport } from './universe-genesis.mjs';
import { doorway, walkInside } from './universe-city-life.mjs';

const {clamp,smoothstep}=MathUtils;
export const BLOCK=40;
// The overlook faces across the landing hub towards the low mountain pass.
export const OVERLOOK={x:54,y:34,z:94,yaw:.36,pitch:-.053};

export function deckLens(aspect) {
  const narrow=smoothstep(1.35-aspect,0,.95);
  // The second sun drifts further right as it sets. Allow enough horizontal
  // field even on tall phones to follow both discs to the mountain pass.
  const fov=Math.min(98,Math.max(55+24*narrow,Math.atan(.46/aspect)*360/Math.PI));
  // Keep the pressure frame in view from a portrait phone to a widescreen.
  const slope=Math.tan(fov*Math.PI/360);
  return {fov,width:clamp(aspect*slope/.84,.46,1.8),height:1+.25*narrow};
}

// Permanent industrial sites have first claim on the grid. Fill the gaps
// outwards from the hub, four small residential courts per free block.
export function cityPlan(g,world) {
  const colony=g.colonies[world], report=colonyReport(g,world);
  const sites=colony.buildings.filter(b=>!PLOTS[b.plot].orbit).map(b=>{
    const {x,z}=PLOTS[b.plot];
    return {...b,x:x*BLOCK,z:z*BLOCK};
  });
  const homes=[], empty=[];
  for (let z=-4;z<=4;z++) for (let x=-4;x<=4;x++) {
    if (!sites.some(b=>b.x===x*BLOCK && b.z===z*BLOCK)) {
      empty.push({x,z,order:x*x+z*z+.19*z+.04*x});
    }
  }
  empty.sort((a,b)=>a.order-b.order);
  for (let i=0;i<report.districts;i++) {
    const {x,z}=empty[Math.floor(i/4)];
    homes.push({
      x:x*BLOCK+(i%2?9:-9),z:z*BLOCK+(i%4<2?9:-9),
      residents:Math.min(24,report.population-i*24),
    });
  }
  const xs=sites.map(b=>b.x),zs=sites.map(b=>b.z);
  for (const home of homes) {
    xs.push(Math.round(home.x/BLOCK)*BLOCK);
    zs.push(Math.round(home.z/BLOCK)*BLOCK);
  }
  const west=Math.min(...xs)-20, east=Math.max(...xs)+20;
  const north=Math.min(...zs)-20, south=Math.max(...zs)+20;
  return {world,month:g.month,sites,homes,west,east,north,south,report,site:colony.site,
    growth:report.progress/GREEN,accord:g.accord};
}

// A sunset is an observation of one local evening. Only explicit Genesis
// advances change the voyage calendar.
export const DUSK_LENGTH=22;
export function daylight(world,light,seconds=0) {
  const phase=clamp(seconds/DUSK_LENGTH,0,1);
  const elevation=light==='day'?.71:light==='night'?-.21:.153-.363*phase;
  const azimuth=-.24+.095*phase;
  return {
    primary:[Math.sin(azimuth),elevation,-Math.cos(azimuth)],
    companion:[Math.sin(azimuth+.145),elevation+.047,-Math.cos(azimuth+.145)],
    twin:world==='proxima',
    day:smoothstep(elevation,-.155,.235),
    noon:smoothstep(elevation,.15,.62),
  };
}

export function cityCamera(view='skyline',target={x:0,z:0}) {
  if (view==='deck') return {view,...OVERLOOK,zoom:1};
  const {x,z}=target;
  if (view==='street') return {view,x:x+6,z:z+20,yaw:.31,pitch:.26,zoom:1};
  if (view==='aerial') return {view,x,z,yaw:.48,pitch:-.8,zoom:1};
  return {view,x:0,z:0,yaw:.39,pitch:-.116,zoom:1};
}

export function aimCity(c,camera,aspect) {
  const narrow=smoothstep(1.24-aspect,0,.84);
  const {x,z,yaw,pitch,zoom,view}=c;
  if (view==='deck'||view==='street') {
    const floor=c.room?2.12:1.96;
    const eye=floor+(OVERLOOK.y-floor)*smoothstep(c.lift??0,0,2.7);
    camera.position.set(x,view==='deck'?OVERLOOK.y:eye,z);
    camera.fov=view==='deck'?deckLens(aspect).fov*zoom:70+19*narrow;
  } else {
    const skyline=view==='skyline';
    const distance=skyline?110+narrow*28:215*zoom;
    const bearing=skyline?yaw+.125:yaw;
    const range=distance*(skyline?1:Math.cos(pitch));
    const y=skyline?31:8-distance*Math.sin(pitch);
    camera.fov=(54+28*narrow)*(skyline?zoom:1);
    camera.position.set(x+range*Math.sin(bearing),y,z+range*Math.cos(bearing));
  }
  camera.aspect=aspect;
  camera.rotation.set(pitch-.63*smoothstep(c.lift??0,0,2),yaw,0,'YXZ');
  camera.updateProjectionMatrix();
  camera.updateMatrixWorld();
}

// Walk along the boulevards. Resolve axes separately to slide past corners.
export function walkCity(c,plan,forward,right,dt) {
  const {west,east,north,south}=plan;
  const speed=dt*(c.room?3.25:8)/Math.max(1,Math.hypot(forward,right));
  const dx=speed*(Math.cos(c.yaw)*right-Math.sin(c.yaw)*forward);
  const dz=speed*(-Math.sin(c.yaw)*right-Math.cos(c.yaw)*forward);
  if (c.room) return walkInside(c,dx,dz);
  const door=doorway(c);
  if (door && Math.abs(door.x-c.x)<.73 && c.z+dz<17 && dz<0) {
    c.room=door.id;
    return walkInside(c,dx,dz);
  }
  const road=x=>Math.abs(x-Math.round((x-20)/BLOCK)*BLOCK-20)<3.05;
  const x=clamp(c.x+dx,west-3,east+3);
  if (road(x)||road(c.z)) c.x=x;
  const z=clamp(c.z+dz,north-3,south+3);
  if (road(c.x)||road(z)) c.z=z;
}
