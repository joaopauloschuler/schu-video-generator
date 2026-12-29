import { Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';

export const EARTH_RADIUS = 6371000, ATMOSPHERE = 100000;
export const ION_ALTITUDE = 200000, ION_RADIUS = EARTH_RADIUS + ION_ALTITUDE;
export const ION_MU = 3.986004418e14, ION_SPEED = Math.sqrt(ION_MU / ION_RADIUS);

export const earthGravity = radius => ION_MU / radius**2;
export const earthEnvironment = altitude => altitude < ATMOSPHERE ? 'air' : 'orbit';

/** Fade the exponential atmosphere to vacuum over the top 20 km. */
export function earthDensity(altitude) {
  const u = Math.min(1,Math.max(0,(ATMOSPHERE-altitude)/20000));
  return 1.225 * Math.exp(-Math.max(0,altitude)/8500) * u*u*(3-2*u);
}

export function massCentre(f,com) {
  return new Vector3(...com).applyQuaternion(new Quaternion(...f.quaternion)).add(new Vector3(...f.position));
}

// The surface coordinates are the great-circle distance and direction from
// the airfield origin, expressed in the transported local frame. Rotate the
// bearing back to the origin as the craft advances along its tangent.
export function groundTrack(p,dx,dz,angle) {
  const distance = Math.hypot(p.x,p.z);
  const arc = distance/EARTH_RADIUS;
  const scale = distance ? Math.sin(arc)/distance : 0;
  const along = (p.x*dx+p.z*dz)*scale;
  const cross = (p.x*dz-p.z*dx)*scale;
  const up = Math.cos(arc), sin = Math.sin(angle), cos = Math.cos(angle);
  const next = along*cos+up*sin;
  const horizontal = Math.hypot(next,cross);
  const metres = horizontal ? EARTH_RADIUS*Math.atan2(horizontal,up*cos-along*sin)/horizontal : 0;
  p.x = (next*dx+cross*dz)*metres;
  p.z = (next*dz-cross*dx)*metres;
}

/** Advance a COM and its local tangent/radial velocity in place, in metres and seconds.
 * Acceleration excludes gravity and the through-COM field. Supply a fixed g only for a preset. */
export function stepEarth(centre,velocity,acceleration,dt,relief=0,gravity) {
  velocity.addScaledVector(acceleration,dt/2);
  const r = EARTH_RADIUS+centre.y, speed = Math.hypot(velocity.x,velocity.z);
  // Preserve angular momentum r·vₜ. The difference quotient of the
  // effective potential also preserves coast energy, including at escape
  // speed. Iterate the end radius to convergence on steps of at most 1 s.
  let radial = speed**2/r-(gravity ?? earthGravity(r))*(1-relief);
  let end;
  for (let i=0;i<3;i++) {
    end = r+dt*(velocity.y+radial*dt/2);
    radial = speed**2*(r+end)/(2*end**2)-(gravity ?? ION_MU/(r*end))*(1-relief);
  }
  centre.y += dt*(velocity.y+radial*dt/2);
  const ratio = r/end;
  if (speed) {
    const angle = dt/2*(speed/r+speed*ratio/end);
    groundTrack(centre,velocity.x/speed,velocity.z/speed,angle);
    velocity.x *= ratio;
    velocity.z *= ratio;
  }
  velocity.y += dt*radial;
  velocity.addScaledVector(acceleration,dt/2);
}
