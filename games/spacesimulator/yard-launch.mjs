import { Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { orient } from './yard-grid.mjs';
import { foilPoint, sailplanePlans, wingPoints } from './yard-wings.mjs';
import { isSailplane } from './yard-catalog.mjs';
import { AIR_RATE } from './pilot-input.mjs';
import { STEP } from './flight.mjs';
import { PAD, RUNWAY_Z, surfaceHeight } from '../../src/vidgen/data/web/modules/planet-shipyard.js';

export { PAD, surfaceHeight };

// Keep terrain and its tile caches out of saved flights and replay frames.
const surfaces = new WeakMap();

export function setFlightSurface(f,floor) {
  if (floor) surfaces.set(f,floor);
  else surfaces.delete(f);
}

export function flightFloor(f,dx,dz) {
  const floor = surfaces.get(f);
  if (floor) return floor(f,dx,dz);
  return f?.site ? surfaceHeight(f.position[0]+dx,f.position[2]+dz) : 0;
}

/** Choose a test environment without changing the design or the specialist flight defaults. */
export function siteEnvironment(site) {
  if (site==='orbit') return 'orbit';
  if (site==='runway' || site==='pad') return 'air';
  throw new Error('Choose orbit, runway or launchpad.');
}

const panelSamples = new WeakMap();

// Share the rendered dihedral, sweep and mirror plane. Include the lower wing skin.
function panelPoints(b,rootX) {
  if (panelSamples.has(b)) return panelSamples.get(b);
  const mirror = b.at.x<rootX ? -1 : 1;
  const points = sailplanePlans[b.part.type].flatMap(station =>
    [0,.35,1].map(u => {
      const [x,y,z] = foilPoint(station,u,false);
      const local = orient(b.part,[x*mirror,y,z]);
      return new Vector3(...local).multiplyScalar(b.part.scale).add(b.at);
    }));
  panelSamples.set(b,points);
  return points;
}

/** Find the lowest block in the current attitude, including deployed landing gear. */
export function groundContact(ship,q,f,glider=f?.site!=='pad' && f?.blueprint && isSailplane(f.blueprint)) {
  let contact;
  const at = new Vector3();
  for (const { b,h } of ship.bodies) {
    if (glider && h && sailplanePlans[b.part.type]) {
      for (const point of panelPoints(b,ship.bodies[0].b.at.x)) {
        at.copy(point).applyQuaternion(q);
        const height = flightFloor(f,at.x,at.z)-at.y;
        if (!contact || height>contact.height) contact = {b,wheel:false,height,point};
      }
      continue;
    }
    const gear = b.gearDepthM ?? (b.part.type === 'gear' ? 1.45 : 0);
    const wheel = gear > 0 && h > 0 && b.up.clone().applyQuaternion(q).y > 0.93;
    const upright = f?.site==='pad' && Math.abs(b.forward.clone().applyQuaternion(q).y)>.93;
    const hull = upright ? b.radiusM ?? .8 : b.bellyDepthM ?? .8;
    const depth = (wheel ? gear : hull) * b.part.scale;
    const point = glider && wheel ? b.at.clone().addScaledVector(b.up,-depth)
      .addScaledVector(b.forward,-(b.gearZM ?? 0)*b.part.scale) : null;
    at.copy(point ?? b.at).applyQuaternion(q);
    const surface = flightFloor(f,at.x,at.z);
    const height = surface + (point ? 0 : depth) - at.y;
    if (!contact || height > contact.height) contact = { b,wheel,height,point };
    if (!b.pressure || !h) continue;
    // A banked tip can strike before the wheels, even with the root well clear.
    for (const sample of wingPoints(b.part,f?.sweep)) {
      const point = new Vector3(...orient(b.part,sample)).add(b.at);
      at.copy(point).applyQuaternion(q);
      const floor = flightFloor(f,at.x,at.z);
      const tipHeight = floor + .12*b.part.scale - at.y;
      if (tipHeight > contact.height) contact = { b, wheel:false, height:tipHeight, point };
    }
  }
  return contact;
}

/** Centre the mass on the stand or align the grid origin with the runway. The ship's nose faces local −Z. */
export function placeOnGround(f,ship) {
  const pad = f.site==='pad';
  const q = pad ? new Quaternion(Math.SQRT1_2,0,0,Math.SQRT1_2) : new Quaternion();
  const centre = ship.com.clone().applyQuaternion(q);
  f.quaternion = q.toArray();
  f.position = pad ? [PAD.x-centre.x,0,PAD.z-centre.z] : [0,0,RUNWAY_Z];
  f.position[1] = groundContact(ship,q,f).height;
  f.velocity = [0,0,0];
  f.omega = [0,0,0];
}

/** The pad restrains lateral motion. Wheels can roll while the surface carries the remaining weight. */
export function supportLaunch(f,ship,q,accel,controls={}) {
  const contact = f.rolling ? null : groundContact(ship,q,f);
  if (contact) f.position[1] = contact.height;
  if (accel.y > 1e-6) {
    if (f.site) f.grounded = false;
    else delete f.grounded;
    delete f.rolling;
    return;
  }
  if (f.site==='pad') return;
  const speed = new Vector3(...f.velocity);
  const next = speed.clone().addScaledVector(accel,STEP);
  next.y = 0;
  const load = Math.max(0,-accel.y);
  let resistance = (f.rolling || contact.wheel ? .018 : .35) * load;
  if (f.rolling) {
    // Assist applies light wheel brakes. Bound steering by turn radius and tire grip.
    resistance += (controls.brake ? .4 : controls.assist!==false ? .15 : 0)*load;
    const speedMS = speed.length();
    const rudder = Math.max(-1,Math.min(1,(controls.yaw ?? 0)/AIR_RATE));
    const rate = -rudder*Math.min(speedMS/12,.35,.28*load/Math.max(.1,speedMS));
    q.multiply(new Quaternion().setFromAxisAngle(new Vector3(0,1,0),rate*STEP)).normalize();
    f.quaternion = q.toArray();
    f.omega = [0,rate,0];
    const forward = new Vector3(0,0,-1).applyQuaternion(q);
    next.copy(forward).multiplyScalar(Math.max(0,speedMS+Math.min(0,accel.dot(forward))*STEP));
  }
  next.setLength(Math.max(0,next.length()-resistance*STEP));
  f.position[0] += (speed.x+next.x)*STEP/2;
  f.position[2] += (speed.z+next.z)*STEP/2;
  f.velocity = next.toArray();
}
