import { MathUtils } from '../../src/vidgen/data/three/three.core.js';
import { stellarHeat } from './universe-stellar.mjs';
import { FORK,INLET,STOPS,VENT,WATER,lakeTerrain } from '../../src/vidgen/data/web/modules/space-lake.js';

export { FORK,INLET,STOPS,VENT,WATER };
const {clamp}=MathUtils;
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

/** Metres in city coordinates. air() samples local weather at absolute elevation in metres. */
export function surfaceField(plan,at) {
  const ocean=plan.report.phase>=2;
  const grid=lakeTerrain(plan,at,MathUtils,ocean);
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
  return {...grid,air,ocean,frozen,temp,ambient,frozenAt,reservoir};
}
