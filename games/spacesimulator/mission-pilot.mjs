import { Euler, MathUtils, Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { clamp, departing, level, timeScale } from './departure.mjs';
import { AXIAL_ACCEL, LATERAL_ACCEL, STEP, step } from './flight.mjs';
import { flightCode, flightHold, flightKeys as k } from './flight-keys.mjs';
import { landerDocking } from './odyssey-flight.mjs';
import { AIR_RATE, pilotInput } from './pilot-input.mjs';
import { bodyThrust, demandRate } from './pilot-motion.mjs';

const identity = new Quaternion();
const keys = [...Object.values(k).filter(flightHold), 'Space'];

/** A change of controls ends the previous holds. Keep power and pitch through liftoff. */
export function pilotMode(flight) {
  const { stage } = flight;
  if (departing(flight)) return 'departure';
  if (stage === 'entry' || stage === 'glide' || stage === 'rollout') return stage;
  if (!stage || stage === 'docking' || stage === 'orbit' || stage === 'undock' || landerDocking(flight)) return 'orbit';
  return null;
}

function bodyAcceleration(input) {
  const a = bodyThrust(input).multiplyScalar(LATERAL_ACCEL);
  a.z *= AXIAL_ACCEL / LATERAL_ACCEL;
  return a;
}

function turn(input, q, omega, dt, leveling) {
  if (leveling) {
    omega.set(0, 0, 0);
    q.rotateTowards(identity, .9 * dt);
  } else {
    // Approximate the attitude wheels with a rate servo or free rotation.
    const target = demandRate(input, q);
    if (input.assist) omega.lerp(target, 1 - Math.exp(-8 * dt));
    else omega.addScaledVector(target, dt).clampLength(0, 3);
    const half = dt / 2;
    q.multiply(new Quaternion(omega.x * half, omega.y * half, omega.z * half, 1).normalize()).normalize();
  }
}

function orbitControls(flight, input, q, omega, leveling) {
  const force = bodyAcceleration(input);
  force.z -= input.throttle * AXIAL_ACCEL;
  force.applyQuaternion(q);
  // A gate can split a tick and rescue can replay it to locate fuel exhaustion.
  const start = flight.elapsed, pose = q.clone(), rate = omega.clone();
  return {
    right: force.x / LATERAL_ACCEL, up: force.y / LATERAL_ACCEL, forward: -force.z / AXIAL_ACCEL,
    brake: input.brake, undock: flight.stage === 'undock',
    orientAt(elapsed) {
      turn(input, q.copy(pose), omega.copy(rate), elapsed - start, leveling);
      return MathUtils.radToDeg(q.angleTo(identity));
    },
  };
}

function aircraftPose(flight, yaw) {
  return new Quaternion().setFromEuler(new Euler(
    MathUtils.degToRad(flight.pitch), -MathUtils.degToRad(yaw), -MathUtils.degToRad(flight.bank), 'YXZ'));
}

function airControls(flight, input, motion, dt, leveling) {
  const yaw = input.yaw / AIR_RATE;
  motion.yaw = leveling || (input.assist && !yaw) ? level(motion.yaw, 30 * dt) :
    clamp(motion.yaw + yaw * 20 * dt, -10, 10);
  const controls = {
    right: input.roll / AIR_RATE, up: input.pitch / AIR_RATE, rudder: Math.sin(MathUtils.degToRad(motion.yaw)),
    throttle: input.throttle, brake: input.brake, airbrake: input.brake, level: leveling, assist: input.assist,
  };
  if (!departing(flight)) return controls;

  // The wheels support the plane until rotation. Aloft, flight-path hold
  // damps the extra drift from the jets without changing pitch or bank.
  const a = bodyAcceleration(input.brake ? {} : input).applyQuaternion(aircraftPose(flight, motion.yaw));
  if (flight.stage !== 'runway') {
    const seconds = dt * timeScale(flight);
    motion.rise += (a.y - motion.rise * .5) * seconds;
    motion.drift += (a.x - motion.drift * .5) * seconds;
  }
  controls.jets = { rise: motion.rise, drift: motion.drift, forward: -a.z, cost: a.length() };
  return controls;
}

/** Run physical flight keys on the mission clock. Recorder state stays outside the flat campaign save. */
export function missionPilot(flight) {
  let mode;
  const powered = () => mode === 'departure' || mode === 'orbit';
  const stick = pilotInput(powered);
  const q = new Quaternion(), omega = new Vector3();
  const motion = { yaw: 0, rise: 0, drift: 0 };

  function restore(data) {
    mode = pilotMode(flight);
    stick.clear();
    stick.assist = data?.assist ?? true;
    if (stick.translate !== (data?.translate ?? false)) stick.toggleTranslation();
    stick.setThrottle(data?.throttle ?? (mode === 'departure' ? flight.throttle : 0));
    motion.yaw = mode === 'orbit' ? 0 : data?.yaw ?? 0;
    motion.rise = data?.rise ?? 0;
    motion.drift = data?.drift ?? 0;
    if (data) q.fromArray(data.quaternion);
    else if (mode && mode !== 'orbit') q.copy(aircraftPose(flight, 0));
    else q.identity();
    omega.fromArray(data?.omega ?? [0, 0, 0]);
  }
  restore();

  function sync() {
    if (mode !== pilotMode(flight)) restore();
  }
  function enabled(key) {
    const code = flightCode(key);
    if (!mode || flight.result) return false;
    if (mode === 'rollout') return [k.yawLeft, k.yawRight, k.brake].includes(code);
    if (code === 'Space') return true;
    // The unpowered return uses aerodynamic surfaces and an airbrake.
    if ([k.translate, k.up, k.down, k.increase, k.decrease, k.cut].includes(code)) return powered();
    return flightHold(code);
  }
  function setThrottle(value) {
    stick.setThrottle(value);
    if (mode === 'departure') flight.throttle = stick.throttle;
  }
  function cut() {
    stick.cut();
    if (mode === 'departure') flight.throttle = 0;
  }
  function toggleTranslation() {
    if (powered()) stick.toggleTranslation();
  }
  function press(source, key) {
    const code = flightCode(key);
    if (stick.has(source) || !enabled(code)) return false;
    if (code === k.cut) cut();
    else if (code === k.translate) toggleTranslation();
    else stick.press(source, code);
    return true;
  }
  function tick(dt = STEP, onGate) {
    if (!mode || flight.result) return;
    const air = mode !== 'orbit';
    const input = stick.sample(dt, { air });
    const leveling = stick.active('Space');
    const controls = air ? airControls(flight, input, motion, dt, leveling) :
      orbitControls(flight, input, q, omega, leveling);
    step(flight, controls, dt, onGate);
    if (air) q.copy(aircraftPose(flight, motion.yaw));
    stick.elapse(dt);
    sync();
    if (flight.result) stick.clear();
    return input;
  }
  function record() {
    if (!mode) return null;
    const angles = new Euler().setFromQuaternion(q, 'YXZ');
    return {
      rise: motion.rise, drift: motion.drift, quaternion: q.toArray(), omega: omega.toArray(),
      angle: MathUtils.radToDeg(q.angleTo(identity)), pitch: MathUtils.radToDeg(angles.x),
      yaw: mode === 'orbit' ? -MathUtils.radToDeg(angles.y) : motion.yaw,
      bank: -MathUtils.radToDeg(angles.z),
      throttle: stick.throttle, assist: stick.assist, translate: stick.translate,
    };
  }
  return {
    enabled, press, release: stick.release, active: stick.active, has: stick.has, clear: stick.clear,
    commands: () => keys.filter(stick.active), setThrottle, cut, toggleTranslation, tick, sync, record, restore,
    get pose() { return record(); },
    get mode() { return mode; },
    get translate() { return stick.translate; },
    get throttle() { return stick.throttle; },
    get assist() { return stick.assist; },
    set assist(value) { stick.assist = value; },
  };
}
