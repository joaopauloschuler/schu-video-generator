import { MathUtils } from '../../src/vidgen/data/three/three.core.js';
import { PLOTS, GREEN, colonyReport } from './universe-genesis.mjs';

const {clamp,smoothstep}=MathUtils;
export const BLOCK=40;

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
  return {world,sites,homes,west,east,north,south,report,site:colony.site,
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
  const {x,z}=target;
  if (view==='street') return {view,x:x+6,z:z+20,yaw:.31,pitch:.26,zoom:1};
  if (view==='aerial') return {view,x,z,yaw:.48,pitch:-.8,zoom:1};
  return {view,x:0,z:0,yaw:.39,pitch:-.116,zoom:1};
}

export function aimCity(c,camera,aspect) {
  const narrow=smoothstep(1.24-aspect,0,.84);
  const {x,z,yaw,pitch,zoom,view}=c;
  const skyline=view==='skyline', street=view==='street';
  const distance=skyline?110+narrow*28:street?0:215*zoom;
  const bearing=skyline?yaw+.125:yaw;
  const range=distance*(skyline?1:Math.cos(pitch));
  const y=street?2.08:skyline?31:8-distance*Math.sin(pitch);
  camera.fov=street?70+19*narrow:skyline?(54+28*narrow)*zoom:54+28*narrow;
  camera.aspect=aspect;
  camera.position.set(x+range*Math.sin(bearing),y,z+range*Math.cos(bearing));
  camera.rotation.set(pitch,yaw,0,'YXZ');
  camera.updateProjectionMatrix();
  camera.updateMatrixWorld();
}

// Walk along the boulevards. Resolve axes separately to slide past corners.
export function walkCity(c,plan,forward,right,dt) {
  const {west,east,north,south}=plan;
  const speed=dt*8/Math.max(1,Math.hypot(forward,right));
  const dx=speed*(Math.cos(c.yaw)*right-Math.sin(c.yaw)*forward);
  const dz=speed*(-Math.sin(c.yaw)*right-Math.cos(c.yaw)*forward);
  const road=x=>Math.abs(x-Math.round((x-20)/BLOCK)*BLOCK-20)<3.05;
  const x=clamp(c.x+dx,west-3,east+3);
  if (road(x)||road(c.z)) c.x=x;
  const z=clamp(c.z+dz,north-3,south+3);
  if (road(c.x)||road(z)) c.z=z;
}
