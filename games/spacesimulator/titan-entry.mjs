import { clamp, level } from './departure.mjs';
import { matches } from './snapshot.mjs';

export const TITAN_CHUTE = { speed: 400, floor: 95000, release: 4000, drift: 180 };
const START = 400000, SPEED = 6100, TERMINAL = 70, BANK = 55;
const fallRate = 15000; // metres per pilot second on the guided shield trajectory
const maxStep = 1 / 30;
const column = altitude => Math.exp((165000 - altitude) / 40000);
const heating = (altitude, speed) => 5 * Math.sqrt(column(altitude)) * (speed / SPEED) ** 3;
const entryTime = altitude => (START - altitude) / 2000 +
  180 * (Math.exp((145000 - altitude) / 32000) - Math.exp((145000 - START) / 32000));
const sink = altitude => 14 + 0.0004 * altitude;
const canopyTime = altitude => Math.log(sink(altitude) / sink(TITAN_CHUTE.release)) / 0.0004;
const chuteReady = f => f.shieldSpeed <= TITAN_CHUTE.speed && f.shieldHeight >= TITAN_CHUTE.floor;

export function titanEntryFields() {
  return {
    shieldHeight: START, shieldSpeed: SPEED, shieldBank: 0, shieldStarted: false,
    titanOffset: 0, wingsReleased: false,
  };
}

/** The shield freezes at separation. Below it a reefed canopy tracks a sink rate that falls with altitude. */
export function titanEntryPlan(f) {
  const { shieldHeight, shieldSpeed, coastSeconds } = f;
  if (f.stage === 'titanCanopy') {
    const duration = canopyTime(shieldHeight);
    const progress = coastSeconds / duration;
    const altitude = (sink(shieldHeight) * Math.exp(-0.0004 * coastSeconds) - 14) / 0.0004;
    return { progress, altitude, speed: sink(altitude), duration, secondsLeft: 7 * (1 - progress) };
  }
  const heat = heating(shieldHeight, shieldSpeed);
  return { altitude: shieldHeight, speed: shieldSpeed, heat, ready: chuteReady(f),
    progress: (START - shieldHeight) / (START - TITAN_CHUTE.floor),
    secondsLeft: (shieldHeight - TITAN_CHUTE.floor) / fallRate };
}

function enter(f, right, dt) {
  f.shieldStarted = true;
  f.shieldBank = right ? clamp(f.shieldBank + right * 75 * dt, -BANK, BANK) : level(f.shieldBank, 85 * dt);
  // Integrate quadratic drag through the exponential column. Bank reversals
  // cancel cross-range while either bank increases the column traversed.
  const height = Math.max(TITAN_CHUTE.floor, f.shieldHeight - fallRate * dt);
  const bank = f.shieldBank / BANK;
  const depth = (column(height) - column(f.shieldHeight)) * (1 + 0.95 * Math.abs(bank));
  f.shieldSpeed = TERMINAL + (f.shieldSpeed - TERMINAL) * Math.exp(-depth);
  f.titanOffset += (f.shieldHeight - height) * bank * 0.0005;
  f.shieldHeight = height;
  f.missionTime = f.coastStart + entryTime(height);
  if (titanEntryPlan(f).heat >= 1) f.result = 'Titan shield lost';
  else if (height <= TITAN_CHUTE.floor) f.result = 'Missed Titan chute';
}

/** Return a handoff only after the canopy has slowed the aircraft to release height. */
export function flyTitanEntry(f, { right = 0, brake }, dt) {
  if (f.stage === 'titanShield') {
    if (brake && chuteReady(f)) {
      f.shieldBank = 0;
      f.stage = 'titanCanopy';
      f.coastStart = f.missionTime;
      return;
    }
    if (!f.shieldStarted && !right) return;
    // A long step must still sample peak heating.
    while (dt > 0 && !f.result) {
      const seconds = Math.min(dt, maxStep);
      enter(f, right, seconds);
      dt -= seconds;
    }
    return;
  }
  const { duration, secondsLeft } = titanEntryPlan(f);
  f.coastSeconds = Math.min(duration, f.coastSeconds + dt * duration / 7);
  f.missionTime = f.coastStart + f.coastSeconds;
  f.titanOffset = clamp(f.titanOffset + right * Math.min(dt, secondsLeft) * 48, -TITAN_CHUTE.drift, TITAN_CHUTE.drift);
  if (f.coastSeconds === duration) {
    f.wingsReleased = true;
    f.coastStart = f.coastSeconds = 0;
    return 'deploy';
  }
}

/** Check the release record and return its elapsed mission seconds, or NaN if unreachable. */
export function titanEntryDuration(f, entered, released) {
  if (!entered) return matches(f, titanEntryFields()) ? 0 : NaN;
  if (f.shieldStarted !== true || f.shieldBank !== 0 || f.wingsReleased !== released ||
      !chuteReady(f) || f.shieldHeight <= TITAN_CHUTE.floor || f.shieldHeight >= START) return NaN;
  const depth = column(f.shieldHeight) - column(START);
  const speed = factor => TERMINAL + (SPEED - TERMINAL) * Math.exp(-factor * depth);
  const range = released ? TITAN_CHUTE.drift : (START - f.shieldHeight) * 0.0005;
  if (!(f.shieldSpeed >= speed(1.95) - 1e-6 && f.shieldSpeed <= speed(1) + 1e-6 &&
      Math.abs(f.titanOffset) <= range + 1e-6)) return NaN;
  // Every descent samples heat within one step below 240 km, near peak heating.
  // Reverse the minimum drag since then to bound the speed at that sample.
  const peak = 240000;
  const minDepth = column(f.shieldHeight) - column(peak - fallRate * maxStep);
  const minSpeed = TERMINAL + (f.shieldSpeed - TERMINAL) * Math.exp(minDepth);
  if (heating(peak, minSpeed) >= 1) return NaN;
  return entryTime(f.shieldHeight) + (released ? canopyTime(f.shieldHeight) : 0);
}
