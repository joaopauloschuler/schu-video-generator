import { CATALOG } from './yard-catalog.mjs';

export const G = 9.80665;

/**
 * Fictional Searl-inspired rollers draw ambient heat first, then external supplies.
 * intakeKW is the sum of the healthy collectors' sea-level ratings.
 * Lift opposes local gravity across the whole vehicle, independent of attitude.
 */
export function contraPerformance({
  intakeKW = CATALOG.contra.intakeKW, temperatureK = 0, densityKgM3 = 0,
  externalKW = 0, reserveKW = 0, reserveRatingKW = reserveKW,
  field = 1, massKg = 0, gravity = G, surfaceGravity = G, climbMS = 0, centripetalMS2 = 0,
} = {}) {
  const flux = Math.min(1.4, Math.max(0,densityKgM3) / 1.225 * (Math.max(0,temperatureK) / 288.15) ** 2);
  const ambientKW = intakeKW * flux;
  // Hot, dense air can exceed nominal rating. External heat only fills spare capacity.
  const supply = kw => ambientKW + Math.min(Math.max(0,intakeKW - ambientKW),Math.max(0,externalKW + kw));
  const availableKW = supply(reserveKW);
  const weightN = massKg * gravity;
  // Each world's surface has the rated lift. The field weakens as local gravity falls.
  const liftPerKW = surfaceGravity > 0 ? 245 * Math.min(1,Math.max(0,gravity/surfaceGravity)) : 0;
  // Hover damps vertical drift, subject to the very same intake limit.
  const request = field === 'hover'
    ? (availableKW && liftPerKW ? massKg * (gravity - centripetalMS2 - .8 * climbMS) / (availableKW * liftPerKW) : 0)
    : field;
  const level = Math.min(1,Math.max(0,request));
  // Keep the target steady as the reserve empties so a partial setting
  // cannot cycle between charging and discharging.
  const targetKW = field==='hover' ? availableKW : supply(reserveRatingKW);
  const heatDrawKW = Math.min(availableKW,targetKW * level);
  const liftN = heatDrawKW * liftPerKW;
  return {
    intakeKW, temperatureK, densityKgM3, ambientKW, availableKW, level, heatDrawKW,
    externalDrawKW: Math.max(0,heatDrawKW - ambientKW),
    outputKW: heatDrawKW * .4, wasteKW: heatDrawKW * .04,
    liftN, relief: weightN > 0 ? liftN / weightN : 0,
  };
}
