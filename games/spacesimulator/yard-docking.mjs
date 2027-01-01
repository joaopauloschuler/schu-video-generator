import { Euler, MathUtils, Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { CAPTURE_ANGLE } from './flight.mjs';
import { wingPoints } from './yard-wings.mjs';
import { PITCH, forward, orient } from './yard-blueprint.mjs';
import { STEP, impact, pointVelocity, worldDirection, worldPoint } from './yard-flight.mjs';
import { vehicle } from './yard-engineering.mjs';

export const CAPTURE = Object.freeze({ rangeM: 0.36, offsetM: 0.2, speedMps: 0.55, angleDeg: CAPTURE_ANGLE });
export const centre = part => new Vector3(...part.at).multiplyScalar(PITCH);
export const rotation = part => new Quaternion().setFromEuler(new Euler(...part.rotation.map(MathUtils.degToRad)));
const flip = new Quaternion(0,1,0,0);
export const face = part => centre(part).addScaledVector(new Vector3(...forward(part)), PITCH / 2);

/** The transforms of snapped grid origins are independent of both centres of mass. */
export function joint(port, socket) {
  const turn = rotation(socket).multiply(flip).multiply(rotation(port).invert());
  return { turn, origin: face(socket).sub(face(port).applyQuaternion(turn)) };
}

export function approach(f, host, port, socket, rangeM) {
  const { turn, origin } = joint(port, socket);
  const berth = origin.addScaledVector(new Vector3(...forward(socket)), rangeM);
  f.quaternion = new Quaternion(...host.quaternion).multiply(turn).toArray();
  f.position = worldPoint(host, berth.toArray());
  f.omega = [0,0,0];
  f.velocity = pointVelocity(host, face(socket).toArray());
  f.readings = null;
}

/** Measure both rotating port faces. Closing is positive along the approach axis. */
export function guidance(f, host, port, socket) {
  const ship = vehicle(f.blueprint, f);
  const own = face(port).toArray(), target = face(socket).toArray();
  const position = worldPoint(f, own), destination = worldPoint(host, target);
  const normal = new Vector3(...worldDirection(host, forward(socket)));
  const error = new Vector3(...position).sub(new Vector3(...destination));
  const axialM = error.dot(normal);
  const offsetM = error.clone().addScaledVector(normal, -axialM).length();
  const rangeM = error.length();
  const relative = new Vector3(...pointVelocity(f, own, ship.com.toArray()))
    .sub(new Vector3(...pointVelocity(host, target)));
  const speedMps = relative.length(), closingMps = -relative.dot(normal);
  const align = new Quaternion(...host.quaternion).multiply(joint(port, socket).turn);
  const attitude = new Quaternion(...f.quaternion);
  const angleDeg = MathUtils.radToDeg(attitude.angleTo(align));
  const working = !!(f.health[port.id] && host.health[socket.id]);
  const canCapture = working && !f.eva && !host.eva && rangeM <= CAPTURE.rangeM && axialM >= -0.02 &&
    offsetM <= CAPTURE.offsetM && speedMps <= CAPTURE.speedMps && angleDeg <= CAPTURE.angleDeg && closingMps >= -0.01;
  // Brake early enough for the available RCS. Hold short until the keyed rings line up.
  const accel = ship.report.rcsN / ship.report.massKg;
  if (offsetM > 0.5 || angleDeg > CAPTURE.angleDeg) error.addScaledVector(normal, -Math.min(2, Math.max(0, axialM)));
  const speed = Math.min(2.5, error.length(), Math.sqrt(1.25 * accel * error.length()));
  const demand = error.setLength(-speed).sub(relative).applyQuaternion(attitude.invert());
  const assisted = working && !!accel && !!ship.control;
  if (assisted) demand.multiplyScalar(6 / accel).clampLength(0,1);
  const controls = assisted ? { align:align.toArray(), right:demand.x, up:demand.y, forward:-demand.z } : {};
  return { position, destination, rangeM, offsetM, axialM, angleDeg, speedMps, closingMps,
    working, canCapture, assisted, controls };
}

const hulls = new WeakMap();
function sweep(f, before) {
  const bp = f.blueprint;
  if (!hulls.has(bp)) hulls.set(bp, bp.parts.map(part => ({
    id:part.id, at:centre(part).toArray(), radius:part.type === 'dock' ? PITCH/2 : 0.8*part.scale,
  })));
  const swept = hulls.get(bp).map(block => {
    const start = new Vector3(...worldPoint(before, block.at));
    const delta = new Vector3(...worldPoint(f, block.at)).sub(start);
    return { ...block, body:f, start, delta };
  });
  // Trace the skin as well as the hardpoint, including during a sweep.
  for (const part of bp.parts) {
    if (!part.side || !f.health[part.id]) continue;
    const origin = centre(part);
    const samples = pose => wingPoints(part,pose.sweep,1.3*part.scale).map(point =>
      new Vector3(...orient(part,point)).add(origin).toArray());
    const end = samples(f), prior = before.sweep===f.sweep ? end : samples(before);
    for (const [i,at] of end.entries()) {
      const start = new Vector3(...worldPoint(before,prior[i]));
      const delta = new Vector3(...worldPoint(f,at)).sub(start);
      swept.push({ id:part.id, at, radius:.69*part.scale, body:f, start, delta });
    }
  }
  return swept;
}

// Earliest contact of two moving spheres, even if a fast craft crosses a whole
// module in one step. Each block follows the chord of its short rotation arc.
function contact(first, second) {
  const gap = new Vector3(), drift = new Vector3();
  let hit;
  for (const a of first) for (const b of second) {
    const radius = a.radius + b.radius;
    gap.subVectors(a.start,b.start);
    drift.subVectors(a.delta,b.delta);
    const c = gap.lengthSq() - radius*radius;
    const dot = gap.dot(drift), motion = drift.lengthSq();
    if (c >= 0 && (dot >= 0 || dot*dot < motion*c)) continue;
    const time = c <= 0 ? 0 : c / (-dot + Math.sqrt(dot*dot - motion*c));
    if (time > 1 || time >= hit?.time) continue;
    const normal = gap.clone().addScaledVector(drift,time);
    if (!normal.lengthSq()) normal.copy(drift).negate();
    if (!normal.lengthSq()) normal.set(0,0,1);
    normal.normalize();
    const depth = radius - normal.dot(gap.subVectors(a.start,b.start).add(drift));
    if (depth > 0) hit = { a,b,normal,depth,time };
  }
  return hit;
}

function contactVelocity({body,at,delta}, prior) {
  // During sweep, the tip and grid origin both move relative to the COM.
  if (body.sweep!==prior.sweep) return delta.clone().divideScalar(STEP);
  return new Vector3(...pointVelocity(body,at));
}

/** Return the impulse and damage event for a missed capture, or null if the hulls are clear. */
export function collide(f, host, before, others) {
  const hit = contact(sweep(f,before), others.flatMap(({ body, prior }) => sweep(body,prior)));
  if (!hit) return null;
  const { a,b,normal,depth } = hit;
  const target = others.find(other => other.body === b.body);
  const v = contactVelocity(a,before).sub(contactVelocity(b,target.prior));
  const speedMps = Math.max(0, -v.dot(normal));
  const mass = vehicle(f.blueprint,f).report.massKg, other = vehicle(host.blueprint,host).report.massKg;
  for (const [body,part,share] of [[f,a,other/(mass+other)], [host,b,-mass/(mass+other)]]) {
    body.position = new Vector3(...body.position).addScaledVector(normal, share * (depth+0.002)).toArray();
    body.velocity = new Vector3(...body.velocity).addScaledVector(normal, share * 1.35 * speedMps).toArray();
    impact(part.body, part.id, speedMps);
  }
  return { type:'impact', partId:a.id, targetId:target.id, targetPartId:b.id, speedMps };
}
