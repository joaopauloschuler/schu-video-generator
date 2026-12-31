import * as THREE from "three";
import { plane } from "vidgen/space-plane";
import { clamp, smoothstep } from "vidgen/music-time";
import { surfacePoint } from "vidgen/planet-engine";
import { flightLights, contactShadow } from "./planet-flight.js";

/** Chase a powered-lift skiff. Supply lift above ground in metres, pitch and bank in radians. */
export function createAircraft(world) {
  const craft = plane("skiff",{seed:17, scheme:"paint", accent:0xee5424});
  flightLights(craft);
  const object = new THREE.Group(), shadow = contactShadow(world);
  object.add(craft.object,shadow.mesh);
  function update(frame,camera,{yaw = 0,pitch = 0,zoom = 1} = {}) {
    const {lift,speed,bank} = frame;
    const up = new THREE.Vector3(...frame.up), nose = new THREE.Vector3(...frame.forward);
    const left = up.clone().cross(nose);
    const ground = surfacePoint(frame.up,0,world);
    object.position.copy(ground).addScaledVector(up,lift-craft.anchors.ground+.04);
    object.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(left,up,nose));
    craft.object.rotation.set(-frame.pitch,0,bank);
    craft.update(frame.seconds,{gear:smoothstep(35,6,lift),throttle:.32*speed/165,
      controls:{elevon:-32*frame.pitch,roll:14*bank,rudder:-8*bank}});
    shadow.update({...frame,altitude:lift},ground,left.clone().negate(),nose);
    if (shadow.mesh.visible) {
      shadow.mesh.position.sub(object.position).applyQuaternion(object.quaternion.clone().invert());
      shadow.mesh.quaternion.copy(object.quaternion).invert();
      shadow.mesh.position.y += .04;
    }
    if (!camera) return;
    const tilt = clamp(.24+pitch+smoothstep(12,150,lift)*.13,-.14,1.48);
    const range = 33*Math.max(1,1/camera.aspect)/zoom;
    const aim = object.position.clone().addScaledVector(up,1.8).addScaledVector(nose,4);
    camera.position.copy(aim).addScaledVector(left,-range*Math.cos(tilt)*Math.sin(yaw))
      .addScaledVector(nose,-range*Math.cos(tilt)*Math.cos(yaw)).addScaledVector(up,range*Math.sin(tilt));
    const floor = world.radius+world.height(camera.position.clone().normalize().toArray())+1.5;
    if (camera.position.length() < floor) camera.position.setLength(floor);
    camera.up.copy(up);
    camera.lookAt(aim);
  }
  function dispose() {
    object.removeFromParent();
    craft.dispose();
    shadow.dispose();
  }
  return {object,update,dispose};
}
