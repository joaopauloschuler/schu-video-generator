// Depth measured in metres below the local sea surface or Europa's ice base.
import * as THREE from "three";
import {rigEnvironment} from "vidgen/space-craft";
import {clamp, rng, smoothstep} from "vidgen/music-time";
import {createSurveyROV} from "vidgen/space-rov";
import {marineSnow, waterOptics} from "vidgen/space-water";
import {advance} from "./planet-surface.js";
import {createSeabed} from "./planet-seabed.js";

function marker() {
  const group = new THREE.Group();
  const ring = new THREE.Mesh(new THREE.TorusGeometry(.94,.045,8,40),new THREE.MeshBasicMaterial({color:0x8dffff}));
  ring.rotation.x = Math.PI/2;
  const cable = new THREE.Mesh(new THREE.CylinderGeometry(.035,.035,4,8),new THREE.MeshBasicMaterial({color:0xffc72f}));
  cable.position.y = 2;
  group.add(ring,cable);
  return group;
}

function chase(camera, yaw, frame, {pitch=0, zoom=1}) {
  const {world,depth,up,forward} = frame;
  const right = new THREE.Vector3(...forward).cross(new THREE.Vector3(...up));
  const back = new THREE.Vector3(...forward).negate();
  const tilt = clamp(.09+pitch,-.87,1.4);
  const range = 5.9*Math.max(1,.68/camera.aspect)/zoom;
  const direction = new THREE.Vector3(Math.sin(yaw),0,Math.cos(yaw));
  const tangent = back.multiplyScalar(direction.z).addScaledVector(right,direction.x).toArray();
  let span = range*Math.cos(tilt), lift = Math.min(depth-.95,range*Math.sin(tilt));
  // Check the sight line as well as the camera when looking across sloping banks.
  const radius = world.radius-(world.iceThickness ?? 0)-depth;
  for (let i=1; i<=8; i++) {
    const u = i/8;
    const point = advance(up,tangent,span*u,radius).up;
    const column = world.oceanDepth ? world.oceanDepth(point) : world.depth(point);
    const rise = (depth-column+1.06)/u;
    if (rise > depth-.95) {
      span *= (i-1)/8;
      break;
    }
    lift = Math.max(rise,lift);
  }
  return {span,lift};
}

/** Render the returned scene instead of the globe while submerged. Bore is a unit direction. */
export function createOcean(world,renderer) {
  const scene = new THREE.Scene(), rov = createSurveyROV();
  const optical = waterOptics(rov.lamps,rov.axes);
  const {uniforms} = optical;
  uniforms.entrance = {value:new THREE.Vector2()};
  uniforms.daylight = {value:1};
  const bed = createSeabed(world,scene,uniforms);
  const snow = new THREE.Group(), borehole = marker();
  marineSnow(snow,uniforms,rng(world.seed));
  const key = new THREE.DirectionalLight(0xd7faff,2.5);
  key.position.set(-3,5,2);
  scene.add(key,new THREE.HemisphereLight(0xc7ffff,0x3971a9,1.5),snow,borehole,rov.object);
  rigEnvironment(renderer,scene);

  function update(frame, bore, camera, view={}, {seconds=0,focal=400,day=1}={}) {
    const {speed,steer,depth,ice} = frame;
    const {center,hole,yaw} = bed.update(frame,bore);
    const side = view.yaw ?? 0;
    const {span,lift} = chase(camera,side,frame,view);
    camera.position.set(span*Math.sin(yaw+side),lift,span*Math.cos(yaw+side)).add(center);
    camera.up.set(0,1,0);
    camera.lookAt(center);
    const column = world.oceanDepth ? world.oceanDepth(frame.up) : world.depth(frame.up);
    const pitch = -.18-.22*smoothstep(10,1.5,column-depth);
    rov.update(seconds,{...center,yaw,pitch,speed,roll:steer*.07});
    borehole.visible = Boolean(ice) && center.distanceTo(hole) < 36;
    borehole.position.copy(hole).y = -.8;
    uniforms.daylight.value = ice ? .17 : .06+.94*day*Math.exp(-depth/52);
    optical.update({elapsed:seconds},focal);
  }
  function dispose() {
    bed.dispose();
    rov.dispose();
    uniforms.field.value.dispose();
    for (const group of [snow,borehole]) group.traverse(node => {
      node.geometry?.dispose();
      node.material?.dispose();
    });
    scene.clear();
  }
  return {scene, update, dispose};
}
