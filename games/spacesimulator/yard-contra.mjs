import { CATALOG } from './yard-catalog.mjs';

export const G = 9.80665;

/**
 * Fictional Searl-inspired rollers collect heat from ambient air at rest.
 * intakeKW is the sum of the healthy collectors' sea-level ratings.
 * Lift opposes local gravity across the whole vehicle, independent of attitude.
 */
export function contraPerformance({
  intakeKW = CATALOG.contra.intakeKW, temperatureK = 0, densityKgM3 = 0,
  field = 1, massKg = 0, gravity = G, climbMS = 0,
} = {}) {
  const flux = Math.min(1.4, Math.max(0,densityKgM3) / 1.225 * (Math.max(0,temperatureK) / 288.15) ** 2);
  const availableKW = intakeKW * flux;
  const weightN = massKg * gravity;
  const liftPerKW = 245;
  // Hover damps vertical drift, subject to the very same intake limit.
  const request = field === 'hover'
    ? (availableKW ? massKg * (gravity - .8 * climbMS) / (availableKW * liftPerKW) : 0)
    : field;
  const level = Math.min(1,Math.max(0,request));
  const heatDrawKW = availableKW * level;
  const liftN = heatDrawKW * liftPerKW;
  return {
    intakeKW, temperatureK, densityKgM3, availableKW, level, heatDrawKW,
    outputKW: heatDrawKW * .4, wasteKW: heatDrawKW * .04,
    liftN, relief: weightN > 0 ? liftN / weightN : 0,
  };
}
