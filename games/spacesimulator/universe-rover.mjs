import { MathUtils } from '../../src/vidgen/data/three/three.core.js';
import { driver,park,reboard } from '../shared/vehicle-transfer.mjs';
import { STOPS,FORK,garage,range } from './universe-surface.mjs';

const {clamp,lerp}=MathUtils;
const angle=x=>Math.atan2(Math.sin(x),Math.cos(x));
export const bearing=(a,b)=>Math.atan2(a.x-b.x,a.z-b.z);
export const parkingPose=({x,z,yaw})=>({x,z,yaw});
export const BOARD_RANGE=5;

export function roverPose(plan) {
  return {...driver('explorer','rover'),...garage(plan),view:'rover',yaw:0,pitch:-.19,zoom:1,orbit:0,look:0,
    speed:0,slip:0,travel:0,steer:0,stop:'lake',route:[],message:''};
}

export function guideRover(c) {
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
    Object.assign(c,roverPose(plan),{stop:c.stop,message:'Recovered to north gate'});
  }
}

export function stepRover(c,field,plan,input,dt) {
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
  const grip=ice?.32:air.weather==='Clear'?1:.78;
  const target=c.route[0];
  let desired=forward*(forward>0?29:11);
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
  const yawRate=c.steer*(1.91-.033*Math.abs(c.speed))*(.67+.33*grip);
  c.yaw-=yawRate*dt;
  c.look=Math.max(0,c.look-dt);
  if (!c.look && (Math.abs(c.speed)>1||right)) c.orbit*=Math.exp(-dt*3.8);
  // A low friction surface retains lateral momentum after a hard turn.
  const braking=desired*c.speed<0 || Math.abs(desired)<Math.abs(c.speed);
  const accel=dt*(braking?(forward||guided?18:9):11)*grip;
  c.speed+=clamp(desired-c.speed,-accel,accel);
  c.slip=(c.slip-yawRate*c.speed*dt)*Math.exp(-dt*(ice?2:18*grip));
  if (!c.speed && !c.slip) return;
  const dx=dt*(Math.cos(c.yaw)*c.slip-Math.sin(c.yaw)*c.speed);
  const dz=-dt*(Math.sin(c.yaw)*c.slip+Math.cos(c.yaw)*c.speed);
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
    const range=(7.8+narrow*3.2)*c.zoom;
    const x=c.x+Math.sin(yaw)*range,z=c.z+Math.cos(yaw)*range;
    const y=Math.max(field.height(x,z)+1.12,field.height(c.x,c.z)+1.2+range*(.16-Math.tan(c.pitch)));
    camera.position.set(x,y,z);
  }
  camera.aspect=aspect;
  camera.fov=(c.parked?70:57)+narrow*17;
  camera.rotation.set(c.pitch,yaw,0,'YXZ');
  camera.updateProjectionMatrix();
  camera.updateMatrixWorld();
}
