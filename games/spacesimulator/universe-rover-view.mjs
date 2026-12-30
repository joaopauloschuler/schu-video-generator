import { createRover } from 'vidgen/space-rover';
import { garage } from './universe-surface.mjs';

export function roverView(scene,art,plan,field,uniforms) {
  const dock=garage(plan),rover=createRover({height:field.height,glow:art.glow});
  scene.add(rover.object);
  return {root:rover.object,dispose:rover.dispose,update(c,day) {
    const moving=c.view==='rover';
    const {x,z,yaw=0}=c.parked??(moving?c:dock);
    rover.update(0,{x,z,yaw,travel:c.travel??0,steer:moving?c.steer:0,speed:moving?c.speed:0});
    uniforms.lamps.value.set(x,z,-Math.sin(yaw),-Math.cos(yaw));
    uniforms.power.value=(moving||c.parked?1:.2)*(1-day*.93);
  }};
}
