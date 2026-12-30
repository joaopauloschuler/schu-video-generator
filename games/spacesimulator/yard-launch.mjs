import { Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { orient } from './yard-grid.mjs';
import { wingPoints } from './yard-wings.mjs';
import { STEP } from './flight.mjs';
import { RUNWAY_Z } from './yard-glide.mjs';

export const PAD = Object.freeze({ x:190, z:RUNWAY_Z, radius:16, height:1.6 });

/** Choose a test environment without changing the design or the specialist flight defaults. */
export function siteEnvironment(site) {
  if (site==='orbit') return 'orbit';
  if (site==='runway' || site==='pad') return 'air';
  throw new Error('Choose orbit, runway or launchpad.');
}

export function surfaceHeight(x,z) {
  return Math.hypot(x-PAD.x,z-PAD.z)<=PAD.radius ? PAD.height : 0;
}

/** Find the lowest block in the current attitude, including deployed landing gear. */
export function groundContact(ship,q,f) {
  let contact;
  for (const { b,h } of ship.bodies) {
    const gear = b.gearDepthM ?? (b.part.type === 'gear' ? 1.45 : 0);
    const wheel = gear > 0 && h > 0 && b.up.clone().applyQuaternion(q).y > 0.93;
    const upright = f?.site==='pad' && Math.abs(b.forward.clone().applyQuaternion(q).y)>.93;
    const hull = upright ? b.radiusM ?? .8 : b.bellyDepthM ?? .8;
    const depth = (wheel ? gear : hull) * b.part.scale;
    const at = b.at.clone().applyQuaternion(q);
    const surface = f?.site ? surfaceHeight(f.position[0]+at.x,f.position[2]+at.z) : 0;
    const height = surface + depth - at.y;
    if (!contact || height > contact.height) contact = { b,wheel,height };
    if (!b.pressure || !h) continue;
    // A banked tip can strike before the wheels, even with the root well clear.
    for (const sample of wingPoints(b.part,f?.sweep)) {
      const point = new Vector3(...orient(b.part,sample)).add(b.at);
      at.copy(point).applyQuaternion(q);
      const floor = f?.site ? surfaceHeight(f.position[0]+at.x,f.position[2]+at.z) : 0;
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
export function supportLaunch(f,ship,q,accel) {
  const contact = groundContact(ship,q,f);
  f.position[1] = contact.height;
  if (accel.y > 1e-6) {
    f.grounded = false;
    return;
  }
  if (f.site==='pad') return;
  const speed = new Vector3(...f.velocity);
  const next = speed.clone().addScaledVector(accel,STEP);
  next.y = 0;
  const resistance = (contact.wheel ? .018 : .35) * Math.max(0,-accel.y);
  next.setLength(Math.max(0,next.length()-resistance*STEP));
  f.position[0] += (speed.x+next.x)*STEP/2;
  f.position[2] += (speed.z+next.z)*STEP/2;
  f.velocity = next.toArray();
}
