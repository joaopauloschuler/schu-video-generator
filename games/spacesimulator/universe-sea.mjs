import { MathUtils } from '../../src/vidgen/data/three/three.core.js';
import { park } from '../shared/vehicle-transfer.mjs';
import { parkingPose } from './universe-rover.mjs';
import { check,integer,WORLDS } from './universe-industry.mjs';
import { evolution } from './universe-journal.mjs';
import { stellarHeat } from './universe-stellar.mjs';
import { INLET,range,STOPS } from './universe-surface.mjs';

const {clamp,lerp}=MathUtils;
const {sin,cos,hypot}=Math;
export const canDive=c=>!!c.stop && !c.route.length && Math.abs(c.speed)<.4 && range(c,STOPS.lake)<14;
export const distanceToGate=c=>hypot(c.x,c.y+30,c.z);
export const inReach=c=>distanceToGate(c)<4 && !c.guide;
export const masonId=world=>world+'-mason';

export function seaHabitat(plan,field,response) {
  const {month,world,growth}=plan;
  const warmth=stellarHeat(plan.report.stellar,INLET.x,INLET.z);
  const pressure=clamp(-.56+growth*.46+warmth/39+(field.reservoir?.54:0),-1,1);
  const lineage=masonId(world);
  return {month,world,response,pressure,lineage,traits:evolution(lineage,month,pressure),
    districtCount:7+Math.round((1+pressure)*4)+response,frozen:field.frozen};
}

/** A personal light signature in each inhabited lake. The gate preserves the original shell pigment. */
export function restoreGreetings(raw={},g) {
  check(raw && typeof raw==='object' && !Array.isArray(raw));
  const records={};
  for (const [world,record] of Object.entries(raw)) {
    check(WORLDS.includes(world) && g.colonies[world] && record);
    const {month,pulses,pressure}=record;
    check(integer(month,g.colonies[world].founded,g.month) && integer(pulses,1,5));
    check(Number.isFinite(pressure) && Math.abs(pressure)<=1);
    records[world]={month,pulses,pressure};
  }
  return records;
}

export function rememberGreeting(v,{dive,pulses}) {
  const {world,month,pressure,response}=dive.sea;
  check(v.here===world && month===v.genesis.month && !v.greetings[world] &&
    inReach(dive) && integer(response,1,5) && dive.matched===response,'Answer the lamps at Glass Lake first.');
  v.greetings=restoreGreetings({...v.greetings,[world]:{month,pulses,pressure}},v.genesis);
}

export function divePose(shore,sea,greeting) {
  // A slow rolling launch must leave the vehicle still when the player returns.
  shore.speed=shore.slip=shore.steer=0;
  delete shore.watch;
  return {
    ...park(shore,parkingPose(shore),'sub'),view:'sea',shore,sea,x:0,y:-13,z:42,vx:0,vy:0,vz:0,yaw:0,pitch:-.33,
    guide:true,seconds:0,matched:0,miss:0,sent:0,litAt:greeting?0:null,
  };
}

export function sendLight(c,pulses) {
  if (!inReach(c) || !integer(pulses,1,5)) return;
  c.sent=pulses;
  c.sentAt=c.seconds;
  if (c.litAt!==null) return 'echo';
  if (c.matched===c.sea.response) return 'greet';
  if (pulses!==c.sea.response) {
    c.miss=pulses;
    return 'miss';
  }
  c.matched=pulses;
  c.miss=0;
  return 'match';
}

export function steerDive(c,yaw,pitch) {
  if (!yaw && !pitch) return;
  delete c.watch;
  c.guide=false;
  c.yaw+=yaw;
  c.pitch=clamp(c.pitch+pitch,-1.05,1.05);
}

export function guideDive(c) {
  delete c.watch;
  c.guide=!c.guide;
}

/** The guide steers from the inlet bore down to the receiving court at (0,-30,0). */
export function stepDive(c,{forward,right},dt) {
  c.seconds+=dt;
  if (forward || right) {
    c.guide=false;
    delete c.watch;
    steerDive(c,-right*dt*1.64,0);
  }
  let vx=-sin(c.yaw)*cos(c.pitch)*forward*8,vy=sin(c.pitch)*forward*8,vz=-cos(c.yaw)*cos(c.pitch)*forward*8;
  const d=distanceToGate(c);
  if (c.guide) {
    const speed=Math.min(2,10/Math.max(.01,d));
    vx=-c.x*speed;
    vy=-(c.y+30)*speed;
    vz=-c.z*speed;
    const rate=1-Math.exp(-dt*4);
    const yaw=Math.atan2(c.x,c.z+17)-c.yaw;
    c.yaw+=rate*Math.atan2(sin(yaw),cos(yaw));
    c.pitch=lerp(c.pitch,Math.atan2(-29-c.y,c.z+17),rate);
    if (d<.1) {
      Object.assign(c,{guide:false,x:0,y:-30,z:0,yaw:0,pitch:.054,vx:0,vy:0,vz:0});
      return;
    }
  }
  const drag=1-Math.exp(-dt*5);
  c.vx=lerp(c.vx,vx,drag);
  c.vy=lerp(c.vy,vy,drag);
  c.vz=lerp(c.vz,vz,drag);
  c.x=clamp(c.x+c.vx*dt,-11,11);
  c.y=clamp(c.y+c.vy*dt,-35,-13);
  c.z=clamp(c.z+c.vz*dt,-2.5,46);
}
