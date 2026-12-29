import { Box3, MathUtils, Matrix4, Object3D, Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { bounds, frameCamera, placeBlock } from './yard-spatial.mjs';
import { centre } from './yard-docking.mjs';
import { surfaceHeight } from './yard-launch.mjs';

export const VIEWS = Object.freeze(['chase','pilot','orbit','cinematic','formation']);
const hulls = new WeakMap();

function hull(bp) {
  if (!hulls.has(bp)) {
    // Deployed hardware follows the mounting block's rotation and scale.
    const pose = new Object3D();
    function mountedBox(part, min, max) {
      placeBlock(pose,part).updateMatrix();
      return new Box3(min,max).applyMatrix4(pose.matrix);
    }
    const shapes = bp.parts.map(p => {
      if (p.type==='gear') return mountedBox(p,new Vector3(-.8,-1.5,-.8),new Vector3(.8,.8,.8));
      const box = bounds({ parts:[p] });
      if (p.type==='dock') box.expandByScalar(.2);
      return box;
    });
    const chutes = bp.parts.filter(p => p.type==='parachute').map(p => ({
      id:p.id, box:mountedBox(p,new Vector3(-3,5,-3),new Vector3(3,6.5,3)),
    }));
    const eye = centre(bp.parts.find(p => p.id===bp.root));
    // Periscope just above the command block, looking along the flight axis.
    for (const box of shapes) {
      if (box.min.z<=eye.z && box.min.x<eye.x+.2 && box.max.x>eye.x-.2) {
        eye.y = Math.max(eye.y,box.max.y+.25);
      }
    }
    hulls.set(bp,{ shapes, eye, chutes, box:bounds(bp) });
  }
  return hulls.get(bp);
}

/** Frame the hull in body coordinates, then roll with the ship. Insets are CSS pixels. */
export function flightCamera(camera) {
  const back = new Vector3(), target = new Vector3(), point = new Vector3();
  const attitude = new Quaternion(), inverse = new Quaternion();
  const transform = new Matrix4(), turn = new Quaternion(), unit = new Vector3(1,1,1);
  const suit = new Box3(), extent = new Vector3(2.3,2.35,2.3);
  const shapes = [], visitors = [];
  return function aim(f, view, width, height, {
    left=0, right=0, top=0, bottom=0, orbit, nearby=[], targetBox, time=f.elapsed,
  } = {}) {
    const air = f.environment==='air', pilot = view==='pilot' && !f.eva;
    const main = hull(f.blueprint);
    attitude.fromArray(f.quaternion);
    const aspect = width/height;
    const wide = Math.max(width*.25, width-left-right), tall = Math.max(height*.25, height-top-bottom);
    camera.fov = MathUtils.radToDeg(2*Math.atan((pilot ? .63 : air ? .47 : .39)/Math.max(.56,Math.min(1,aspect))));
    camera.up.set(0,1,0);
    camera.zoom = 1;
    camera.near = .08;
    if (pilot) {
      camera.position.copy(main.eye);
      camera.rotation.set(air ? -.09 : 0,0,0);
    } else {
      shapes.length = 0;
      shapes.push(...main.shapes);
      if (f.chute) for (const {id,box} of main.chutes) if (f.health[id]) shapes.push(box);
      if (f.eva) shapes.push(suit.setFromCenterAndSize(point.fromArray(f.eva.position),extent));
      if (view==='formation') {
        inverse.copy(attitude).invert();
        let i = 0;
        for (const {flight} of nearby) {
          if (flight===f) continue;
          const offset = point.fromArray(flight.position).sub(back.fromArray(f.position)).applyQuaternion(inverse);
          turn.fromArray(flight.quaternion).premultiply(inverse);
          transform.compose(offset,turn,unit);
          const box = visitors[i++] ??= new Box3();
          shapes.push(box.copy(hull(flight.blueprint).box).applyMatrix4(transform));
        }
        if (targetBox && !targetBox.isEmpty()) {
          // The mission target stays in the inertial frame as the pilot turns.
          const box = visitors[i] ??= new Box3();
          transform.makeRotationFromQuaternion(inverse);
          shapes.push(box.copy(targetBox).translate(point.fromArray(f.position).negate()).applyMatrix4(transform));
          back.set(.61,.36,1).applyQuaternion(inverse);
        } else back.set(1,.53,.3);
      } else if (view==='orbit') {
        back.copy(orbit);
      } else if (view==='cinematic') {
        const azimuth = 1.1 + time*.154;
        back.set(Math.sin(azimuth),.32+.18*Math.cos(time*.24),Math.cos(azimuth));
      } else if (f.site==='pad') {
        // Looking along the tail of a vertical vehicle would bury the camera under the stand.
        inverse.copy(attitude).invert();
        camera.up.applyQuaternion(inverse);
        back.set(.58,.45,1).applyQuaternion(inverse);
      } else if (air && targetBox && !targetBox.isEmpty()) {
        // Stay behind the runway heading through the nose-down transition to glide.
        const slope = MathUtils.clamp(f.position[1]*.002,.03,.2);
        back.set(.12,slope,1).applyQuaternion(inverse.copy(attitude).invert());
      } else if (air) {
        const space = f.altitudeGravity ? MathUtils.smoothstep(f.position[1],20000,110000) : 0;
        back.set(.31+.25*space,.265+.17*space,1);
      } else back.set(.64,.45,1);

      // Leave the horizon visible around the craft and preserve touch targets in portrait.
      const coverage = view==='cinematic' ? .74 : .83;
      camera.aspect = Math.min(wide,width*(aspect<1 ? .96 : .8)) / (tall*coverage);
      camera.zoom = height/(tall*coverage);
      frameCamera(camera,target,main.box,back,shapes);
      camera.zoom = 1;
      if (view==='orbit') camera.position.sub(target).multiplyScalar(orbit.length()).add(target);
      if (air) camera.near = MathUtils.clamp(camera.position.distanceTo(target)*.17,.1,4);
    }
    camera.position.applyQuaternion(attitude);
    camera.quaternion.premultiply(attitude);
    const floor = f.site ? surfaceHeight(f.position[0]+camera.position.x,f.position[2]+camera.position.z) : 0;
    if (air && camera.position.y+f.position[1]<floor+.3) {
      camera.position.y = floor+.3-f.position[1];
      if (!pilot) {
        camera.up.applyQuaternion(attitude);
        camera.lookAt(target.applyQuaternion(attitude));
      }
    }
    camera.setViewOffset(width,height,(right-left)/2,(bottom-top)/2,width,height);
    camera.updateMatrixWorld();
  };
}
