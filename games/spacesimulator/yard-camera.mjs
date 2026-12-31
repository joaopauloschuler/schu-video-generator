import { Box3, MathUtils, Matrix4, Object3D, Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { bounds, frameCamera, placeBlock } from './yard-spatial.mjs';
import { centre } from './yard-docking.mjs';
import { PAD, flightFloor } from './yard-launch.mjs';
import { RUNWAY_Z } from './yard-glide.mjs';

export const VIEW_NAMES = Object.freeze({
  chase:'Chase', pilot:'Pilot cockpit', orbit:'Free orbit', cinematic:'Cinematic',
  formation:'Formation', flyby:'Flyby', ground:'Ground tracking', map:'Orbital map',
});
export const VIEWS = Object.freeze(Object.keys(VIEW_NAMES));

/** Only Earth test sites provide launch coordinates and an orbital coast. */
export function flightViews(f) {
  return VIEWS.filter(name => {
    if (name==='ground') return f.site==='runway' || f.site==='pad';
    if (name==='map') return !!f.site;
    return true;
  });
}

export function groundInRange(f) {
  const [x,y,z] = f.position;
  return Math.hypot(x-(f.site==='pad' ? PAD.x : 0),y,z-RUNWAY_Z)<5500;
}

const orbitHome = new Vector3(1,.65,-1.12).normalize();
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
    // Fit the entire sweep without zooming in and out during a manoeuvre.
    const envelope = bounds(bp);
    for (const p of bp.parts) if (p.type==='swingWing') {
      for (const sweep of [.33,.67,1]) {
        const panel = bounds({parts:[p]},sweep);
        envelope.union(panel);
        shapes.push(panel);
      }
    }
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
    hulls.set(bp,{ shapes, eye, chutes, box:envelope });
  }
  return hulls.get(bp);
}

// The tripod stays in world coordinates. The scene translates around the grid origin.
function trackingCamera(camera,floorAt) {
  const anchor = new Vector3(), origin = new Vector3(), centre = new Vector3();
  const direction = new Vector3(), side = new Vector3();
  let range = 0, previous;
  return (f,ground,box,attitude,windowFraction) => {
    origin.fromArray(f.position);
    box.getCenter(centre).applyQuaternion(attitude);
    const span = box.getSize(direction).length();
    const distance = camera.position.subVectors(anchor,origin).distanceTo(centre);
    if (ground) {
      if (f.site==='pad') anchor.set(PAD.x+11,PAD.height+3,PAD.z+32);
      else anchor.set(39,3,RUNWAY_Z-22);
      range = 0;
    } else if (!range || f.elapsed<previous || distance>range || distance<span) {
      const speed = direction.fromArray(f.velocity).length();
      if (speed<.1) direction.set(0,0,-1).applyQuaternion(attitude);
      else direction.normalize();
      side.crossVectors(direction,camera.up);
      if (side.lengthSq()<.001) side.set(1,0,0);
      const atmosphere = f.environment==='air' && f.position[1]<58000;
      const lead = MathUtils.clamp(speed*1.5,span*3,atmosphere ? 1400 : 12000);
      anchor.copy(origin).add(centre).addScaledVector(direction,lead)
        .addScaledVector(side.normalize(),lead*.52);
      anchor.y += lead*.15;
      if (f.environment==='air') anchor.y = Math.max(anchor.y,floorAt(f,anchor.x-origin.x,anchor.z-origin.z)+3);
      range = lead*1.8;
    }
    previous = f.elapsed;
    camera.position.subVectors(anchor,origin);
    camera.lookAt(centre);
    const metres = camera.position.distanceTo(centre);
    // A telephoto lens keeps orbital-speed passes readable. Let the ship
    // grow in the frame as it approaches the camera.
    const coverage = ground ? .3 : .42*Math.min(1,Math.sqrt(.35*range/metres));
    camera.zoom = 2*coverage*windowFraction*metres*Math.tan(MathUtils.degToRad(camera.fov/2))/span;
    camera.near = MathUtils.clamp(metres*.04,.08,500);
  };
}

/** Frame the hull in body coordinates or track it from a world position. Insets are CSS pixels. */
export function flightCamera(camera,floorAt=flightFloor) {
  const back = new Vector3(), target = new Vector3(), point = new Vector3();
  const attitude = new Quaternion(), inverse = new Quaternion();
  const transform = new Matrix4(), turn = new Quaternion(), unit = new Vector3(1,1,1);
  const suit = new Box3(), extent = new Vector3(2.3,2.35,2.3);
  const shapes = [], visitors = [];
  const track = trackingCamera(camera,floorAt);
  return function aim(f, view, width, height, {
    left=0, right=0, top=0, bottom=0, orbit=orbitHome, nearby=[], targetBox, time=f.elapsed,
    yaw=0, pitch=0, zoom=1,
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
    if (view==='flyby' || view==='ground') {
      track(f,view==='ground' && groundInRange(f),main.box,attitude,Math.min(wide,tall)/height);
      const lens = Math.max(1,camera.zoom);
      camera.rotateY(-yaw/lens).rotateX(pitch/lens);
      camera.zoom *= zoom;
      camera.setViewOffset(width,height,(right-left)/2,(bottom-top)/2,width,height);
      camera.updateMatrixWorld();
      return;
    }
    if (pilot) {
      camera.position.copy(main.eye);
      camera.rotation.set(pitch-(air ? .09 : 0),-yaw,0,'YXZ');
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

      if (yaw || pitch) {
        back.normalize().applyAxisAngle(camera.up,yaw);
        const elevation = Math.asin(MathUtils.clamp(back.dot(camera.up),-1,1));
        const limit = Math.PI/2-.02;
        const tilt = MathUtils.clamp(elevation+pitch,-limit,limit)-elevation;
        back.applyAxisAngle(point.crossVectors(camera.up,back).normalize(),-tilt);
      }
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
    const floor = air ? floorAt(f,camera.position.x,camera.position.z) : 0;
    if (air && camera.position.y+f.position[1]<floor+.3) {
      camera.position.y = floor+.3-f.position[1];
      if (!pilot) {
        camera.up.applyQuaternion(attitude);
        camera.lookAt(target.applyQuaternion(attitude));
      }
    }
    camera.zoom = zoom;
    camera.setViewOffset(width,height,(right-left)/2,(bottom-top)/2,width,height);
    camera.updateMatrixWorld();
  };
}
