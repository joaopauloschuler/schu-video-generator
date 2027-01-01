import { cameraAxes, flightAxes, flightKeys as k, steering, throttleStep } from './flight-keys.mjs';

export const AIR_RATE = .3;

// A short tap moves a fraction of the stick. Centre faster than full travel.
function deflect(value, target, dt) {
  const delta = dt / (value * target > 0 || !value ? .28 : .09);
  return value + Math.max(-delta, Math.min(delta, target - value));
}

/** Shared pilot state. Sample before each physics tick, then age pulses in pilot seconds. */
export function pilotInput(powered = () => true) {
  const held = new Map(), pulses = new Map();
  const active = code => pulses.has(code) || [...held.values()].includes(code);
  let pitch = 0, roll = 0, yaw = 0;
  let throttle = 0, translate = false, assist = true;

  function forget(code) {
    pulses.delete(code);
    for (const [source, key] of held) if (key === code) held.delete(source);
  }
  function setThrottle(value) {
    throttle = powered() ? Math.max(0, Math.min(1, value)) : 0;
  }
  function sample(dt, { air, piloting = true, translating = translate } = {}) {
    const axes = flightAxes(active, !piloting || translating);
    const { right, forward, up, brake } = axes;
    setThrottle(throttleStep(throttle, axes, dt));
    if (piloting) {
      pitch = deflect(pitch, axes.pitch, dt);
      yaw = deflect(yaw, axes.yaw, dt);
      roll = deflect(roll, axes.roll, dt);
    } else {
      // Walking and ground vehicles use immediate camera and movement inputs.
      const { lookRight, lookUp } = cameraAxes(active);
      pitch = lookUp;
      yaw = lookRight;
      roll = axes.yaw;
    }
    const rate = air ? AIR_RATE : .75;
    return { right, forward, up, brake, pitch: rate * pitch, yaw: rate * yaw, roll: rate * roll, throttle, assist };
  }
  return {
    active, sample, setThrottle,
    get throttle() { return throttle; },
    get translate() { return translate; },
    get assist() { return assist; },
    set assist(value) { assist = value; },
    cut() {
      throttle = 0;
      // Require a fresh throttle command after cutoff, even between ticks.
      forget(k.increase);
    },
    toggleTranslation() {
      translate = !translate;
      // A held key or queued tap must never fire a thruster on switching modes.
      for (const [code,, moves] of steering) if (moves) forget(code);
      pitch = roll = 0;
    },
    press(source, code) {
      if (source !== null) held.set(source, code);
      pulses.set(code, source === null ? .12 : .05);
    },
    has(source) { return held.has(source); },
    release(source) { return held.delete(source); },
    elapse(dt) {
      for (const [code, seconds] of pulses) {
        if (seconds <= dt + 1e-12) pulses.delete(code);
        else pulses.set(code, seconds - dt);
      }
    },
    centreIfReleased(steers) {
      if ([...held.values()].some(steers)) return false;
      pitch = roll = yaw = 0;
      for (const code of pulses.keys()) if (steers(code)) pulses.delete(code);
      return true;
    },
    clear() {
      pitch = roll = yaw = 0;
      held.clear();
      pulses.clear();
    },
  };
}
