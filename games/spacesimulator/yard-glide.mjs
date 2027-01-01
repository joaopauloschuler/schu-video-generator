import { Euler, Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { AIR_RATE } from './pilot-input.mjs';
import { fieldLift, G } from './yard-contra.mjs';

export { RUNWAY_Z } from '../../src/vidgen/data/web/modules/planet-shipyard.js';
const clamp = (n,limit) => Math.max(-limit, Math.min(limit,n));

// Leave enough braking distance after the 65 m Hover cue to stay below the 135 m ceiling.
export function riseField({contra,massKg}) {
  return Math.min(1,1.47 / fieldLift(contra.intakeKW,massKg,G).relief);
}

/** Trim pitch and follow the flight path without coupling the rudder to bank. Gravity supplies the airspeed. */
export function glideAttitude(f, ship, q, controls) {
  const { massKg, liftM2, contra } = ship.report;
  const [vx,vy,vz] = f.velocity;
  const horizontal = Math.hypot(vx,vz);
  const attitude = new Euler().setFromQuaternion(q,'YXZ');
  const roll = clamp(controls.roll ?? 0, AIR_RATE);
  const pitch = clamp(controls.pitch ?? 0, AIR_RATE);
  // Unload the wings during a vertical climb. In free flight, trim for
  // CL .45 and lower the nose until the wings can carry the ship.
  const weight = massKg * ship.report.gravity * Math.max(0, 1 - (contra?.relief ?? 0));
  const trimSpeed = Math.sqrt(2 * weight / Math.max(.01, ship.density * liftM2 * .45));
  const climbing = f.field === 'hover' || (vy > 1 && horizontal < 5);
  const trim = !climbing && trimSpeed ? clamp(.08 + .034 * (horizontal - trimSpeed), .72) : 0;
  attitude.x = trim + .6 * pitch;
  attitude.y = horizontal > 5 ? Math.atan2(-vx,-vz) : attitude.y;
  attitude.y -= .35 * (controls.yaw ?? 0);
  attitude.z = -1.7 * roll;
  return new Quaternion().setFromEuler(attitude).toArray();
}

const cruiseAlpha = .056, wingSlope = 4.9, maxCL = 1.25;
const releaseAlpha = .206; // Just below the wing's positive stall angle.
export const RELEASE_SECONDS = 6;
const wingCL = alpha => .46 + wingSlope*(alpha-cruiseAlpha);

// A field release is an edge, never inferred from low speed in a stall.
// Wait for the apex if the pilot cuts lift while still climbing.
export function verticalLaunch(f,previousField,controls,dt) {
  const [vx,vy,vz] = f.velocity;
  const vertical = Math.hypot(vx,vz)<1;
  if (vertical && previousField && !f.field) f.glideReleaseS = RELEASE_SECONDS;
  if (f.glideReleaseS) {
    if (vy<0 || !vertical) f.glideReleaseS -= dt;
    if (f.glideReleaseS<=0 || f.field || controls.pitch || (!vertical && vy>-6)) delete f.glideReleaseS;
  }
  return vertical && !!(f.field || (f.glideReleaseS && vy>=0));
}

/** Hold during vertical lift and tip into the relative wind until the elevator can take over. */
export function glideWheelDemand(f,ship,air,omega,torque) {
  const demand = new Vector3();
  if (air.glider.vertical) return demand.sub(omega).multiplyScalar(8).applyMatrix3(ship.inertia).sub(torque);
  if (f.glideReleaseS && air.q<300) {
    const [vx,vy,vz] = f.velocity, speed = Math.max(1,Math.hypot(vx,vy,vz));
    const { massKg,gravity } = ship.report;
    const pathRate = (air.liftN/massKg - gravity*Math.hypot(vx,vz)/speed)/speed;
    const pitchRate = clamp(pathRate + 10*(releaseAlpha-air.glider.alpha),1.5);
    demand.x = 11*(pitchRate-omega.x)*ship.inertia.elements[0] - torque.x;
  }
  return demand;
}

/** Body-relative angle of attack and sideslip, in radians. */
export function flowAngles(velocity) {
  return {
    alpha:velocity.lengthSq() ? Math.atan2(-velocity.y,-velocity.z) : 0,
    slip:Math.atan2(velocity.x,Math.hypot(velocity.y,velocity.z)),
  };
}

/** Add sailplane forces at the panel centres. Body axes are right, up and aft. */
export function glideForces(f,ship,air,velocity,omega,controls,power,launch) {
  const {alpha,slip} = flowAngles(velocity);
  const travel = value => clamp((value ?? 0)/AIR_RATE,1) * power * Math.min(1,ship.control);
  const elevator = f.glideReleaseS && !launch ? AIR_RATE*(.98 + 6*(releaseAlpha-alpha)) : controls.pitch;
  const pitch = travel(elevator), roll = travel(controls.roll), yaw = travel(controls.yaw);
  const stalled = !launch && air.q>5 && Math.abs(wingCL(alpha))>maxCL;
  air.glider = {alpha,slip,stalled,vertical:launch,
    pitch:pitch*AIR_RATE,roll:roll*AIR_RATE,yaw:yaw*AIR_RATE};
  if (launch) return;
  const flow = new Vector3(), right = new Vector3(), lift = new Vector3();
  for (const { b,h,arm,force,liftFraction=1 } of ship.bodies) {
    if (b.group!=='Sailplane' || !b.liftM2 || !h) continue;
    // Rotation unloads the rising wing and pushes the rising tail down.
    flow.crossVectors(omega,arm).add(velocity);
    const pressureArea = .5 * ship.density * flow.lengthSq() * b.liftM2 * h;
    flow.normalize();
    right.crossVectors(b.forward,b.up);
    const ahead = Math.max(0,flow.dot(b.forward)), vertical = -flow.dot(b.up), lateral = flow.dot(right);
    const incidence = Math.atan2(vertical,ahead);
    let cl, side = 0, cd;
    if (b.tailTrim!==undefined) {
      cl = ahead*clamp(b.tailTrim + 4.2*(incidence-cruiseAlpha) - (pitch>0 ? 1.44 : .68)*pitch,1.4);
      side = -ahead*(b.finRatio ?? 0)*clamp(4*lateral + .65*yaw,1.2);
      cd = .09*(cl*cl+side*side) + lateral*lateral*(b.finRatio ?? 0) + .45*vertical**2;
    } else {
      const mirror = Math.sign(b.at.x - ship.bodies[0].b.at.x);
      const clean = wingCL(incidence + .035*mirror*lateral);
      const separated = Math.max(0,Math.abs(clean)-maxCL);
      const aileron = b.aileron ? .8*mirror*roll : 0;
      cl = liftFraction*ahead*clamp(clean-aileron,maxCL)/(1+1.3*separated);
      cd = .032*cl*cl + .01*aileron*aileron + 1.1*vertical*vertical*Math.min(1,3*separated);
    }
    // Only drag does work in the moving panel's frame.
    lift.copy(b.up).multiplyScalar(cl).addScaledVector(right,side);
    lift.addScaledVector(flow,-lift.dot(flow)).multiplyScalar(pressureArea);
    const drag = cd*pressureArea;
    force.add(lift).addScaledVector(flow,-drag);
    air.liftN += lift.y;
    air.dragN += drag;
  }
}
