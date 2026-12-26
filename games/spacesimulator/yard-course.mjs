import { MathUtils, Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { MISSIONS, missionFlight } from './missions.mjs';
import { LIMITS, activeGate, overLimit, practiceLimits, targetFrame, telemetry } from './flight.mjs';
import { forward } from './yard-blueprint.mjs';
import { CAPTURE, face, rotation } from './yard-docking.mjs';
import { vehicle } from './yard-engineering.mjs';
import { createFlight, impact, pointVelocity, stepFlight, worldPoint } from './yard-flight.mjs';

export const COURSES = ['final','kestrel','halo','slalom','drift','rendezvous']
  .map(id => MISSIONS.find(m => m.id===id));

// Prefer a nose port. The collar must be on an outer face of the assembly.
function trialPort(bp) {
  function exposed(p) {
    const axis = forward(p);
    const i = axis.findIndex(n => n!==0);
    return bp.parts.every(other => (other.at[i]-p.at[i])*axis[i]<=0);
  }
  const ports = bp.parts.filter(p => p.type==='dock' && exposed(p));
  return ports.find(p => forward(p)[2]===-1) ?? ports[0];
}

function instruments(route,flight,ship,align) {
  const gate = activeGate(route);
  const target = targetFrame(route);
  const {offset,drift,closing} = telemetry(target);
  const angle = MathUtils.radToDeg(new Quaternion(...flight.quaternion).angleTo(align));
  const accel = ship.control ? ship.report.rcsN / ship.report.massKg : 0;
  const stopping = accel ? Math.max(0,closing) * Math.hypot(drift,closing) / (2*accel) : Infinity;
  return {
    target, gate, offset, drift, closing, angle, accel, stopping,
    mono:ship.report.propellant.mono ?? 0,
    radius:gate?.radius ?? LIMITS.offset,
  };
}

// Track a falling speed limit, reserving thrust for lateral corrections.
// Translating the demand to body axes lets a side-mounted port fly the same route.
function guidance(info,flight,align) {
  const {target,gate,offset,drift,closing,angle,accel,radius,stopping} = info;
  const {x,y,vx,vy,range} = target;
  const gap = Math.max(0,range);
  const cruise = gate ? Math.min(1.65,Math.sqrt(4*accel)) : 2.6;
  const ready = offset < radius*.84 && (gate || (drift < LIMITS.drift && angle < CAPTURE.angleDeg));
  const hold = !ready ? Math.min(gap,1+drift*stopping) : 0;
  const entry = ready ? (gate ? cruise : .26) : 0;
  const speed = Math.min(cruise,Math.sqrt(entry**2 + accel*(gap-hold)*1.12));
  const lateral = Math.min(.56,Math.sqrt(.7*accel/Math.max(.01,offset)),1.25/Math.max(.01,offset));
  const force = new Vector3(-x*lateral-vx,-y*lateral-vy,closing-speed)
    .multiplyScalar(3/accel).clampLength(0,1)
    .applyQuaternion(new Quaternion(...flight.quaternion).invert());
  return {right:force.x,up:force.y,forward:-force.z,align:align.toArray(),assist:true};
}

function contact(info,flight) {
  if (overLimit(info.offset,info.radius)) return info.gate ? 'Missed gate' : 'Missed port';
  if (info.gate) return null;
  if (flight.eva) return 'Uncrewed contact';
  if (overLimit(info.closing,LIMITS.closing)) return 'Hard contact';
  if (overLimit(info.drift,LIMITS.drift)) return 'Excess drift';
  if (overLimit(info.angle,CAPTURE.angleDeg)) return 'Misaligned port';
  return 'Docked';
}

/** One isolated Shipyard attempt. Every command, including guidance, spends actual ship resources. */
export function startCourse(bp,id,options={}) {
  const mission = COURSES.find(m => m.id===id);
  if (!mission) throw new Error('Choose an orbital trial.');
  const route = missionFlight(mission);
  const port = trialPort(bp);
  if (!port) throw new Error('Fit a docking port on an outer face or choose the orbital tug in Library.');
  const align = rotation(port).invert();
  const local = face(port);
  const position = new Vector3(route.x,route.y,route.range).sub(local.clone().applyQuaternion(align));
  const flight = createFlight(bp,{
    mode:options.mode, environment:'orbit', position:position.toArray(),
    quaternion:align.toArray(), velocity:[route.vx,route.vy,-route.closing],
  });
  const point = local.toArray(), limits = practiceLimits(route);
  let ship = vehicle(bp,flight);
  if (!ship.report.rcsN) throw new Error('Fit RCS clusters for steering and braking or choose the orbital tug in Library.');
  let info = instruments(route,flight,ship,align);

  function finish(reason) {
    route.result = flight.result = reason;
    if (!activeGate(route) && route.range<=0 && reason!=='Docked' && flight.health[port.id]) {
      impact(flight,port.id,Math.hypot(info.closing,info.drift));
    }
  }

  function sample() {
    if (flight.result) return;
    if (!flight.health[port.id]) return finish('Port lost');
    const before = {...route};
    ship = vehicle(flight.blueprint,flight);
    const [x,y,range] = worldPoint(flight,point);
    const [vx,vy,vz] = pointVelocity(flight,point,ship.com.toArray());
    Object.assign(route,{x,y,range,vx,vy,closing:-vz,elapsed:flight.elapsed});
    info = instruments(route,flight,ship,align);
    if (overLimit(Math.hypot(x,y),limits.offset) || overLimit(range,limits.range)) return finish('Out of range');
    if (info.target.range>0) return;
    // Sample the swept collar at the plane, even if one fast tick crosses a whole gate.
    const plane = info.gate?.range ?? 0;
    const t = (before.range-plane)/(before.range-range);
    const atPlane = {...route,range:plane};
    for (const key of ['x','y','vx','vy','closing']) {
      atPlane[key] = MathUtils.lerp(before[key],route[key],t);
    }
    info = instruments(atPlane,flight,ship,align);
    const result = contact(info,flight);
    if (result) return finish(result);
    route.gateIndex++;
    info = instruments(route,flight,ship,align);
  }

  function step(input={},auto=false) {
    if (flight.result) return;
    const control = auto && info.accel && !flight.eva ? guidance(info,flight,align) : input;
    stepFlight(flight,control);
    sample();
    return control;
  }

  return {mission,flight,port,route,step,sample,get info() { return info; }};
}
