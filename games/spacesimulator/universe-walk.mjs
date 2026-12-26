import { route } from './universe-hull.mjs';

const clamp = (n,limit) => Math.min(limit,Math.max(-limit,n));
const wrap = a => Math.atan2(Math.sin(a),Math.cos(a));
const center = [0,0,0];
const stop = p => p.velocity.fill(0);

export function look(p,yaw,pitch) {
  p.yaw = wrap(p.yaw+yaw);
  p.pitch = clamp(p.pitch+pitch,Math.PI*.499);
}

export function face(p,[x,y,z]) {
  p.yaw = x || z ? Math.atan2(-x,-z) || 0 : 0;
  p.pitch = Math.asin(clamp(y,1));
}

function direction(p,{right=0,up=0,forward=0},level=false) {
  const c = Math.cos(p.yaw), s = Math.sin(p.yaw);
  const pitch = level ? 0 : p.pitch;
  const f = forward*Math.cos(pitch);
  return [c*right-s*f,up+forward*Math.sin(pitch),-c*f-s*right];
}

export function grab(p) {
  if (p.ring) {
    if (p.offset[1]===0) p.velocity[1]=1.54;
  } else if (Math.hypot(...p.velocity)>.001) stop(p);
  else p.velocity=direction(p,{forward:1.72});
}

// The central free volume is surrounded by six narrower passageways. Once
// inside a jamb, constrain transverse movement until the far room opens up.
export const WALK_LIMIT = .45, PASSAGE = .30;
export function traverse(p,room,closed,dt) {
  const q=p.offset, v=p.velocity;
  for (let i=0;i<3;i++) {
    const next=q[i]+v[i]*dt;
    const side=Math.sign(next);
    const tight = q.some((n,k) => k!==i && Math.abs(n)>WALK_LIMIT);
    const door = Math.abs(next)>WALK_LIMIT && !q.some((n,k) => k!==i && Math.abs(n)>PASSAGE) &&
      room.doors.find(d => d.normal[i]===side && !closed.includes(d.id));
    const limit = tight ? PASSAGE : WALK_LIMIT;
    if (!door && Math.abs(next)>limit) {
      q[i]=side*limit;
      v[i]=0;
    } else {
      q[i]=next;
      // A stopped player exactly on the shared plane belongs to the last
      // room entered. Cross only on motion out of that room.
      if (Math.abs(next)>=1 && v[i]*side>0) {
        q[i]-=side*2;
        return door.to;
      }
    }
  }
}

export function drift(p,room,closed,input,dt) {
  const thrust=direction(p,input);
  const delta=dt*3.7/Math.max(1,Math.hypot(...thrust));
  const v=p.velocity;
  for (let i=0;i<3;i++) v[i]+=thrust[i]*delta;
  const speed=Math.hypot(...v);
  if (input.brake) stop(p);
  else if (speed>2.5) for (let i=0;i<3;i++) v[i]*=2.5/speed;
  return traverse(p,room,closed,dt);
}

export function guide(hull,p,to,closed) {
  const path=route(hull,p.room,to,{closed:new Set(closed)});
  return path.length ? {path,to,index:0} : null;
}

/** Travel between centers, including the one in the starting room. Turns
 * stay clear of the furniture even when starting halfway through a shaft. */
export function follow(hull,p,trip,closed,dt) {
  const here = hull.byId.get(p.room);
  const target = hull.byId.get(trip.path[trip.index]);
  const delta = target.center.map((n,i) => n-here.center[i]-p.offset[i]);
  const distance=Math.hypot(...delta);
  if (distance<.002) {
    stop(p);
    p.offset=[...center];
    if (trip.index===trip.path.length-1) return {arrived:true};
    trip.index++;
    return {};
  }
  const i = trip.path.indexOf(p.room);
  const next=trip.path[i+1];
  if (next && here.doors.some(d => d.to===next && closed.includes(d.id))) {
    stop(p);
    return {blocked:true};
  }
  const speed=Math.min(3.4,Math.hypot(...p.velocity)+dt*13,distance/dt);
  p.velocity=delta.map(n => n*speed/distance);
  const axis = here.doors.find(d => d.to===next)?.normal;
  if (axis) {
    if (!axis[1]) p.yaw+=clamp(wrap(Math.atan2(-axis[0],-axis[2])-p.yaw),dt*4.7);
    p.pitch+=clamp(axis[1]*1.14-p.pitch,dt*3.5);
  } else if (['science','greenhouse','habitat','cargo','airlock'].includes(here.type)) {
    // The equipment is between the doors. Turn into the nearest bay as
    // we cross the final sill instead of stopping facing an empty port.
    trip.aim ??= Math.round(p.yaw/(Math.PI/2))*(Math.PI/2)+.691;
    p.yaw+=clamp(wrap(trip.aim-p.yaw),dt*3.2);
    p.pitch+=clamp(.064-p.pitch,dt*4.5);
  }
  return {to:traverse(p,here,closed,dt)};
}

// An enlarged rotating frame for the four-spoke habitat. Local coordinates
// are span, height above the walkway, and arc length. +Z motion follows
// the curve, independent of the hull's attitude or the player's heading.
export const RADIUS=8.6, OMEGA=.62;
const SPOKE=RADIUS*Math.PI/2, LIFT=RADIUS-.94, LIFT_SPEED=3.6;
// The powered lift is the only motion with this upward speed. A saved
// jump still follows its normal arc when returning to the gravity deck.
export const ridingLift=p => p.ring && p.velocity[1]===LIFT_SPEED;
export const gravity=p => OMEGA**2*(RADIUS-p.offset[1]);
export const spokeDistance=p => p.offset[2]-SPOKE*Math.round(p.offset[2]/SPOKE);
export function boardRing(p) {
  p.ring=true;
  p.offset=[0,LIFT,0];
  p.velocity=[0,-1.4,0];
  p.pitch=-1;
  p.yaw=0;
}

export function walkRing(p,input,dt,returning=false) {
  const v=p.velocity, q=p.offset;
  const away=spokeDistance(p);
  const lift = returning && Math.abs(away)<.04 && Math.abs(q[0])<.04;
  if (lift) {
    q[0]=0;
    q[2]-=away;
    v[0]=v[2]=0;
    v[1]=LIFT_SPEED;
    p.pitch+=clamp(1-p.pitch,dt*2.6);
    q[1]+=dt*v[1];
    if (q[1]>=LIFT) {
      Object.assign(p,{ring:false,offset:[...center],velocity:[...center],pitch:0,yaw:0});
      return true;
    }
    return false;
  }
  const dropping=q[1]>.46 || v[1]<-1.8;
  if (dropping) {
    p.pitch+=clamp(-Math.min(1,q[1]*.24)-p.pitch,dt*2);
    v[1]=Math.min(0,v[1]);
    v[0]=v[2]=0;
  } else if (returning) {
    v[0]=clamp(-q[0]/dt,1.6);
    v[2]=clamp(-away/dt,2.95);
  } else if (q[1]===0) {
    const d=direction(p,input,true);
    d[2]*=-1; // Positive arc runs along the camera’s forward (−Z) tangent.
    const speed=input.brake ? 0 : 2.3/Math.max(1,Math.hypot(...d));
    for (const i of [0,2]) v[i]+=clamp(d[i]*speed-v[i],dt*12);
  }
  v[1]=Math.max(-3.6,v[1]-dt*gravity(p));
  q[1]=Math.max(0,q[1]+v[1]*dt);
  if (!q[1]) v[1]=0;
  q[0]=clamp(q[0]+v[0]*dt,.61);
  if (Math.abs(q[0])===.61) v[0]=0;
  q[2]=wrap((q[2]+v[2]*dt)/RADIUS)*RADIUS;
  return false;
}
