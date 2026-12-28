import { clamp } from './departure.mjs';
import { BURN } from './return.mjs';

export const EUROPA_TRANSFER_CAPACITY = 12000; // m/s, including the trip home
export const DAY = 86400;
const LOCK_TIME = 8; // pilot seconds from the first steering tap
const FLYBY_TIME = 7200;
const TOP_WARP = 3;

// Guided tour. The interplanetary legs use scheduled flight times. At each
// encounter we solve the unpowered hyperbolic turn in the body's frame.
const GANYMEDE = { body: 'ganymede', radius: 2634, mu: 9887, speed: 4.7, aim: 500, step: 100 };
const passes = {
  venusAim: { body: 'venus', radius: 6052, mu: 324859, speed: 6.6, aim: 800, step: 100, field: 'venusPass' },
  earthAim: { body: 'earth', radius: 6371, mu: 398600, speed: 9, aim: 700, step: 100, field: 'earthPass' },
  ganymedeBrake: { ...GANYMEDE, field: 'brakePass' },
  ganymedeBoost: { ...GANYMEDE, field: 'boostPass' },
  terraAim: { body: 'earth', aim: 65, step: 5, field: 'returnPass' },
};
const belts = { approachBelt: 'approachPath', escapeBelt: 'escapePath' };
const paths = [
  { name: 'Direct', hours: 42, cost: 0, wear: 36 },
  { name: 'Inclined', hours: 54, cost: 350, wear: 12 },
  { name: 'Polar', hours: 72, cost: 900, wear: 0 },
];
const coasts = {
  venusFlyby: { from: 'earth', to: 'venus', days: 150, dailyWarp: 25, pass: 'venusAim' },
  earthFlyby: { from: 'venus', to: 'earth', days: 320, dailyWarp: 40, pass: 'earthAim' },
  jupiterCruise: { from: 'earth', to: 'ganymede', days: 960, dailyWarp: 80 },
  europaCoast: { from: 'ganymede', to: 'europa', belt: 'approachBelt' },
  escapeCoast: { from: 'europa', to: 'ganymede', belt: 'escapeBelt' },
  terraCoast: { from: 'ganymede', to: 'earth', days: 1000, dailyWarp: 80 },
};
const OUT = ['venusAim', 'venusFlyby', 'earthAim', 'earthFlyby', 'jupiterCruise', 'ganymedeBrake',
  'approachBelt', 'europaCoast', 'europaCapture'];
const HOME = ['escapeBelt', 'escapeCoast', 'ganymedeBoost', 'terraCoast', 'terraAim'];
export const EUROPA_TRANSFER_STAGES = [...OUT, ...HOME];
export const europaTransferring = ({ stage }) => EUROPA_TRANSFER_STAGES.includes(stage);
export const europaTransferTap = europaTransferring;
export const europaTransferCoast = ({ stage }) => Object.hasOwn(coasts, stage);
export const europaTransferMap = flight => europaTransferCoast(flight) ? flight.showTrajectory :
  Object.hasOwn(passes, flight.stage) || Object.hasOwn(belts, flight.stage);

/** Apply as a patch. The homebound handoff keeps the outbound burn and radiation history. */
export function europaTransferFields(homebound) {
  if (homebound) return { stage: HOME[0], homebound: true };
  return {
    stage: OUT[0], homebound: false, venusPass: 4, earthPass: -3, brakePass: 4, boostPass: -4,
    returnPass: -4, fastTransfer: false, approachPath: 1, escapePath: 1, entryBurn: 0,
    outwardEpoch: 0, returnEpoch: 0, coastStart: 0, coastSeconds: 0, warpIndex: TOP_WARP,
    showTrajectory: false, lockStarted: false,
  };
}

function encounter(flight, stage) {
  const { field, body, radius, mu, speed, aim, step } = passes[stage];
  const offset = flight[field];
  const periapsis = aim + offset * step;
  const inside = Math.abs(offset) <= 1;
  const timed = body === 'ganymede';
  const base = { body, periapsis, offset, aim, step, inside, timed };
  if (stage === 'terraAim') return { ...base, cost: 250 + 15 * Math.abs(offset), entryBurn: BURN - 4 * offset };
  // Magnitude of the velocity vector change, then the impulse needed
  // to steer the outgoing asymptote back onto the scheduled leg.
  const turn = km => 2 * Math.asin(1 / (1 + (radius + km) * speed ** 2 / mu));
  const angle = turn(periapsis);
  const delta = Math.round(2000 * speed * Math.sin(angle / 2));
  const trim = Math.round(2000 * speed * Math.sin(Math.abs(angle - turn(aim)) / 2));
  const burn = body === 'venus' ? 4000 + (flight.fastTransfer ? 450 : 0) : body === 'earth' ? 320 : 0;
  // Approach on the leading side for braking and the trailing side for escape.
  const cost = trim + (timed ? (stage === 'ganymedeBrake' ? 3300 : 3450) - delta : burn);
  return { ...base, angle, delta, trim, cost };
}

function coast(flight, stage) {
  const leg = coasts[stage];
  const choice = leg.belt && flight[belts[leg.belt]];
  const route = leg.belt && paths[choice];
  const days = stage === 'jupiterCruise' && flight.fastTransfer ? 720 : leg.days;
  const duration = route ? route.hours * 3600 : days * DAY;
  const top = route ? 6 * 3600 : leg.dailyWarp * DAY;
  const warp = [1, 3600, top / 4, top][flight.warpIndex];
  const pass = leg.pass && encounter(flight, leg.pass);
  return { ...leg, route, choice, duration, warp, pass, progress: flight.coastSeconds / duration };
}

const capture = 550;
const departure = 650;
// Every pass inside either return corridor must remain affordable.
const worstBurn = stage => Math.max(...[-1, 0, 1].map(offset =>
  encounter({ [passes[stage].field]: offset }, stage).cost));
const homeReserve = departure + worstBurn('ganymedeBoost') + worstBurn('terraAim');

function belt(flight, stage) {
  const choice = flight[belts[stage]];
  const route = paths[choice];
  const cost = route.cost + (stage === 'escapeBelt' ? departure : 0);
  const reserve = stage === 'escapeBelt' ? homeReserve - departure : capture + homeReserve;
  return { route, choice, cost, reserve };
}

/** Preview a pass, belt crossing, guided coast or capture at the current settings. */
export function europaTransferPlan(flight) {
  const { stage, propellant, condition } = flight;
  if (europaTransferCoast(flight)) return coast(flight, stage);
  const pass = Object.hasOwn(passes, stage);
  const plan = pass ? encounter(flight, stage) : stage === 'europaCapture' ? { cost: capture, reserve: homeReserve } :
    belt(flight, stage);
  const remaining = propellant - plan.cost;
  const affordable = remaining >= (plan.reserve ?? 0);
  const safe = condition > (plan.route?.wear ?? 0);
  const ready = affordable && safe && (!pass || plan.inside);
  const approach = flight.coastSeconds / FLYBY_TIME;
  return { ...plan, remaining, affordable, safe, ready, approach, secondsLeft: LOCK_TIME * (1 - approach) };
}

function next(flight) {
  flight.stage = EUROPA_TRANSFER_STAGES[EUROPA_TRANSFER_STAGES.indexOf(flight.stage) + 1];
  flight.coastStart = europaTransferCoast(flight) || passes[flight.stage]?.body === 'ganymede' ? flight.missionTime : 0;
  flight.coastSeconds = 0;
  flight.lockStarted = flight.showTrajectory = false;
  flight.warpIndex = TOP_WARP;
}

function advance(flight, { forward, brake }, dt) {
  flight.warpIndex = clamp(flight.warpIndex + forward, 0, TOP_WARP);
  if (brake) flight.showTrajectory = !flight.showTrajectory;
  const plan = coast(flight, flight.stage);
  const previous = flight.coastSeconds;
  const seconds = Math.min(plan.duration, previous + dt * plan.warp);
  flight.missionTime = flight.coastStart + seconds;
  flight.coastSeconds = seconds;
  if (plan.route) {
    // Peak flux halfway through the crossing. Round cumulative wear so
    // changing warp or replaying a fractional tick cannot change the dose.
    const dose = t => Math.round(plan.route.wear * t * t * (3 - 2 * t));
    flight.condition -= dose(seconds / plan.duration) - dose(plan.progress);
  }
  if (seconds === plan.duration) next(flight);
}

/** Commands are single taps. The first Ganymede steering pulse starts the timed pass. */
export function flyEuropaTransfer(flight, { right = 0, up = 0, forward = 0, brake = false }, dt) {
  if (flight.result) return;
  flight.elapsed += dt;
  const { stage } = flight;
  if (europaTransferCoast(flight)) return advance(flight, { forward, brake }, dt);
  if (stage === 'venusAim' && up) flight.fastTransfer = up > 0;
  const pass = passes[stage];
  const path = belts[stage];
  if (path) flight[path] = clamp(flight[path] + right, 0, paths.length - 1);
  if (pass) flight[pass.field] = clamp(flight[pass.field] + right, -5, 5);
  if (pass?.body === 'ganymede') {
    if (right) flight.lockStarted = true;
    if (!flight.lockStarted) return;
    const seconds = Math.min(FLYBY_TIME - flight.coastSeconds, dt * FLYBY_TIME / LOCK_TIME);
    flight.coastSeconds += seconds;
    flight.missionTime = flight.coastStart + flight.coastSeconds;
    if (flight.coastSeconds === FLYBY_TIME) {
      if (!europaTransferPlan(flight).ready) {
        flight.result = 'Missed Ganymede';
        return;
      }
      brake = true;
    }
  }
  if (!brake) return;
  const plan = europaTransferPlan(flight);
  if (!plan.ready) return;
  if (plan.timed) flight.missionTime = flight.coastStart + FLYBY_TIME;
  if (stage === OUT[0]) flight.outwardEpoch = flight.missionTime;
  if (stage === HOME[0]) flight.returnEpoch = flight.missionTime;
  flight.propellant -= plan.cost;
  if (stage === 'europaCapture') return 'captured';
  if (stage === 'terraAim') {
    flight.entryBurn = plan.entryBurn;
    return 'entry';
  }
  next(flight);
}

/** Validate only fresh stage boundaries, including the ice sortie and Earth entry handoffs. */
export function safeEuropaTransfer(flight, { maxDockWear = 100 } = {}) {
  const { stage, propellant, missionTime, homebound, outwardEpoch, returnEpoch } = flight;
  const initial = europaTransferFields(false);
  const moving = europaTransferCoast(flight) || passes[stage]?.body === 'ganymede';
  if (flight.result || !(missionTime > 0) || flight.coastSeconds !== 0 ||
      flight.coastStart !== (moving ? missionTime : 0) || flight.warpIndex !== TOP_WARP ||
      flight.lockStarted !== false || flight.showTrajectory !== false || typeof flight.fastTransfer !== 'boolean') return false;
  const entry = stage === 'entry';
  const local = !europaTransferring(flight) && !entry;
  if (homebound !== (entry || HOME.includes(stage))) return false;
  const index = local ? OUT.length : entry ? EUROPA_TRANSFER_STAGES.length : EUROPA_TRANSFER_STAGES.indexOf(stage);
  if (index ? !(outwardEpoch > 0) : outwardEpoch !== 0 || flight.fastTransfer) return false;
  if (index <= OUT.length && returnEpoch !== 0) return false;
  let fuel = EUROPA_TRANSFER_CAPACITY, condition = 100, time = outwardEpoch;
  for (const [i, name] of EUROPA_TRANSFER_STAGES.entries()) {
    const field = passes[name]?.field ?? belts[name];
    if (i >= index) {
      if (field && flight[field] !== initial[field]) return false;
      continue;
    }
    if (field && !Number.isInteger(flight[field])) return false;
    if (belts[name] && !paths[flight[field]]) return false;
    if (name === HOME[0]) {
      if (returnEpoch < time) return false;
      time = returnEpoch;
    }
    const plan = europaTransferPlan({ ...flight, stage: name, propellant: fuel, condition });
    if (plan.duration) {
      time += plan.duration;
      condition -= plan.route?.wear ?? 0;
    } else {
      if (!plan.ready) return false;
      fuel -= plan.cost;
      if (plan.timed) time += FLYBY_TIME;
    }
  }
  if (index && (local || stage === HOME[0] ? missionTime < time : missionTime !== time)) return false;
  // Replay above prices the completed burns. At a coast boundary the dose is
  // still ahead, and damage on the ice can make the cheapest escape lethal.
  const crossing = stage === 'europaCoast' || stage === 'escapeCoast';
  const hull = flight.condition - (crossing ? coast(flight, stage).route.wear : 0);
  if (hull <= 0) return false;
  const beforeCapture = stage === 'europaCoast' || stage === 'europaCapture';
  if (beforeCapture || local || stage === HOME[0]) {
    const available = fuel - (beforeCapture ? capture : 0);
    if (!paths.some(path => hull > path.wear && available >= homeReserve + path.cost)) return false;
  }
  // Outside the belts only the Kestrel and orbiter dockings can cost hull strength.
  const wear = condition - flight.condition;
  return fuel === propellant && flight.condition > 0 && wear >= 0 && wear <= maxDockWear * (homebound ? 2 : 1) &&
    flight.entryBurn === (entry ? encounter(flight, 'terraAim').entryBurn : 0);
}
