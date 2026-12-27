import { MAX_MONTH,check,emptyStock,freezeCatalog,integer,known,pay } from './universe-industry.mjs';
import { INLET,STOPS } from './universe-surface.mjs';

export const BAND_MONTHS=60;
export const WORKS={
  reservoir:{name:'Water reservoir',months:36,cost:{ore:22,parts:12,fuel:8},output:{food:5,oxygen:4}},
  ring:{name:'Ice ring',months:48,cost:{ore:64,parts:32,fuel:22},output:{fuel:4,oxygen:2}},
  mirror:{name:'Orbital mirrors',months:60,cost:{ore:90,parts:48,fuel:30}},
  swarm:{name:'Dyson swarm',months:BAND_MONTHS*3,cost:{ore:420,parts:240,fuel:180}},
};
export const TARGETS={
  lake:{name:'Glass Lake',climate:2},
  grove:{name:'Lantern grove',climate:1,output:{food:4}},
  city:{name:'City',climate:1,output:{fuel:3}},
};
export const BEAMS={
  industry:{name:'Industry',output:{parts:3},color:0x6bf1ff},
  climate:{name:'Climate',climate:1,warming:2,color:0x8effac},
  launches:{name:'Launches',output:{fuel:6},color:0xffb548},
};
export const MIRROR_HEAT=30, RING_SHADE=3, BAND_POWER=4;
freezeCatalog({WORKS,TARGETS,BEAMS});

const comet=type=>type==='reservoir' || type==='ring';

/** An early intercept halves flight time at the cost of extra propellant. */
export function stellarQuote({type,course}) {
  const {cost,months}=WORKS[type];
  if (comet(type) && course==='burn') return {cost:{...cost,fuel:cost.fuel+48},months:months/2};
  return {cost,months};
}

function settings({type,course,target,beams}) {
  if (comet(type)) {
    check(course==='coast' || course==='burn','Choose the comet trajectory.');
    return {course};
  }
  if (type==='mirror') {
    check(known(TARGETS,target),'Select a mirror target.');
    return {target};
  }
  check(Array.isArray(beams) && beams.length===3 && Array.from(beams).every(key=>known(BEAMS,key)),
    'Route the three Dyson bands.');
  return {beams:[...beams]};
}

function contract(jobs,core,start,plan) {
  const {type}=plan;
  check(known(WORKS,type),'Select an engineering project.');
  check(!jobs.some(job=>job.type===type),'Project already commissioned.');
  if (type==='swarm') check(core && core.end<=start,'Complete the station spin ring to launch a Dyson swarm.');
  const job={type,start,...settings(plan)};
  check(start<=MAX_MONTH-stellarQuote(job).months,'Project would exceed the calendar limit.');
  return job;
}

/** Spend from the sponsoring colony once, or change an existing beam plan for free. */
export function directWorks(colony,core,month,cmd) {
  if (cmd.op==='retune') {
    const job=colony.stellar.find(job=>job.type===cmd.type);
    check(job && !comet(job.type),'Only mirrors and Dyson bands can be retuned.');
    Object.assign(job,settings(cmd));
    return {};
  }
  const job=contract(colony.stellar,core,month,cmd);
  const {cost,months}=stellarQuote(job);
  pay(colony.stock,cost);
  colony.stellar.push(job);
  return {cost,end:month+months};
}

/** Validate the contracts and bound extra climate progress by the actual commissioning dates.
 * Past aim and routing may differ from today's settings. */
export function restoreStellar(raw=[],core,founded,month) {
  check(Array.isArray(raw) && raw.length<=Object.keys(WORKS).length);
  const stellar=[];
  let maxProgress=3*(month-founded);
  for (const entry of raw) {
    check(entry && typeof entry==='object' && !Array.isArray(entry));
    const {start}=entry;
    check(integer(start,stellar.at(-1)?.start??founded,month));
    const job=contract(stellar,core,start,entry);
    check(Object.keys(entry).length===Object.keys(job).length);
    stellar.push(job);
    const activeMonths=delay=>Math.max(0,month-start-delay+1);
    if (job.type==='mirror') maxProgress+=TARGETS.lake.climate*activeMonths(WORKS.mirror.months);
    if (job.type==='swarm') {
      for (let i=1;i<=job.beams.length;i++) maxProgress+=BEAMS.climate.climate*activeMonths(i*BAND_MONTHS);
    }
  }
  return {stellar,maxProgress};
}

/** Grid changes on arrival and once for each completed band, before that month's production. */
export function stellarReport(colony,month) {
  const result={jobs:[],next:null,bands:0,power:0,output:emptyStock(),climate:0,warming:0,shade:0,target:null};
  function apply(spec) {
    for (const key in spec.output) result.output[key]+=spec.output[key];
    result.climate+=spec.climate??0;
    result.warming+=spec.warming??0;
  }
  for (const entry of colony.stellar??[]) {
    const {type,start}=entry,months=stellarQuote(entry).months,end=start+months;
    const progress=Math.min(1,(month-start)/months),online=month>=end;
    const job={...entry,end,progress,online};
    if (type==='swarm') {
      job.beams=[...entry.beams];
      result.bands=Math.min(job.beams.length,Math.floor((month-start)/BAND_MONTHS));
      result.power=result.bands*BAND_POWER;
      for (let i=0;i<result.bands;i++) apply(BEAMS[job.beams[i]]);
    }
    if (online) {
      apply(WORKS[type]);
      if (type==='ring') result.shade=RING_SHADE;
      if (type==='mirror') {
        result.target=job.target;
        apply(TARGETS[job.target]);
      }
    } else {
      const next=type==='swarm'?start+(result.bands+1)*BAND_MONTHS:end;
      result.next=Math.min(result.next??next,next);
    }
    result.jobs.push(job);
    result[type]=job;
  }
  return result;
}

/** Flat center and penumbra in city metres, shared with terrain and beam rendering. */
export function mirrorFootprint(target) {
  if (!target) return null;
  const {x,z}=target==='lake'?INLET:target==='grove'?STOPS.grove:{x:0,z:0};
  return {x,z,radius:target==='city'?126:80,edge:37};
}

/** Net engineering temperature offset (K) at a point in the surface field, in city metres. */
export function stellarHeat(stellar,x,z) {
  if (!stellar) return 0;
  const base=stellar.warming-stellar.shade;
  const aim=mirrorFootprint(stellar.target);
  if (!aim) return base;
  const d=Math.hypot(x-aim.x,z-aim.z);
  return base+MIRROR_HEAT*Math.min(1,Math.max(0,(aim.radius+aim.edge-d)/aim.edge));
}
