import { createRacer,createRover } from 'vidgen/space-rover';
import { cabinArt,both,ink,amber,cyan,lamp } from 'vidgen/space-cabin';
import { SPRINT_BOX } from './universe-rover.mjs';
import { garage } from './universe-surface.mjs';

function finishMarkers(kit,height) {
  const {x,z,halfWidth,halfLength}=SPRINT_BOX;
  return kit.build('Glass Lake finish',({box,sign})=>{
    const far=z-halfLength,near=z+halfLength;
    const top=Math.max(...both.map(s=>height(x+s*halfWidth,far)))+4.4;
    for (const s of both) {
      const edge=x+s*halfWidth,y=height(edge,far);
      box(amber,[.23,top-y,.23],[edge,(top+y)/2,far]);
      box(ink,[.24,1,.24],[edge,y+.5,far]);
      for (let i=0;i<4;i++) for (let j=0;j<3;j++) {
        box((i+j)%2?ink:lamp,[.46,.46,.12],[edge-s*(i+.5)*.46,top+.46-.46*j,far+.13]);
      }
      for (let i=far;i<near;i++) box(i%2?cyan:ink,[.24,.16,.91],[edge,height(edge,i+.5)+.06,i+.5]);
    }
    sign('PARK TO FINISH',2*halfWidth-3.68,1.38,[x,top,far+.13]);
    for (let i=-halfWidth;i<halfWidth;i+=.5) for (const end of [near,far]) {
      box(amber,[.51,.12,.21],[x+i+.25,height(x+i+.25,end)+.055,end]);
    }
  });
}

export function roverView(scene,art,plan,field,uniforms) {
  const dock=garage(plan),options={height:field.height,glow:art.glow};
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
      finish=finishMarkers(kit,field.height);
      scene.add(finish);
    }
    if (finish) finish.visible=!!c.sprint && moving;
    model.update(0,{x,z,yaw,travel:c.travel??0,steer:moving?c.steer:0,speed:moving?c.speed:0});
    uniforms.lamps.value.set(x,z,-Math.sin(yaw),-Math.cos(yaw));
    uniforms.power.value=(moving||c.parked?1:.2)*(1-day*.93);
  }
  return {get root() { return model?.object; },dispose,update};
}
