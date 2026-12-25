import { clamp } from './departure.mjs';
import { BURN } from './return.mjs';
import { flyTitanEntry, titanEntryDuration, titanEntryFields, titanEntryPlan } from './titan-entry.mjs';

export const TITAN_TRANSFER_CAPACITY = 16200; // m/s at Kestrel, including the ascent and return
export const DAY = 86400;
const OUT = ['saturnBurn', 'saturnCoast', 'cassiniPass', 'titanCoast', 'titanShield', 'titanCanopy'];
const HOME = ['titanLaunch', 'titanClimb', 'titanBoost', 'titanHome', 'titanEarth'];
export const TITAN_TRANSFER_STAGES = [...OUT, ...HOME];
const legs = {
  saturnCoast: { from: 'earth', to: 'saturn', duration: 2200 * DAY, warp: 200 * DAY },
  titanCoast: { from: 'saturn', to: 'titan', duration: 4 * DAY, warp: DAY / 2 },
  titanClimb: { duration: 1200, warp: 150 },
  titanHome: { from: 'titan', to: 'earth', duration: 2200 * DAY, warp: 200 * DAY },
};
const RING_TIME = 600, SWING_TIME = 7200, ASCENT = 2840;
const atmospheric = stage => stage === 'titanShield' || stage === 'titanCanopy';
const timed = stage => stage === 'cassiniPass' || stage === 'titanBoost';
const moving = stage => timed(stage) || atmospheric(stage) || Object.hasOwn(legs, stage);

export const titanTransferring = ({ stage }) => TITAN_TRANSFER_STAGES.includes(stage);
export const titanTransferTap = (f, code) => titanTransferring(f) && (code === 'Space' || !atmospheric(f.stage));
export const titanTransferCoast = ({ stage }) => Object.hasOwn(legs, stage) && stage !== 'titanClimb';
export const titanTransferMap = f => (titanTransferCoast(f) && f.showTrajectory) ||
  timed(f.stage) || atmospheric(f.stage) || f.stage === 'titanEarth';

/** Apply as a patch after service or pickup. The mothership keeps its fuel and ring damage. */
export function titanTransferFields(homebound) {
  if (homebound) return { stage: HOME[0], homebound: true };
  return {
    stage: OUT[0], homebound: false, fastTransfer: false, ringOffset: 6, ringAngle: 6,
    titanPass: -4, returnPass: 3, entryBurn: 0, outwardEpoch: 0, returnEpoch: 0,
    coastStart: 0, coastSeconds: 0, warpIndex: 3, showTrajectory: false, lockStarted: false,
    ...titanEntryFields(),
  };
}

function coast(f) {
  const leg = legs[f.stage];
  const duration = f.stage === 'saturnCoast' && f.fastTransfer ? 1600 * DAY : leg.duration;
  const warp = [1, Math.min(3600, leg.warp / 10), leg.warp / 4, leg.warp][f.warpIndex];
  return { ...leg, duration, warp, progress: f.coastSeconds / duration };
}

function swing(offset) {
  // A trailing-side flyby. The body-frame velocity change trims the escape burn.
  const aim = 1200, step = 100, periapsis = aim + offset * step;
  const speed = 3; // km/s at infinity
  const turn = height => 2 * Math.asin(8978 / (8978 + (2575 + height) * speed ** 2));
  const angle = turn(periapsis);
  const delta = Math.round(2000 * speed * Math.sin(angle / 2));
  const correction = Math.round(2000 * speed * Math.sin(Math.abs(angle - turn(aim)) / 2));
  return { body: 'titan', offset, aim, step, periapsis, angle, delta, cost: 3360 - delta + correction };
}

function arrival(offset) {
  return { body: 'earth', offset, aim: 65, step: 5, periapsis: 65 + 5 * offset,
    cost: 200 + 20 * Math.abs(offset), entryBurn: BURN - 4 * offset };
}

const escapeReserve = Math.max(...[-1, 0, 1].map(n => swing(n).cost)) + arrival(1).cost;
const homeReserve = ASCENT + escapeReserve;

function crossing({ ringAngle, ringOffset }) {
  const radial = Math.abs(ringOffset);
  const inside = radial <= 3;
  // The sparse division still contains ice. A shallow trajectory crosses
  // a longer column. Denser ice toward the A and B rings raises the damage.
  const exposure = Math.sin(24 * Math.PI / 180) / Math.sin(ringAngle * Math.PI / 180);
  const wear = inside ? Math.max(0, Math.round((7 + radial ** 2 * 3) * exposure) - 7) : 100;
  const cost = 2450 + (ringAngle / 6 - 1) * 200 + radial * 30;
  return { radius: 119900 + ringOffset * 600, cost, wear, inside, reserve: homeReserve };
}

/** Resolve burn previews, time warp and the live flight instruments from the same state. */
export function titanTransferPlan(f) {
  const { stage, propellant, condition } = f;
  if (atmospheric(stage)) return titanEntryPlan(f);
  if (Object.hasOwn(legs, stage)) return coast(f);
  let plan;
  if (stage === 'saturnBurn') plan = { cost: f.fastTransfer ? 7900 : 7200, days: f.fastTransfer ? 1600 : 2200 };
  else if (stage === 'cassiniPass') plan = crossing(f);
  else if (stage === 'titanLaunch') plan = { cost: ASCENT, reserve: escapeReserve };
  else if (stage === 'titanBoost') plan = { ...swing(f.titanPass), reserve: arrival(1).cost };
  else plan = arrival(f.returnPass);
  const remaining = propellant - plan.cost;
  const affordable = remaining >= (plan.reserve ?? 0);
  const safe = condition > (plan.wear ?? 0);
  const inside = plan.body ? Math.abs(plan.offset) <= 1 : plan.inside ?? true;
  const approach = f.coastSeconds / (stage === 'cassiniPass' ? RING_TIME : SWING_TIME);
  const secondsLeft = (stage === 'cassiniPass' ? 10 : 8) * (1 - approach);
  return { ...plan, remaining, affordable, inside, safe, ready: affordable && inside && safe,
    timed: timed(stage), approach, secondsLeft };
}

function next(f) {
  f.stage = TITAN_TRANSFER_STAGES[TITAN_TRANSFER_STAGES.indexOf(f.stage) + 1];
  f.coastStart = moving(f.stage) ? f.missionTime : 0;
  f.coastSeconds = 0;
  f.warpIndex = 3;
  f.showTrajectory = f.lockStarted = false;
}

function advance(f, duration, warp, dt) {
  f.coastSeconds = Math.min(duration, f.coastSeconds + warp * dt);
  f.missionTime = f.coastStart + f.coastSeconds;
  return f.coastSeconds === duration;
}

/** Tap to steer in space. Hold to bank or steer under canopy. Hand off at wing release and Earth entry. */
export function flyTitanTransfer(f, controls, dt) {
  if (f.result || (!f.homebound && f.wingsReleased) || f.entryBurn) return;
  f.elapsed += dt;
  const { right = 0, up = 0, forward = 0, brake } = controls;
  const { stage } = f;
  if (atmospheric(stage)) return flyTitanEntry(f, controls, dt);
  if (Object.hasOwn(legs, stage)) {
    f.warpIndex = clamp(f.warpIndex + forward, 0, 3);
    if (brake && titanTransferCoast(f)) f.showTrajectory = !f.showTrajectory;
    const { duration, warp } = coast(f);
    if (advance(f, duration, warp, dt)) next(f);
    return;
  }
  if (stage === 'saturnBurn' && right) f.fastTransfer = right > 0;
  if (stage === 'titanEarth') f.returnPass = clamp(f.returnPass + right, -5, 5);
  let plan;
  if (timed(stage)) {
    const rings = stage === 'cassiniPass';
    if (rings) {
      f.ringOffset = clamp(f.ringOffset + right, -7, 7);
      f.ringAngle = clamp(f.ringAngle + up * 6, 6, 30);
    } else f.titanPass = clamp(f.titanPass + right, -5, 5);
    if (right || (rings && up)) f.lockStarted = true;
    if (!f.lockStarted) return;
    const duration = rings ? RING_TIME : SWING_TIME;
    const arrived = advance(f, duration, duration / (rings ? 10 : 8), dt);
    if (!arrived && (rings || !brake)) return;
    plan = titanTransferPlan(f);
    if (!plan.ready) {
      if (arrived) f.result = !rings ? 'Missed Titan boost' : !plan.affordable ? 'Escape fuel short' : 'Ring impact';
      return;
    }
    f.missionTime = f.coastStart + duration;
    if (rings) f.condition -= plan.wear;
  } else {
    if (!brake) return;
    plan = titanTransferPlan(f);
    if (!plan.ready) return;
  }
  if (stage === 'saturnBurn') f.outwardEpoch = f.missionTime;
  if (stage === 'titanLaunch') f.returnEpoch = f.missionTime;
  f.propellant -= plan.cost;
  if (stage === 'titanEarth') {
    f.entryBurn = plan.entryBurn;
    return 'entry';
  }
  next(f);
}

/** Price all completed burns and check only fresh stage boundaries, including before and after the sortie. */
export function safeTitanTransfer(f, { maxDockWear = 100, maxLocalWear = 0 } = {}) {
  const { stage, homebound, missionTime, outwardEpoch, returnEpoch, condition } = f;
  const entry = stage === 'entry';
  const local = !entry && !titanTransferring(f);
  const index = entry ? TITAN_TRANSFER_STAGES.length : local ? OUT.length : TITAN_TRANSFER_STAGES.indexOf(stage);
  if (f.result || !(missionTime > 0) || f.coastSeconds !== 0 || f.coastStart !== (moving(stage) ? missionTime : 0) ||
      f.warpIndex !== 3 || f.showTrajectory !== false || f.lockStarted !== false ||
      homebound !== (entry || HOME.includes(stage)) || typeof f.fastTransfer !== 'boolean') return false;
  const done = name => index > TITAN_TRANSFER_STAGES.indexOf(name);
  if (index ? !(outwardEpoch > 0) : outwardEpoch !== 0 || f.fastTransfer) return false;
  const crossed = done('cassiniPass');
  if (crossed ? !Number.isInteger(f.ringOffset) || Math.abs(f.ringOffset) > 3 ||
      ![6, 12, 18, 24, 30].includes(f.ringAngle) : f.ringOffset !== 6 || f.ringAngle !== 6) return false;
  const validPass = n => Number.isInteger(n) && Math.abs(n) <= 1;
  if (done('titanBoost') ? !validPass(f.titanPass) : f.titanPass !== -4) return false;
  if (entry ? !validPass(f.returnPass) || f.entryBurn !== arrival(f.returnPass).entryBurn :
      f.returnPass !== 3 || f.entryBurn !== 0) return false;

  let fuel = TITAN_TRANSFER_CAPACITY, time = outwardEpoch;
  if (index) fuel -= titanTransferPlan({ ...f, stage: 'saturnBurn' }).cost;
  if (done('saturnCoast')) time += coast({ ...f, stage: 'saturnCoast' }).duration;
  const pass = crossing(f);
  if (crossed) {
    time += RING_TIME;
    fuel -= pass.cost;
    if (fuel < homeReserve) return false;
  }
  const wear = 100 - condition - (crossed ? pass.wear : 0);
  if (!Number.isInteger(condition) || condition <= 0 || wear < 0 ||
      wear > maxDockWear + (local || homebound ? maxLocalWear : 0)) return false;
  if (done('titanCoast')) time += legs.titanCoast.duration;
  const entrySeconds = titanEntryDuration(f, done('titanShield'), done('titanCanopy'));
  if (!Number.isFinite(entrySeconds)) return false;
  time += entrySeconds;
  if (f.titanEpoch !== undefined && Math.abs(f.titanEpoch - time) > 1e-6) return false;
  if (done('titanLaunch')) {
    if (returnEpoch + 1e-6 < time) return false;
    time = returnEpoch;
    fuel -= ASCENT;
  } else if (returnEpoch !== 0) return false;
  if (done('titanClimb')) time += legs.titanClimb.duration;
  if (done('titanBoost')) {
    time += SWING_TIME;
    fuel -= swing(f.titanPass).cost;
  }
  if (done('titanHome')) time += legs.titanHome.duration;
  if (entry) fuel -= arrival(f.returnPass).cost;
  const onTitan = local || stage === 'titanLaunch';
  return f.propellant === fuel && (!index || (onTitan ? missionTime + 1e-6 >= time : Math.abs(missionTime - time) < 1e-6));
}
