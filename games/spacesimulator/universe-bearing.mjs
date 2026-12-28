import { MathUtils, Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { DESTINATIONS, STEP, objective } from './universe-voyage.mjs';

export const HOME = new Vector3(.83,.44,1).normalize();
const facing = new Quaternion().setFromUnitVectors(new Vector3(0,0,1),
  new Vector3(HOME.x,0,HOME.z).normalize()).multiply(
  new Quaternion().setFromAxisAngle(new Vector3(1,0,0),-Math.asin(HOME.y)));

// Narrow windows need a shallower yaw so the world also stays visible
// looking straight ahead from inside the bridge.
export function portraitYaw(aspect) {
  return -.36*MathUtils.smoothstep(1.25-aspect,0,.72);
}

// Choose the initial orbit in the same inertial frame as the pilot. Changes in
// aspect affect composition. Looking around never drags the planet with you.
export function bearings(aspect) {
  const portrait = MathUtils.smoothstep(1.25-aspect,0,.72);
  const tangent = .39 / Math.max(.56, Math.min(1,aspect));
  const offset = (x,y) => new Vector3(
    x * 2 * tangent * Math.min(1.84,aspect), y * 2 * tangent,-1,
  ).normalize().applyQuaternion(facing).applyAxisAngle(new Vector3(0,1,0),portraitYaw(aspect));
  return {
    ember:offset(.19-.12*portrait,.155+.042*portrait),
    planet:offset(.273-.136*portrait,.193+.037*portrait),
    sun:offset(-.224-.10*portrait,.178-.025*portrait),
    companion:offset(-.137-.013*portrait,.23-.038*portrait),
    angularSize:Math.min(.18,.36*aspect),
  };
}

// Same interpolation for the planet, stars, dust and journey display. The
// outgoing globe recedes and falls astern before the new one comes into view.
export function crossing(v) {
  const t = v.transit;
  if (!t) return { here:v.here, scale:1, shift:0, stream:0 };
  const progress = t.elapsed/t.ticks;
  const incoming = progress >= .5;
  const phase = incoming ? 1-progress : progress;
  const stream = MathUtils.smoothstep(phase,0,.21);
  const shift = MathUtils.smoothstep(phase,0,.46);
  return {
    progress, remaining:Math.ceil(STEP*(t.ticks-t.elapsed)), stream,
    here:incoming ? t.to : v.here, scale:(1-shift)**2, shift:incoming ? shift : -shift,
  };
}

export function calendar(month) {
  const pad = n => String(n).padStart(2,'0');
  return 'Year '+pad(1+Math.floor(month/12))+' · Month '+pad(1+month%12);
}

export function guidance(v, available, suggest = objective) {
  const next = suggest(v);
  if (available(next.panel)) return next;
  const to = v.here === 'saturn' ? 'mars' : 'saturn';
  return { panel:'navigation',to,title:'Plot course to '+DESTINATIONS[to] };
}
