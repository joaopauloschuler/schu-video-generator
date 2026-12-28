import { stellarReport } from './universe-stellar.mjs';
import { MAX_MONTH, check, infrastructure, integer, known, pay, production, emptyStock } from './universe-industry.mjs';

export const SPOKES=8, AXLE=SPOKES, ANCHOR=AXLE+1;
export const PORT_MODULES={
  core:{name:'Spin ring',months:36,cost:{ore:28,parts:16},power:4},
  habitat:{name:'Habitat spoke',months:48,cost:{ore:64,parts:36},beds:120,output:{food:2,oxygen:2}},
  dock:{name:'Freight dock',months:24,cost:{ore:42,parts:26},fuel:1,output:{parts:1}},
  solar:{name:'Solar wing',months:18,cost:{ore:38,parts:24},power:12},
  elevator:{name:'Space elevator',months:144,cost:{ore:160,parts:40},fuel:2},
};
for (const spec of Object.values(PORT_MODULES)) {
  Object.freeze(spec.cost);
  if (spec.output) Object.freeze(spec.output);
  Object.freeze(spec);
}
Object.freeze(PORT_MODULES);

const finish=job=>job.start+PORT_MODULES[job.type].months;
const active=(job,month)=>finish(job)<=month;
const jobAt=(jobs,slot)=>jobs.find(job=>job.slot===slot);

function checkSite(jobs,{type,slot,start}) {
  check(known(PORT_MODULES,type),'Select a station module.');
  check(start<=MAX_MONTH-PORT_MODULES[type].months,'Construction would exceed the calendar limit.');
  if (type==='core') check(slot===AXLE,'Build the ring at the station axis.');
  else {
    const core=jobAt(jobs,AXLE);
    check(core && active(core,start),'Finish the spin ring first.');
    if (type==='elevator') {
      check(integer(slot,ANCHOR,ANCHOR+3),'Select an anchor below the hub.');
      check(!jobs.some(job=>job.type==='elevator'),'This settlement already has an elevator.');
    } else check(integer(slot,0,SPOKES-1),'Choose a spoke on the ring.');
  }
  check(!jobAt(jobs,slot),'This berth is occupied.');
}

/** Rebuild from paid contracts. Status and benefits always come from the campaign month. */
export function restorePort(raw=[],founded,month) {
  check(Array.isArray(raw) && raw.length<=SPOKES+2);
  const jobs=[];
  for (const job of raw) {
    check(job && typeof job==='object' && !Array.isArray(job));
    const {type,slot,start}=job;
    check(integer(start,jobs.at(-1)?.start??founded,month));
    checkSite(jobs,{type,slot,start});
    jobs.push({type,slot,start});
  }
  return jobs;
}

/** The next departure uses the completed works at its home port. */
export function portFuel(g,world,fuel) {
  for (const job of g.colonies[world].port) {
    if (active(job,g.month)) fuel-=PORT_MODULES[job.type].fuel??0;
  }
  return Math.max(1,fuel);
}

export function portReport(colony,month) {
  let next=null, beds=0, power=0, fuel=0;
  const modules=colony.port.map(job=>{
    const spec=PORT_MODULES[job.type],end=finish(job);
    const online=active(job,month);
    if (online) {
      power+=spec.power??0;
      beds+=spec.beds??0;
      fuel+=spec.fuel??0;
    } else next=Math.min(next??end,end);
    return {...job,end,online,progress:Math.min(1,(month-job.start)/spec.months)};
  });
  const core=jobAt(modules,AXLE), elevator=modules.find(m=>m.type==='elevator');
  return {modules,core,elevator,next,power,beds,fuel};
}

/** A direct connection to either neighbouring solar wing doubles a module's production. */
export function linkedSolar(colony,slot,month) {
  return colony.port.some(job=>job.type==='solar' && active(job,month) &&
    [1,SPOKES-1].includes(Math.abs(slot-job.slot)));
}

/** Recompute the cached production grid at the first completion in each time jump. */
export function colonyGrid(colony,world,g) {
  const grid=infrastructure(colony,world,g.accord),port=portReport(colony,g.month);
  const stellar=stellarReport(colony,g.month);
  grid.power+=port.power+stellar.power;
  for (const key in stellar.output) grid.output[key]+=stellar.output[key];
  grid.beds+=port.beds;
  for (const job of port.modules) {
    if (!job.online) continue;
    const {output}=PORT_MODULES[job.type];
    if (!output) continue;
    const multiplier=linkedSolar(colony,job.slot,g.month)?2:1;
    for (const key in output) grid.output[key]+=output[key]*multiplier;
  }
  const nextProject=port.next && stellar.next?Math.min(port.next,stellar.next):port.next??stellar.next;
  return {...grid,port,stellar,nextProject};
}

export function startPort(colony,month,{type,slot}) {
  const job={type,slot,start:month};
  checkSite(colony.port,job);
  const {cost}=PORT_MODULES[type];
  pay(colony.stock,cost);
  colony.port.push(job);
  return {cost,end:finish(job)};
}

export function removeSpoke(g,world,slot) {
  const colony=g.colonies[world];
  check(integer(slot,0,SPOKES-1) && jobAt(colony.port,slot),'Select an installed spoke.');
  const port=colony.port.filter(job=>job.slot!==slot);
  const grid=colonyGrid({...colony,port},world,g);
  check(grid.power>=grid.demand,'Replace this power source first.');
  check(colony.population<=production(colony,grid,emptyStock(),g.accord).beds,'Relocate residents or build more housing first.');
  colony.port=port;
}
