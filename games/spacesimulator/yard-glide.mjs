import { Euler, Quaternion } from '../../src/vidgen/data/three/three.core.js';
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
  const roll = clamp(controls.roll ?? 0, .3);
  const pitch = clamp(controls.pitch ?? 0, .3);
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
