import { MathUtils } from '../../src/vidgen/data/three/three.core.js';
import { stellarHeat } from './universe-stellar.mjs';

const {smoothstep,lerp,clamp}=MathUtils;
export const WATER=-1.65;
export const INLET={x:-20,z:-348,radius:60};
export const VENT={x:112,z:-256};
export const STOPS={
  lake:{x:-20,z:-281,name:'Glass Lake'},
  grove:{x:-122,z:-276,name:'Lantern grove'},
  vent:{x:102,z:-254,name:'Steam vent'},
  pass:{x:-174,z:-435,name:'Summit pass'},
};
export const FORK={x:-20,z:-228};
export function garage(plan) { return {x:-20,z:plan.north-9}; }
export function range(a,b) { return Math.hypot(a.x-b.x,a.z-b.z); }

// Keep a clear strip for each branch of the trail, including the shared approach.
export function nearTrail(p) {
  if (p.z>FORK.z && Math.abs(p.x-FORK.x)<10) return true;
  return Object.values(STOPS).some(b=>{
    const x=b.x-FORK.x,z=b.z-FORK.z;
    const t=clamp(((p.x-FORK.x)*x+(p.z-FORK.z)*z)/(x*x+z*z),0,1);
    return Math.hypot(p.x-FORK.x-t*x,p.z-FORK.z-t*z)<10;
  });
}

function island(plan,at) {
  const red=plan.world==='mars', ridge=['tharsis','dusk'].includes(plan.site);
  const offset=red?.31:.82, variety=ridge?.67:.1;
  return (x,z)=>{
    const edge=Math.max(plan.west-x,x-plan.east,plan.north-z,z-plan.south);
    if (edge<7) return 0;
    const d=Math.hypot(x,z);
    const [a,b,,c]=at(offset+x*.0011,variety+z*.0011);
    const [u,v,w]=at(x*.0064,z*.0064);
    const base=smoothstep(edge,7,36);
    const channel=smoothstep(x-z+110*a+38*u,33,130);
    const hills=smoothstep(d,175,382);
    const ranges=smoothstep(d,277,531);
    const crags=.74-Math.abs(a-c)*.84;
    const mesa=red?smoothstep(b+.18*u,.55,.79):.76*crags+.6*b-.29;
    const relief=(mesa+.2*v+.18*u+.087*w)*(ridge?108:86);
    const pass=smoothstep(Math.abs(x+.18*d),35,212);
    const peak=(.31+.69*pass)*relief;
    const h=(b-.5)*24+(v-.5)*7+1-14*channel+(hills-ranges)*17+peak*ranges;
    // A saddle overlooks a brine basin. Keep the original skyline's low notch for both suns.
    const valley=smoothstep(plan.north-z,0,12)*(1-smoothstep(Math.abs(x+20),196,304))*
      (1-smoothstep(-z,454,553));
    const shore=Math.hypot(x-INLET.x,z-INLET.z);
    const climb=smoothstep(-x,50,181)*smoothstep(-z,292,467);
    const rolling=2.45+1.5*Math.sin(.057*x+.028*z)+.7*Math.sin(.107*z)+1.4*(u-.5);
    const highland=rolling+climb*(63+12*a)+smoothstep(Math.abs(x+20),170,233)*relief*.38;
    const basin=lerp(WATER-8,highland,smoothstep(shore+2*(w-.5),41,74));
    return base*lerp(h,basin,valley);
  };
}

// Reuse the mesh vertices and the same diagonal as Three's PlaneGeometry. Even on
// a cliff, wheels, feet and a landing craft sample the rendered triangle exactly.
function terrainGrid(sample) {
  const n=208, row=n+1, positions=new Float32Array(row*row*3);
  const stretch=i=>{
    const k=i-n/2;
    return 4*k+Math.sign(k)*839*(Math.abs(k)/(n/2))**13;
  };
  for (let j=0,k=0;j<=n;j++) for (let i=0;i<=n;i++) {
    const x=stretch(i),z=stretch(j);
    positions[k++]=x;
    positions[k++]=sample(x,z);
    positions[k++]=z;
  }
  function interval(v) {
    let a=0,b=n;
    while (b-a>1) {
      const m=(a+b)>>1;
      if (v<positions[m*3]) b=m;
      else a=m;
    }
    return a;
  }
  function bed(x,z) {
    const i=interval(x),j=interval(z), k=(i+j*row)*3;
    const u=clamp((x-positions[k])/(positions[k+3]-positions[k]),0,1);
    const v=clamp((z-positions[k+2])/(positions[k+row*3+2]-positions[k+2]),0,1);
    const a=positions[k+1],b=positions[k+4],c=positions[k+3*row+1],d=positions[k+3*row+4];
    return u+v<1 ? a+(b-a)*u+(c-a)*v : d+(c-d)*(1-u)+(b-d)*(1-v);
  }
  return {n,positions,bed};
}

/** Metres in city coordinates. air() samples local weather at absolute elevation in metres. */
export function surfaceField(plan,at) {
  const grid=terrainGrid(island(plan,at));
  const {growth,month,world}=plan;
  const phase=(month+(world==='proxima'?5:0))%12;
  const season=['Winter','Spring','Summer','Autumn'][Math.floor(phase/3)];
  const warming=plan.warming??0;
  const seasonal=(world==='mars'?-7:-3)+growth*13+warming-18*Math.cos((phase-1)*Math.PI/6);
  const {stellar}=plan.report;
  const reservoir=!!stellar?.reservoir?.online;
  const temperature=(x,z)=>seasonal+stellarHeat(stellar,x,z);
  const ambient=seasonal+(stellar?stellar.warming-stellar.shade:0);
  const frozenAt=(x,z)=>temperature(x,z)<=0;
  const temp=temperature(INLET.x,INLET.z),frozen=temp<=0;
  const ocean=plan.report.phase>=2;
  const wet=(x,z)=>(ocean || Math.hypot(x-INLET.x,z-INLET.z)<81) && grid.bed(x,z)<WATER;
  const height=(x,z)=>wet(x,z)?WATER:grid.bed(x,z);
  function air(x,y,z) {
    const altitude=Math.max(y,0);
    const plume=Math.exp(-Math.hypot(x-VENT.x,z-VENT.z)/23-altitude/81);
    const temperatureK=Math.max(150,273.15+temperature(x,z)+plume*(world==='mars'?160:126)-altitude*.084);
    const densityKgM3=((world==='mars'?.31:.51)+.8*growth+plume*.24)*Math.exp(-altitude/1880);
    const irrigated=reservoir && altitude<140 && Math.hypot(x-INLET.x,z-INLET.z)<100;
    const dry=(phase%3===2 && !irrigated) || altitude>1800;
    const weather=dry?'Clear':temperatureK<=273.15?'Snow':phase%3===1?'Storm':'Rain';
    return {temperatureK,densityKgM3,weather,season};
  }
  return {...grid,height,wet,air,ocean,frozen,temp,ambient,frozenAt,reservoir};
}
