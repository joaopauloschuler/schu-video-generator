import { Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { ATMOSPHERE, EARTH_RADIUS, massCentre, stepEarth } from './yard-earth.mjs';

const turn = 2*Math.PI;
const point = (angle,radius) => ({ angle,radius });
const airRadius = EARTH_RADIUS+ATMOSPHERE;

// Vertical drops and climbs have no true anomaly or angular momentum.
function vertical(path,k) {
  const { radius, phase, radialMS, escape } = path;
  if (!k && !radialMS) return path;
  const turning = escape && k>=0 ? 0 : radius*2*k/(2*k-radialMS**2);
  if (radialMS>0 && !escape) path.points.push(point(phase,turning));
  if (k<0) path.periapsisM = turning-EARTH_RADIUS;
  else if (!escape || radialMS<0) path.periapsisM = -EARTH_RADIUS;
  const low = k<0 ? turning : 0;
  const returns = !escape || radialMS<0;
  if (returns && radius>=airRadius && low<=airRadius) path.entry = point(phase,airRadius);
  if (returns && low<=EARTH_RADIUS) path.points.push(point(phase,EARTH_RADIUS));
  else {
    if (returns) path.points.push(point(phase,low));
    path.points.push(point(phase,2.4*radius));
  }
  return path;
}

// A fixed gravity preset has a linear potential. Trace ten minutes using
// its actual acceleration rather than fitting a Kepler ellipse.
function fixedGravity(path,gravity) {
  const { radius, phase, radialMS, tangentMS } = path;
  const p = new Vector3(0,radius-EARTH_RADIUS,0), v = new Vector3(0,radialMS,-tangentMS);
  const zero = new Vector3();
  path.preset = true;
  for (let i=0;i<300;i++) {
    const before = p.y;
    stepEarth(p,v,zero,2,0,gravity);
    const angle = phase-p.z/EARTH_RADIUS;
    if (before>=ATMOSPHERE && p.y<ATMOSPHERE) path.entry = point(angle,airRadius);
    path.points.push(point(angle,EARTH_RADIUS+Math.max(0,p.y)));
    if (p.y<=0) break;
  }
  return path;
}

/** Instantaneous coast in the current orbital plane. Radii and apsis altitudes
 * are metres. Angles increase clockwise from the top of the Earth. */
export function flightPath(f,report) {
  const [vx,radialMS,vz] = f.velocity, tangentMS = Math.hypot(vx,vz);
  const centre = massCentre(f,report.com);
  const radius = EARTH_RADIUS+centre.y;
  const distance = Math.hypot(centre.x,centre.z), arc = distance/EARTH_RADIUS;
  const along = distance && tangentMS ? (centre.x*vx+centre.z*vz)/(distance*tangentMS) : 0;
  const phase = Math.atan2(along*Math.sin(arc),Math.cos(arc));
  const relief = report.contra?.relief ?? 0;
  const gravity = report.gravity*(1-relief);
  const path = { radius, phase, radialMS, tangentMS, relief, gravity, points:[point(phase,radius)],
    circularMS:Math.sqrt(radius*report.gravity), inAir:radius<airRadius };
  if (f.grounded || f.result) return path;
  if (f.gravity!==undefined && gravity) return fixedGravity(path,gravity);

  // Binet's equation in the current radial/tangent basis. This form also
  // covers zero net force and repulsive fields without dividing by gravity.
  const k = gravity*radius, v2 = radialMS**2+tangentMS**2;
  const binding = 2*k-v2;
  const a = tangentMS**2-k, b = radialMS*tangentMS;
  const amplitude = Math.hypot(a,b);
  const p = radius*tangentMS**2;
  path.escape = binding<=v2*1e-13 && !!(v2 || k);
  path.parabolic = k>0 && Math.abs(binding)<=v2*1e-13;
  if (!path.escape && k>0) {
    path.apoapsisM = radius*(k+amplitude)/binding-EARTH_RADIUS;
    path.periodS = turn*radius*k/binding**1.5;
  }
  // A nearly vertical drop has a sub-pixel arc. Avoid subtracting two
  // almost identical true anomalies to find its surface crossing.
  if (!tangentMS || (tangentMS<.001 && tangentMS**2<1e-10*Math.abs(k))) return vertical(path,k);
  path.periapsisM = (k<0 ? radius*(k-amplitude)/binding : p/(k+amplitude))-EARTH_RADIUS;
  const anomaly = Math.atan2(b,a);
  // Recover the sine term from radial energy. On a near-vertical arc the
  // cosine rounds to −1 long before the ship reaches the surface.
  const angleAt = r => {
    const radialSquared = radialMS**2+(radius-r)/r*(2*k-(radius/r+1)*tangentMS**2);
    return Math.atan2(tangentMS*Math.sqrt(Math.max(0,radialSquared)),p/r-k);
  };
  const descending = r => {
    const angle = -angleAt(r)-anomaly;
    return angle>=0 ? angle : path.escape ? Infinity : angle+turn;
  };
  const approach = !path.escape || radialMS<0;
  const untilGround = approach && path.periapsisM<=0 ? descending(EARTH_RADIUS) : Infinity;
  const end = Math.min(untilGround,path.escape ? angleAt(radius*2.4)-anomaly : turn);
  if (approach && !path.inAir && path.periapsisM<=ATMOSPHERE) {
    path.entry = point(phase+descending(airRadius),airRadius);
  }
  if (amplitude>Math.abs(k)*1e-9) {
    const high = (Math.PI-anomaly+turn)%turn, low = (-anomaly+turn)%turn;
    if (!path.escape && high<=end) path.apoapsis = point(phase+high,EARTH_RADIUS+path.apoapsisM);
    if (low<=end) path.periapsis = point(phase+low,EARTH_RADIUS+path.periapsisM);
  }
  for (let i=1;i<=240;i++) {
    const angle = end*i/240;
    // Expand cos(θ)−1 as −2 sin²(θ/2) to preserve near-radial arcs.
    const denominator = tangentMS**2-2*a*Math.sin(angle/2)**2-b*Math.sin(angle);
    path.points.push(point(phase+angle,p/denominator));
  }
  return path;
}
