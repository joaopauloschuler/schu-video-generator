import { MathUtils } from '../../src/vidgen/data/three/three.core.js';
import { driver,park,reboard } from '../shared/vehicle-transfer.mjs';
import { STOPS,FORK,garage,range } from './universe-surface.mjs';
import { SPRINT_BOX } from '../../src/vidgen/data/web/modules/space-lake.js';

export { SPRINT_BOX };
const {clamp,lerp}=MathUtils;
const angle=x=>Math.atan2(Math.sin(x),Math.cos(x));
export const bearing=(a,b)=>Math.atan2(a.x-b.x,a.z-b.z);
export const parkingPose=({x,z,yaw})=>({x,z,yaw});
export const BOARD_RANGE=5;

const handling={
  rover:{speed:29,accel:11,brake:18,coast:9,turn:1.91,fade:.033},
  racer:{speed:46,accel:19,brake:25,coast:7,turn:2.23,fade:.032},
};
export const maxSpeed=id=>handling[id].speed;
export const atGate=(c,plan)=>c.view==='rover' && !c.route.length &&
  !c.speed && Math.abs(c.slip)<.01 && range(c,garage(plan))<3;

export function roverPose(plan,vehicleId='rover') {
  return {...driver('explorer',vehicleId),...garage(plan),view:'rover',yaw:0,pitch:-.19,zoom:1,
    orbit:vehicleId==='racer'?.62:0,look:0,
    speed:0,slip:0,travel:0,steer:0,stop:'lake',route:[],message:'',
    sprint:vehicleId==='racer'?{seconds:0,finished:false}:null,best:null};
}

export function returnToGate(c,plan) {
  if (c.view!=='rover') return;
  delete c.watch;
  delete c.braking;
  Object.assign(c,roverPose(plan,c.vehicleId),{best:c.best});
}

export function changeVehicle(c,plan) {
  if (!atGate(c,plan)) return;
  c.vehicleId=c.vehicleId==='rover'?'racer':'rover';
  returnToGate(c,plan);
}

export function cancelSprint(c) {
  if (!c.sprint?.finished) c.sprint=null;
}

export function guideRover(c) {
  cancelSprint(c);
  delete c.watch;
  const goal=STOPS[c.stop];
  const pastFork=c.z<FORK.z && Math.abs(angle(bearing(FORK,c)-bearing(FORK,goal)))<.16;
  c.route=pastFork||range(c,FORK)<8||range(c,goal)<15?[goal]:[FORK,goal];
}

function halt(c,message='') {
  c.speed=c.slip=c.steer=0;
  c.message=message;
  c.route=[];
}

function barrier(x,z,field,plan,radius) {
  if (z>plan.north-5) return 'North gate · Return to city';
  if (Math.max(Math.abs(x),Math.abs(z))>815) return 'Radio limit · Turn back';
  if (field.wet(x,z) && !field.frozenAt(x,z)) return 'Open water · Turn back';
  if (field.blocked?.(x,z,radius)) return 'Obstacle · Turn away';
  return '';
}

export function switchSeat(c,field,plan) {
  delete c.watch;
  if (c.parked) {
    const seat=reboard(c,range(c,c.parked),BOARD_RANGE);
    if (!seat) return;
    Object.assign(c,seat,{view:'rover',pitch:-.19,orbit:0,message:''});
  } else {
    cancelSprint(c);
    halt(c);
    for (const side of [1,-1,0,2]) {
      const direction=c.yaw+side*Math.PI/2;
      const x=c.x+3.6*Math.sin(direction),z=c.z+3.6*Math.cos(direction);
      if (barrier(x,z,field,plan,.4)) continue;
      Object.assign(c,park(c,parkingPose(c)),{view:'hike',x,z,pitch:-.085});
      return;
    }
    c.message='No room · Move to a clearing';
  }
}

// A new month can melt the ice or expand the city into the previous parking spot.
export function checkGround(c,field,plan) {
  if (barrier(c.x,c.z,field,plan,c.parked ? .4 : 1.55) ||
    c.parked && barrier(c.parked.x,c.parked.z,field,plan,1.55)) {
    delete c.watch;
    const id=c.parked?.vehicleId??c.vehicleId;
    Object.assign(c,roverPose(plan,id),{stop:id==='rover'?c.stop:'lake',best:c.best,message:'Recovered to north gate'});
  }
}

function traction(ice,air) {
  return ice?.32:air.weather==='Clear'?1:.78;
}

export function sprintCue(c,ice,air) {
  const {x,z,halfWidth,halfLength}=SPRINT_BOX;
  if (!c.sprint.seconds) return 'W / ↑ to start';
  if (c.z<z-halfLength) {
    if (c.speed>0) return 'Brake · S / ↓';
    return c.braking<0?'Release S to reverse':'Reverse · S / ↓';
  }
  if (Math.abs(c.x-x)>halfWidth) return c.x<x?'Steer right →':'← Steer left';
  const distance=c.z-z;
  if (c.speed<0) return distance<=halfLength?'Stop here · W / ↑':'Drive · W / ↑';
  if (c.braking>0) return 'Release W to drive';
  if (c.braking && c.speed>0) return 'Hold brake · S / ↓';
  if (distance<=halfLength) return 'Stop here · S / ↓';
  const stop=c.speed**2/(2*handling.racer.brake*traction(ice,air));
  // Leave a fifth of a second to lift off the accelerator and press the brake.
  const margin=distance-stop-.2*c.speed;
  if (margin<=0) return 'Brake · S / ↓';
  return c.speed>15?'Brake in '+Math.ceil(margin)+' m':'Park in '+Math.round(distance)+' m';
}

export function stepRover(c,field,plan,input,dt) {
  drive(c,field,plan,input,dt);
  const race=c.sprint;
  if (!race || (!race.seconds && !c.speed)) return;
  if (race.finished) {
    if (c.speed) c.sprint=null;
    return;
  }
  race.seconds+=dt;
  const {x,z,halfWidth,halfLength}=SPRINT_BOX;
  if (Math.abs(c.z-z)>halfLength || Math.abs(c.x-x)>halfWidth ||
      Math.hypot(c.speed,c.slip)>=.4 || (input.forward && !c.braking)) return;
  halt(c);
  race.finished=true;
  c.best=Math.min(c.best??Infinity,race.seconds);
}

/** World velocity in m/s, including sideways motion on ice. */
export function roverVelocity({yaw,speed,slip}) {
  const cos=Math.cos(yaw),sin=Math.sin(yaw);
  return {vx:cos*slip-sin*speed,vz:-sin*slip-cos*speed};
}

function drive(c,field,plan,input,dt) {
  let {forward,right}=input;
  if (forward||right) {
    delete c.watch;
    c.route=[];
    c.message='';
  }
  if (c.parked) {
    const speed=dt*7/Math.max(1,Math.hypot(forward,right));
    const x=c.x+speed*(Math.cos(c.yaw)*right-Math.sin(c.yaw)*forward);
    const z=c.z-speed*(Math.sin(c.yaw)*right+Math.cos(c.yaw)*forward);
    const wall=barrier(x,z,field,plan,.4);
    if (wall) c.message=wall;
    else if (range({x,z},c.parked)>2.52) Object.assign(c,{x,z});
    return;
  }
  const guided=c.route.length>0;
  const ice=field.wet(c.x,c.z);
  const air=field.air(c.x,field.height(c.x,c.z),c.z);
  const grip=traction(ice,air),profile=handling[c.vehicleId];
  const target=c.route[0];
  // Remember which direction is braking until release, even when backing into the box.
  c.braking=c.vehicleId==='racer' && (forward*c.speed<0 || c.braking===forward)?forward:0;
  let desired=c.braking?0:forward*(forward>0?profile.speed:11);
  if (guided) {
    const d=range(c,target);
    if (d<1.8) {
      c.route.shift();
      c.speed=c.slip=0;
      if (!c.route.length) halt(c,STOPS[c.stop].name);
      return;
    }
    const turn=angle(bearing(c,target)-c.yaw);
    right=clamp(-turn*2.9,-1,1);
    desired=Math.abs(turn)>.47?0:Math.min(27,Math.sqrt(21*grip*(d-1.5)));
    c.message='';
  }
  c.steer=lerp(c.steer,right,1-Math.exp(-11*dt));
  const yawRate=c.steer*(profile.turn-profile.fade*Math.abs(c.speed))*(.67+.33*grip);
  c.yaw-=yawRate*dt;
  c.look=Math.max(0,c.look-dt);
  if (!c.look && (Math.abs(c.speed)>1||right)) c.orbit*=Math.exp(-dt*3.8);
  // A low friction surface retains lateral momentum after a hard turn.
  const braking=desired*c.speed<0 || Math.abs(desired)<Math.abs(c.speed);
  const accel=dt*(braking?(forward||guided?profile.brake:profile.coast):profile.accel)*grip;
  c.speed+=clamp(desired-c.speed,-accel,accel);
  c.slip=(c.slip-yawRate*c.speed*dt)*Math.exp(-dt*(ice?2:18*grip));
  if (!c.speed && !c.slip) return;
  const {vx,vz}=roverVelocity(c);
  const dx=dt*vx,dz=dt*vz;
  const x=c.x+dx,z=c.z+dz;
  const wall=barrier(x,z,field,plan,1.55);
  if (wall) return halt(c,wall);
  c.travel+=Math.sign(c.speed)*Math.hypot(dx,dz,field.height(x,z)-field.height(c.x,c.z));
  Object.assign(c,{x,z});
}

export function aimRover(c,camera,aspect,field) {
  const narrow=clamp(1.32-aspect,0,.95),yaw=c.yaw+(c.parked?0:c.orbit);
  if (c.parked) camera.position.set(c.x,field.height(c.x,c.z)+1.77,c.z);
  else {
    const racing=c.vehicleId==='racer';
    const range=(racing?6.9+narrow*2.8:7.8+narrow*3.2)*c.zoom;
    const x=c.x+Math.sin(yaw)*range,z=c.z+Math.cos(yaw)*range;
    const y=Math.max(field.height(x,z)+1.12,field.height(c.x,c.z)+(racing?.57:1.2)+range*(.16-Math.tan(c.pitch)));
    camera.position.set(x,y,z);
  }
  camera.aspect=aspect;
  camera.fov=(c.parked?70:57)+narrow*17;
  camera.rotation.set(c.pitch,yaw,0,'YXZ');
  camera.updateProjectionMatrix();
  camera.updateMatrixWorld();
}
