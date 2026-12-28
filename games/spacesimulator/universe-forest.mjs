import { MathUtils } from '../../src/vidgen/data/three/three.core.js';
import { discovery,evolution } from './universe-journal.mjs';
import { stellarHeat } from './universe-stellar.mjs';
import { FORK,STOPS,range } from './universe-surface.mjs';

const {clamp,lerp,smoothstep}=MathUtils;
const {sin,cos,PI}=Math;
const species={walker:'Harpback',fern:'Tide orchid',moth:'Kitewing'};

export function forestStudy(v,world) {
  return Object.keys(species).some(key=>discovery(v,world+'-'+key)?.studied);
}

export function lanternPath(t) {
  const {grove,lake}=STOPS;
  return {x:lerp(grove.x,lake.x,t),z:lerp(grove.z,lake.z,t)+8*sin(PI*t)};
}

// Leave the procession of lights and the two feeding meadows open to hikers.
export function meadow(p) {
  const {grove,lake}=STOPS;
  const u=clamp((p.x-grove.x)/(lake.x-grove.x),0,1);
  return range(p,grove)<17 || range(p,lake)<16 || range(p,lanternPath(u))<4;
}

/** Climate shapes lineages over generations. Weather shapes what individuals do today. */
export function habitat(plan,field) {
  const {world,month,growth}=plan, {stellar}=plan.report;
  const century=Math.floor(month/1200);
  const warmth=site=>stellarHeat(stellar,site.x,site.z);
  const heat=warmth(STOPS.grove),moisture=field.reservoir?.46:0;
  const pressure=clamp(-.54+.53*growth+heat/34+moisture,-1,1);
  const lakeBias=warmth(STOPS.lake)-heat+moisture*32;
  const migration=lakeBias+field.temp*.33+9*sin(century*.47)>3;
  const population=clamp(3+Math.round(pressure*2+1.44*sin(century*.46)),migration?3:2,6);
  const plants=Math.round(118+pressure*32+14*cos(century*.63));
  const response=clamp(1+Math.floor((century+1)/5)+Number(migration)+Number(field.reservoir),1,5);
  const subjects=[];
  function add(key,site,forward,side,size,phase=0) {
    const base=STOPS[site],d=range(base,FORK);
    const dx=(base.x-FORK.x)/d,dz=(base.z-FORK.z)/d;
    const x=base.x+dx*forward-dz*side,z=base.z+dz*forward+dx*side;
    const lineage=world+'-'+key;
    const stage=key==='walker' && size<.8?'Calf':key==='fern'?'Bloom':'Adult';
    const air=field.air(x,field.height(x,z),z);
    const subject={
      site,key,x,z,size,phase,lineage,stage,kind:species[key],pressure,
      location:(world==='mars'?'Mars':'Proxima')+' · '+base.name,
      weather:air.weather,traits:evolution(lineage,month,pressure),
      radius:size*(key==='walker'?1.71:key==='moth'?.97:1.25),reach:32,
    };
    subjects.push(subject);
    return subject;
  }
  add('walker','grove',9,-.9,1);
  add('walker','grove',8,4.75,.64,2.3);
  for (const site of ['grove','lake']) {
    const flower=add('fern',site,site==='lake'?1.3:6,-6.5,1);
    add('moth',site,site==='lake'?1.3:6,-6.5,1).flower=flower;
  }
  for (let i=2;i<population;i++) {
    const site=migration && i%2===0?'lake':'grove';
    const [forward,side]=site==='lake'?[.2,3.3+2.12*i]:[[12,-6],[12,6],[3,10],[13,0]][i-2];
    add('walker',site,forward,side,.84+i*.02,i*1.24);
  }
  return {pressure,population,plants,migration,response,subjects};
}

/** Tripod gait. Feet stay planted in world space for the support half of each stride. */
export function footfall(distance,side,pair) {
  const step=1.18;
  const progress=(distance/step+(pair+side*.5+.5)*.5)%1;
  const swing=clamp(2*progress-1,0,1);
  return {travel:step*(.25-progress+smoothstep(swing,0,1)),lift:.26*sin(PI*swing)};
}

export function walkerMotion(subject,t) {
  const {size,phase,x,z,weather}=subject;
  const radius=size*1.82;
  const cycle=t*(weather==='Storm'?.54:.41)+phase;
  const angle=cycle-.94*sin(cycle);
  return {
    x:x+radius*sin(angle),z:z+radius*cos(angle),yaw:angle-PI/2,
    distance:angle*radius/size,
    feed:smoothstep(cos(cycle),.38,.92),
    gait:1-smoothstep(cos(cycle),.1,.92),
  };
}

/** The lake answers the flowers with a train of evenly spaced flashes. */
export function reply(t,count) {
  const phase=t%8;
  return phase<count ? sin(phase*PI)**6 : 0;
}
