import { MathUtils } from '../../src/vidgen/data/three/three.core.js';
import { ORBIT } from './universe-ascent.mjs';
import { range } from './universe-surface.mjs';

const {clamp,lerp,smoothstep,smootherstep}=MathUtils;
export const TERMINAL={x:-13.65,y:2.48,z:4};
export const TRAVEL=24;

export function atElevator(c,plan) {
  return c.view==='street' && !c.room && !c.lift && plan.report.port.elevator?.online &&
    range(c,TERMINAL)<10;
}

export function elevatorPose(plan,reduce=false) {
  if (!plan.report.port.elevator?.online) return null;
  const c={view:'elevator',...TERMINAL,yaw:0,pitch:0,zoom:1,look:'auto',held:false,seconds:0,direction:1};
  stepElevator(c,reduce?TRAVEL:0);
  return c;
}

export function stepElevator(c,dt) {
  if (c.held || !c.direction) return;
  c.seconds=clamp(c.seconds+c.direction*dt,0,TRAVEL);
  c.y=lerp(TERMINAL.y,ORBIT,smootherstep(c.seconds,0,TRAVEL));
  if (c.seconds===TRAVEL || !c.seconds && c.direction<0) c.direction=0;
}

// The gimballed window tracks the city, then the ring and finally the berth.
// A manual tilt is additive so it survives holding or reversing the trip.
export function elevatorPitch(c) {
  const p=c.seconds/TRAVEL,remaining=ORBIT-c.y;
  const port=Math.atan2(remaining+52,28);
  const city=lerp(.19,-1.06,smoothstep(p,0,.235));
  const planet=lerp(city,-.77,smoothstep(p,.235,.36));
  const approach=lerp(port,.095,smoothstep(p,.818,.992));
  const track=c.look==='port'?port:c.look==='planet'?planet:lerp(planet,approach,smoothstep(p,.425,.66));
  return clamp(track+c.pitch,-1.54,1.54);
}

// One complete up and down cycle with a brief turnaround at each platform.
export function climberPosition(t) {
  const leg=TRAVEL+4,phase=t%(2*leg);
  return smoothstep(Math.min(phase,2*leg-phase),2,leg-2);
}
