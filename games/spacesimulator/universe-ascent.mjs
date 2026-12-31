import { throttleStep } from './flight-keys.mjs';
import { MathUtils,Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { starter } from './yard-blueprint.mjs';
import { createFlight,STEP } from './yard-flight.mjs';
import { vehicle } from './yard-engineering.mjs';
import { runSystems,stress } from './yard-systems.mjs';
import { VENT,range } from './universe-surface.mjs';

const {clamp,smoothstep,damp}=MathUtils;
export const PAD={x:7.7,y:8.65,z:7.6};
export const ORBIT=3600; // The orbital transfer corridor compresses altitude to local metres.
const CRUISE=72;

export function launchPose(loan=false,descending=false) {
  return {
    view:'flight',...PAD,y:descending?ORBIT:PAD.y,
    vx:0,vy:0,vz:0,yaw:0,bank:0,orbit:0,pitch:0,zoom:1,
    loan:loan?createFlight(starter('cirrus')):null,guide:descending?'land':null,
    field:descending?'hover':0,throttle:0,parkedOnPad:!descending,hold:CRUISE,
  };
}

export function guideAscent(c,guide) {
  c.guide=guide;
  c.throttle=0;
  c.field=guide?'hover':0;
  if (guide==='hover') c.hold=c.parkedOnPad?CRUISE:c.y;
}

function steer(c,plan,field,input) {
  const {forward=0,right=0,roll=0,yaw=0,pitch=0,up=0,brake}=input;
  const climb=clamp(pitch+up,-1,1);
  if (brake || climb) {
    if (c.guide!=='hover') guideAscent(c,'hover');
    c.hold=c.y;
  } else if (input.thrust) {
    if (c.guide) guideAscent(c,null);
    c.throttle=throttleStep(c.throttle,input,STEP);
  } else if ((forward||right||roll||yaw) && c.guide && c.guide!=='hover') guideAscent(c,'hover');
  const destination=c.guide==='land'?PAD:c.guide==='vent'?VENT:null;
  const d=destination?range(c,destination):0;
  const cruising=c.y>=CRUISE-2 || range(c,PAD)>2;
  const speed=cruising?Math.min(57,1.5*d)/(d||1):0;
  const dx=destination?(destination.x-c.x)*speed:0,dz=destination?(destination.z-c.z)*speed:0;
  const turn=destination&&d>6?Math.atan2(-dx,-dz)-c.yaw:0;
  const bank=destination?clamp(Math.atan2(Math.sin(turn),Math.cos(turn))*2,-1,1):-roll*1.5;
  c.yaw+=(bank-yaw*1.5)*STEP;
  c.bank=damp(c.bank,.24*bank,4,STEP);
  const target=cruising&&!brake?42/Math.max(1,Math.hypot(forward,right)):0;
  const sin=Math.sin(c.yaw),cos=Math.cos(c.yaw);
  c.vx=damp(c.vx,dx+(right*cos-forward*sin)*target,3.4,STEP);
  c.vz=damp(c.vz,dz-(forward*cos+right*sin)*target,3.4,STEP);
  c.x=clamp(c.x+c.vx*STEP,-540,540);
  c.z=clamp(c.z+c.vz*STEP,-540,540);
  const edge=Math.max(plan.west-c.x,c.x-plan.east,plan.north-c.z,c.z-plan.south);
  const ground=field.height(c.x,c.z);
  const below=range(c,PAD)<=2?PAD.y:Math.max(ground+12,CRUISE*(1-smoothstep(edge,1,42)));
  c.floor=below;
  if (climb && !brake) return climb*27;
  if (c.guide==='orbit') return 285;
  if (!c.guide) return null;
  let height=c.hold;
  if (destination) height=d>1?Math.max(CRUISE,below+2):destination===PAD?PAD.y:ground+14;
  const delta=height-c.y;
  const v=Math.min(280,Math.sqrt(66*Math.abs(delta)),Math.abs(delta)*1.35+(c.guide==='land'?.85:0));
  return Math.sign(delta)*v;
}

/** One Shipyard systems step. The mobile tender vectors the drives and supplies
 * any missing lift or braking. Local pose never overwrites the orbital frame. */
export function stepAscent(f,{pose:c,plan,field},input={}) {
  f=c.loan??f;
  const target=steer(c,plan,field,input);
  // A loaned skiff coasts alongside the ship until the pilot starts down.
  const coasting=c.y===ORBIT && target===0;
  const gravity=coasting?0:plan.world==='mars'?3.71:10.6;
  c.air=field.air(c.x,c.y,c.z);
  const densityKgM3=c.air.densityKgM3*(1-smoothstep(c.y,1800,2800));
  const ship=vehicle(f.blueprint,f,{...c.air,densityKgM3,gravity,field:c.field,climbMS:c.vy-(target??0)});
  const {report}=ship,{massKg}=report;
  const idleLift=(report.contra?.liftN??0)/massKg;
  const drag=.5*densityKgM3*report.dragM2*c.vy*Math.abs(c.vy)/massKg;
  const guided=target!==null;
  const max=ship.drives.reduce((n,d)=>n+(d.b.rcsN?0:d.rated),0);
  const authority=clamp(max/massKg,22,40);
  const correction=clamp((target-c.vy)*4,-55,39)+gravity-idleLift+drag;
  // Inside the hover deadband the rollers trim the last drift without a fuel burn.
  const demand=guided?(Math.abs(correction)<.0001?0:correction):c.throttle*authority;
  const need=Math.max(0,demand);
  const throttle=max&&f.heat<.92?Math.min(1,need*massKg/max):0;
  const systems=runSystems(f,ship,{throttle},new Vector3(),new Vector3(),STEP);
  const {contra,recovery}=report;
  const lift=(contra?.liftN??0)/massKg;
  stress(f,ship,{loadRatio:0},systems,{heatKW:0},STEP);
  const thrust=systems.thrustN/massKg;
  c.tow=guided?demand-thrust-(lift-idleLift):Math.max(0,22*c.throttle-thrust);
  c.power=guided?clamp(need/authority,0,1):c.throttle;
  c.readings={...systems,contra,recovery};
  f.elapsed+=STEP;
  c.vy=clamp(c.vy+(thrust+c.tow+lift-gravity-drag)*STEP,-280,285);
  c.y=clamp(c.y+c.vy*STEP,c.floor,ORBIT);
  c.parkedOnPad=c.y===PAD.y && c.floor===PAD.y;
  if (c.y===ORBIT || c.y===c.floor) {
    c.vy=0;
    if (c.parkedOnPad && c.guide==='land') {
      Object.assign(c,PAD,{vx:0,vz:0,yaw:0,orbit:0,pitch:0});
      guideAscent(c,null);
    }
    if (c.y===ORBIT && c.loan && (!c.guide || c.guide==='orbit')) guideAscent(c,'hover');
  }
}
