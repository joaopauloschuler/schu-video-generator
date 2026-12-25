import { clamp } from './departure.mjs';

// The probe picks a heading at each 25 m depth mark. One character per
// segment keeps the complete tunnel immutable across recorder snapshots.
export const SHELL_DEPTH = 6000;
export const ICE_STEP = 25;
export const ICE_REACH = 400;
const SIDE_STEP = 20;
const SLOPE = SIDE_STEP / ICE_STEP;
const MELT_SPEED = 200;
export const WINCH_SLOW = 220;
const WINCH_SPEED = 500;
// A load of exactly 100% must fail on the same tick even after many fractional inputs.
const cappedLoad = value => value >= 1 - 1e-12 ? 1 : Math.max(0, value);
export const LENSES = [
  { x: -170, depth: 900, rx: 315, ry: 200 },
  { x: 140, depth: 2300, rx: 280, ry: 190 },
  { x: -135, depth: 3650, rx: 300, ry: 180 },
  { x: 165, depth: 5050, rx: 340, ry: 210 },
];

export function boreFields() {
  return { iceX: 0, iceDepth: 0, icePath: '', probeHeat: 0, melting: false, breakthrough: false,
    vialAttached: false, tension: 0, winchRate: 0, vialRecovered: false };
}

/** Apply only when the sub returns to the probe carrying a sealed vial. */
export const europaWinchFields = () => ({ stage: 'iceWinch', vialAttached: true });

export const iceSlope = code => code === 'R' ? SLOPE : code === 'L' ? -SLOPE : 0;

// Minimum squared distance of the swept segment in each lens's unit circle.
function intersects(x, depth, endX, endDepth) {
  return LENSES.some(lens => {
    if (depth > lens.depth + lens.ry || endDepth < lens.depth - lens.ry) return false;
    const u = (x - lens.x) / lens.rx, v = (depth - lens.depth) / lens.ry;
    const du = (endX - x) / lens.rx, dv = (endDepth - depth) / lens.ry;
    const t = clamp(-(u * du + v * dv) / (du * du + dv * dv), 0, 1);
    return (u + du * t) ** 2 + (v + dv * t) ** 2 <= 1;
  });
}

/** Replay all headings. A valid tunnel reaches the ocean without crossing any lens. */
export function validIcePath(path) {
  if (typeof path !== 'string' || path.length !== SHELL_DEPTH / ICE_STEP || /[^LDR]/.test(path)) return false;
  let x = 0, depth = 0;
  for (const code of path) {
    const end = x + iceSlope(code) * ICE_STEP;
    if (Math.abs(end) > ICE_REACH || intersects(x, depth, end, depth + ICE_STEP)) return false;
    depth += ICE_STEP;
    x = end;
  }
  return true;
}

/** Position on the actual bore, including partial segments at either end of a tick. */
export function tunnelX(path, depth) {
  let x = 0;
  for (let i = 0; i < path.length && depth > 0; i++, depth -= ICE_STEP) {
    x += iceSlope(path[i]) * Math.min(depth, ICE_STEP);
  }
  return x;
}

/** Clear the next lens on its open side, leaving room for the pilot to release the key. */
export function iceRoute({ iceDepth, iceX }) {
  const lens = LENSES.find(rock => iceDepth < rock.depth + rock.ry);
  if (!lens) return { steer: 0 };
  const side = -Math.sign(lens.x);
  const clear = iceX * side >= lens.rx - Math.abs(lens.x) + 85;
  return { lens, steer: clear ? 0 : side };
}

export function meltIce(flight, { right = 0, forward = 0 }, dt) {
  flight.melting = Boolean(right || forward > 0);
  if (!flight.melting) {
    const cooling = Math.min(flight.probeHeat, dt * 0.4);
    flight.probeHeat -= cooling;
    flight.missionTime += cooling / 0.4 * 86400;
    return;
  }
  let travel = MELT_SPEED * dt;
  while (travel > 1e-8) {
    const { iceDepth, iceX, icePath } = flight;
    if (iceDepth === icePath.length * ICE_STEP) {
      const steer = Math.abs(iceX + right * SIDE_STEP) <= ICE_REACH ? right : 0;
      flight.icePath += steer > 0 ? 'R' : steer < 0 ? 'L' : 'D';
    }
    const end = flight.icePath.length * ICE_STEP;
    const depth = end - iceDepth <= travel + 1e-8 ? end : iceDepth + travel;
    const seconds = (depth - iceDepth) / MELT_SPEED;
    flight.iceDepth = depth;
    flight.iceX = tunnelX(flight.icePath, depth);
    flight.probeHeat = cappedLoad(flight.probeHeat + seconds * 0.1);
    flight.missionTime += seconds * 86400;
    if (intersects(iceX, iceDepth, flight.iceX, depth)) flight.result = 'Rock strike';
    else if (flight.probeHeat >= 1) flight.result = 'Cryobot overheated';
    if (flight.result) {
      flight.melting = false;
      return;
    }
    if (depth === SHELL_DEPTH) {
      flight.breakthrough = true;
      flight.melting = false;
      flight.probeHeat = 0;
      return 'dive';
    }
    travel -= depth - iceDepth;
  }
}

/** The winch pays for the length of each diagonal. Slower retrieval eases the load. */
export function winchVial(flight, { forward = 0 }, dt) {
  if (!flight.vialAttached || !flight.breakthrough) return;
  flight.winchRate = forward > 0 ? WINCH_SPEED : forward < 0 ? WINCH_SLOW : 0;
  if (!forward) {
    const relief = Math.min(flight.tension, dt * 0.4);
    flight.tension -= relief;
    flight.missionTime += relief / 0.4 * 900;
    return;
  }
  while (dt > 1e-10 && flight.iceDepth > 0) {
    const segment = Math.ceil(flight.iceDepth / ICE_STEP) - 1;
    const diagonal = iceSlope(flight.icePath[segment]) !== 0;
    const speed = flight.winchRate / (diagonal ? Math.hypot(1, SLOPE) : 1);
    const start = segment * ICE_STEP;
    const seconds = Math.min(dt, (flight.iceDepth - start) / speed);
    const depth = flight.iceDepth - seconds * speed;
    flight.iceDepth = depth < start + 1e-8 ? start : depth;
    flight.iceX = tunnelX(flight.icePath, flight.iceDepth);
    flight.missionTime += seconds * 900;
    const load = forward < 0 ? -0.22 : diagonal ? 0.24 : 0.075;
    flight.tension = cappedLoad(flight.tension + load * seconds);
    if (flight.tension === 1) {
      flight.result = 'Cable snapped';
      flight.winchRate = 0;
      return;
    }
    dt -= seconds;
  }
  if (flight.iceDepth === 0) {
    flight.vialRecovered = true;
    flight.tension = flight.winchRate = 0;
    flight.stage = 'europaLift';
  }
}
