import { createRacer,createRover,finishMarkers } from 'vidgen/space-rover';
import { cabinArt } from 'vidgen/space-cabin';
import { SPRINT_BOX } from './universe-rover.mjs';
import { garage } from './universe-surface.mjs';

export function roverView(scene,art,plan,field,uniforms) {
  const dock=garage(plan),options={height:field.height,glow:art.glow,offworld:plan.world!=='earth'};
  let model,vehicleId,kit,finish;
  function releaseModel() {
    model?.object.removeFromParent();
    model?.dispose();
  }
  function dispose() {
    releaseModel();
    finish?.removeFromParent();
    kit?.dispose();
  }
  function update(c,day) {
    const moving=c.view==='rover';
    const pose=c.parked??(moving?c:dock);
    const {x,z,yaw=0}=pose,id=pose.vehicleId??'rover';
    if (vehicleId!==id) {
      releaseModel();
      vehicleId=id;
      model=id==='racer'?createRacer(options):createRover(options);
      scene.add(model.object);
    }
    if (c.sprint && !finish) {
      kit=cabinArt();
      finish=finishMarkers(kit,field.height,SPRINT_BOX);
      scene.add(finish);
    }
    if (finish) finish.visible=!!c.sprint && moving;
    model.update(0,{x,z,yaw,travel:c.travel??0,steer:moving?c.steer:0,speed:moving?c.speed:0});
    uniforms.lamps.value.set(x,z,-Math.sin(yaw),-Math.cos(yaw));
    uniforms.power.value=(moving||c.parked?1:.2)*(1-day*.93);
  }
  return {get root() { return model?.object; },dispose,update};
}
