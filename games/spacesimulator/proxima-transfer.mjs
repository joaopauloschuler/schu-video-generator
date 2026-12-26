import { clamp } from './departure.mjs';
import { matches } from './snapshot.mjs';
import { YEAR, GAMMA, PROXIMA_LY, PUSH_YEARS, coastYears, arrivalYears, crossingMotion } from './proxima-motion.mjs';

// Module offset in metres and collar rotation in 15° detents. +x right, +y up.
const ports = {
  proximaDrive: ['Propulsion', -1.4, 0.8, 0],
  proximaHab: ['Habitat', 1.8, 1.4, -1],
  proximaLab: ['Research lab', -1.2, -1.8, 2],
};
export const PROXIMA_TRANSFER_STAGES = [...Object.keys(ports), 'proximaSail', 'proximaBeam',
  'proximaCruise', 'proximaEva', 'proximaReturn', 'proximaCoast', 'proximaBrake'];
export const proximaTransferring = ({ stage }) => PROXIMA_TRANSFER_STAGES.includes(stage);
const assembly = stage => Object.hasOwn(ports, stage);
const dust = stage => stage === 'proximaCruise' || stage === 'proximaCoast';
const outside = stage => stage === 'proximaEva' || stage === 'proximaReturn';

export function proximaTransferTap({ stage }, code) {
  if (assembly(stage)) return code === 'KeyQ' || code === 'KeyE';
  if (dust(stage)) return ['KeyW', 'KeyA', 'KeyS', 'KeyD'].includes(code);
  return code === 'Space' && (stage === 'proximaReturn' || stage === 'proximaBrake');
}

const BEAM = 10, LOCK_LIMIT = 4, BAND = 5, BRAKE = 6;
const sectors = [[-2, 0], [1, 1], [2, -1], [-1, 0]];
const PATCH_X = 3.6, PATCH_Y = 2.4, PATCH_TIME = 2;
const EVA_SPEED = 1.5, EVA_THRUST = 4, TETHER = 6;
const HALFWAY = coastYears(PROXIMA_LY / 2), APPROACH = coastYears(PROXIMA_LY - 1.12);
const OPEN = 3, CLOSE = 8, approachYear = t => APPROACH + 0.06 * t;
const cap = (n, limit) => n >= limit - 1e-9 ? limit : n;
const beamCenter = t => 2 * Math.sin(2 * Math.PI * t / BEAM);
const evaYear = f => HALFWAY + f.evaSeconds * GAMMA / YEAR;
const stop = v => v * Math.abs(v) / (2 * EVA_THRUST);

function phase(stage) {
  const [, x, y, roll] = assembly(stage) ? ports[stage] : [];
  const back = stage === 'proximaReturn';
  return {
    stage, crossingTime: 0, trimX: back ? PATCH_X : x ?? 0, trimY: back ? PATCH_Y : y ?? 0,
    collarRoll: roll ?? 0, collarGap: assembly(stage) ? 1 : 0, lockLoss: 0, evaVx: 0, evaVy: 0,
  };
}

/** Leave the Kestrel docking pose and conventional propellant alone. */
export function proximaTransferFields() {
  return { ...phase('proximaDrive'), ...crossingMotion(0), crossingEpoch: 0, brakeRange: 0, brakeArmed: false,
    deflector: 100, evaSeconds: 0, patched: false };
}

function next(f) {
  Object.assign(f, phase(PROXIMA_TRANSFER_STAGES[PROXIMA_TRANSFER_STAGES.indexOf(f.stage) + 1]));
}

function travel(f, years) {
  Object.assign(f, crossingMotion(years, f.brakeRange));
  f.missionTime = f.crossingEpoch + YEAR * years;
}

/** Shared targets for instruments, ship view and contact checks. */
export function proximaTransferPlan(f) {
  const { stage, trimX, trimY, crossingTime: t } = f;
  if (assembly(stage)) {
    const offset = Math.hypot(trimX, trimY);
    return { module: ports[stage][0], offset, ready: offset <= 0.4 && !f.collarRoll };
  }
  if (stage === 'proximaSail') return { progress: t / 2 };
  if (stage === 'proximaBeam') {
    const targetX = beamCenter(t);
    return { targetX, progress: t / BEAM, ready: Math.abs(trimX - targetX) <= 1.2, reserve: LOCK_LIMIT - f.lockLoss,
      sunAU: 1 + f.lightYears * 63241.077 };
  }
  if (dust(stage)) {
    const band = (stage === 'proximaCruise' ? 0 : 2) + (t >= BAND ? 1 : 0);
    const [targetX, targetY] = sectors[band];
    return { band, targetX, targetY, ready: trimX === targetX && trimY === targetY,
      secondsLeft: BAND - t % BAND, progress: t / (2 * BAND) };
  }
  if (outside(stage)) {
    const back = stage === 'proximaReturn';
    const targetX = back ? 0 : PATCH_X, targetY = back ? 0 : PATCH_Y;
    const dx = targetX - trimX, dy = targetY - trimY;
    const distance = Math.hypot(dx, dy), speed = Math.hypot(f.evaVx, f.evaVy);
    return { targetX, targetY, distance, speed, tether: TETHER, progress: back ? 1 : t / PATCH_TIME,
      dx: dx - stop(f.evaVx), dy: dy - stop(f.evaVy), secondsLeft: (back ? 120 : 60) - f.evaSeconds,
      ready: distance <= 0.65 && speed < 0.18 };
  }
  return { progress: f.brakeRange ? t / BRAKE : 0, ready: !f.brakeRange && t >= OPEN && t < CLOSE,
    secondsLeft: f.brakeRange ? BRAKE - t : (t < OPEN ? OPEN : CLOSE) - t };
}

function moduleDock(f, { right = 0, up = 0, forward = 0, brake }, dt) {
  f.trimX = clamp(f.trimX + right * dt, -3, 3);
  f.trimY = clamp(f.trimY + up * dt, -3, 3);
  f.collarRoll = clamp(f.collarRoll + forward, -4, 4);
  if (!brake) return;
  f.collarGap = Math.max(0, f.collarGap - dt / 2);
  if (f.collarGap > 1e-9) return;
  if (!proximaTransferPlan(f).ready) f.result = 'Module collision';
  else next(f);
}

function beam(f, right, dt) {
  if (!f.crossingTime && !right) return;
  f.crossingTime = cap(f.crossingTime + dt, BEAM);
  f.trimX = clamp(f.trimX + right * dt * 2.5, -3, 3);
  if (!proximaTransferPlan(f).ready) f.lockLoss += dt;
  // Allow six pilot seconds for the outer planets, then increase time warp smoothly.
  const progress = f.crossingTime / BEAM, warp = Math.max(0, (progress - .6) / .4);
  travel(f, .06 * progress + (PUSH_YEARS - .06) * warp ** 2);
  if (f.lockLoss >= LOCK_LIMIT) f.result = 'Laser lock lost';
  else if (f.crossingTime === BEAM) next(f);
}

function shield(f, right, up, dt) {
  f.trimX = clamp(f.trimX + right, -2, 2);
  f.trimY = clamp(f.trimY + up, -1, 1);
  if (!f.crossingTime && !f.trimX && !f.trimY) return;
  const { band, ready } = proximaTransferPlan(f);
  const end = BAND * (1 + band % 2);
  const overrun = f.crossingTime + dt - end;
  f.crossingTime = cap(f.crossingTime + dt, end);
  const start = band < 2 ? PUSH_YEARS : evaYear(f);
  const finish = band < 2 ? HALFWAY : APPROACH;
  travel(f, f.crossingTime === 2 * BAND ? finish : start + (finish - start) * f.crossingTime / (2 * BAND));
  if (f.crossingTime < end) return;
  if (!ready) f.deflector = Math.max(0, f.deflector - 40);
  if (!f.deflector) f.result = 'Deflector breached';
  else if (band % 2) {
    if (band === 1) f.deflector -= 12; // A fragment punctures the coolant loop even on a clean intercept.
    next(f);
  } else if (overrun > 0) shield(f, 0, 0, overrun);
}

function spacewalk(f, right, up, brake, dt) {
  const back = f.stage === 'proximaReturn';
  if (!f.evaSeconds && !(right || up)) return;
  f.evaSeconds += dt;
  travel(f, evaYear(f));
  const rate = EVA_SPEED / Math.max(1, Math.hypot(right, up));
  const thrust = v => clamp(v, -EVA_THRUST * dt, EVA_THRUST * dt);
  const vx = f.evaVx + thrust(right * rate - f.evaVx), vy = f.evaVy + thrust(up * rate - f.evaVy);
  f.trimX += (vx + f.evaVx) * dt / 2;
  f.trimY += (vy + f.evaVy) * dt / 2;
  f.evaVx = vx;
  f.evaVy = vy;
  // A taut tether cancels only outward speed. The astronaut can still swing along the hull.
  const length = Math.hypot(f.trimX, f.trimY);
  if (length > TETHER) {
    const x = f.trimX / length, y = f.trimY / length;
    const outward = Math.max(0, x * vx + y * vy);
    f.trimX = x * TETHER;
    f.trimY = y * TETHER;
    f.evaVx -= outward * x;
    f.evaVy -= outward * y;
  }
  const p = proximaTransferPlan(f);
  if (p.secondsLeft <= 1e-9) f.result = 'EVA timeout';
  else if (!p.ready) f.crossingTime = 0;
  else if (brake) {
    if (back) return next(f);
    f.crossingTime += dt;
    if (f.crossingTime >= PATCH_TIME - 1e-9) {
      f.patched = true;
      f.deflector += 12;
      next(f);
    }
  }
}

function decelerate(f, brake, dt) {
  if (!f.brakeArmed && !brake) return;
  f.brakeArmed = true;
  if (!f.brakeRange) {
    if (brake && proximaTransferPlan(f).ready) {
      f.brakeRange = PROXIMA_LY - f.lightYears;
      f.crossingTime = 0;
    } else {
      const elapsed = f.crossingTime + dt;
      f.crossingTime = Math.abs(elapsed - OPEN) < 1e-9 ? OPEN : cap(elapsed, CLOSE);
      travel(f, approachYear(f.crossingTime));
      if (f.crossingTime === CLOSE) f.result = 'Missed Proxima';
      return;
    }
  }
  f.crossingTime = cap(f.crossingTime + dt, BRAKE);
  const end = arrivalYears(f.brakeRange);
  const start = coastYears(PROXIMA_LY - f.brakeRange);
  travel(f, end - (end - start) * (1 - f.crossingTime / BRAKE));
  if (f.crossingTime === BRAKE) return 'arrival';
}

/** Pilot seconds. Keep the short control pulses discrete even when stepping a longer interval. */
export function flyProximaTransfer(f, controls, dt) {
  if (f.result || !proximaTransferring(f) || (f.brakeRange && f.crossingTime === BRAKE)) return;
  f.elapsed += dt;
  const { stage } = f;
  if (assembly(stage) || stage === 'proximaSail') {
    f.missionTime += dt;
    if (assembly(stage)) return moduleDock(f, controls, dt);
    if (controls.brake) f.crossingTime += dt;
    if (f.crossingTime >= 2 - 1e-9) {
      f.crossingEpoch = f.missionTime;
      next(f);
    }
    return;
  }
  let { right = 0, up = 0, brake } = controls;
  do {
    const t = Math.min(dt, 1 / 60);
    if (stage === 'proximaBeam') beam(f, right, t);
    else if (dust(stage)) {
      shield(f, right, up, t);
      right = up = 0;
    } else if (outside(stage)) spacewalk(f, right, up, brake, t);
    else return decelerate(f, brake, dt);
    dt -= t;
  } while (dt > 1e-10 && stage === f.stage && !f.result);
}

/** Check fresh stage boundaries. Local flight owns its stage and its clock after the handoff. */
export function safeProximaTransfer(f) {
  const { stage, missionTime, crossingEpoch, deflector, brakeRange, evaSeconds } = f;
  if (f.result || !(missionTime > 0) ||
      ![missionTime, crossingEpoch, brakeRange, evaSeconds].every(Number.isFinite)) return false;
  const local = !proximaTransferring(f);
  const expected = { ...proximaTransferFields(), ...phase(stage) };
  if (assembly(stage) || stage === 'proximaSail') return matches(f, expected);
  if (!(crossingEpoch > 0)) return false;
  const patched = local || ['proximaReturn', 'proximaCoast', 'proximaBrake'].includes(stage);
  if (patched) {
    const back = stage === 'proximaReturn';
    if (!(evaSeconds > (back ? 4 : 6) && evaSeconds < (back ? 60 : 120))) return false;
    expected.evaSeconds = evaSeconds;
  }
  if (patched || stage === 'proximaEva') {
    if (![100, 60, 20].includes(deflector + (patched ? 0 : 12))) return false;
    expected.deflector = deflector;
  }
  let years;
  if (local) {
    const remaining = t => PROXIMA_LY - crossingMotion(approachYear(t)).lightYears;
    if (!(brakeRange > remaining(CLOSE) && brakeRange <= remaining(OPEN))) return false;
    years = arrivalYears(brakeRange);
    Object.assign(expected, { brakeRange, brakeArmed: true, crossingTime: BRAKE });
  } else if (stage === 'proximaBrake') years = APPROACH;
  else if (outside(stage) || stage === 'proximaCoast') years = evaYear(f);
  else years = stage === 'proximaCruise' ? PUSH_YEARS : 0;
  const clock = crossingEpoch + years * YEAR;
  return (local ? missionTime >= clock : missionTime === clock) &&
    matches(f, { ...expected, crossingEpoch, patched, ...crossingMotion(years, brakeRange) });
}
