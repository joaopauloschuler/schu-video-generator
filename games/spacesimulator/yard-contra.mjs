import { CATALOG } from './yard-catalog.mjs';

export const G = 9.80665;
const EARTH_LIFT_N_PER_KW = 1000; // 1 N per watt of absorbed heat at standard gravity.

/** Reevaluate a measured heat flow under a different local gravity. */
export function fieldLift(heatDrawKW,massKg,gravity) {
  const earthLiftN = heatDrawKW * EARTH_LIFT_N_PER_KW;
  return {
    liftN: earthLiftN * (Math.max(0,gravity) / G),
    relief: massKg > 0 && gravity > 0 ? earthLiftN / (massKg * G) : 0,
  };
}

/**
 * Fictional Searl-inspired rollers use recovered and hull heat before air.
 * intakeKW is the sum of the healthy collectors' sea-level ratings.
 * Lift opposes local gravity across the whole vehicle, independent of attitude.
 */
export function contraPerformance({
  intakeKW = CATALOG.contra.intakeKW, temperatureK = 0, densityKgM3 = 0,
  externalKW = 0, recoveredKW = 0, reserveKW = 0, reserveRatingKW = reserveKW,
  field = 1, massKg = 0, gravity = G, climbMS = 0, centripetalMS2 = 0,
} = {}) {
  const flux = Math.min(1.4, Math.max(0,densityKgM3) / 1.225 * (Math.max(0,temperatureK) / 288.15) ** 2);
  const ambientKW = intakeKW * flux;
  // Only hot, dense air can exceed nominal rating.
  const supply = kw => ambientKW + Math.min(Math.max(0,intakeKW - ambientKW),Math.max(0,recoveredKW + externalKW + kw));
  const availableKW = supply(reserveKW);
  // Keep the target steady as the reserve empties so a partial setting
  // cannot cycle between charging and discharging.
  const targetKW = supply(reserveRatingKW);
  let level, requestedKW;
  if (field === 'hover') {
    // Work in standard Earth weight so hover stays precise even in very weak fields.
    const fraction = gravity > 0 ? (gravity - centripetalMS2 - .8 * climbMS) / gravity : 0;
    requestedKW = Math.max(0,massKg * G * fraction / EARTH_LIFT_N_PER_KW);
    level = availableKW ? Math.min(1,requestedKW / availableKW) : 0;
  } else {
    level = Math.min(1,Math.max(0,field));
    requestedKW = targetKW * level;
  }
  const directKW = supply(0);
  const shortfallKW = Math.min(targetKW,requestedKW) - directKW;
  // Ignore rounding when engine and hull heat fill the intake. Even a
  // tiny apparent shortfall would put a charging bank in discharge mode.
  const reserveDemandKW = shortfallKW > Number.EPSILON * directKW ? shortfallKW : 0;
  const heatDrawKW = Math.min(reserveDemandKW ? availableKW : directKW,requestedKW);
  return {
    intakeKW, temperatureK, densityKgM3, ambientKW, availableKW, targetKW, level, heatDrawKW, reserveDemandKW,
    externalDrawKW: Math.max(Math.min(heatDrawKW,recoveredKW),heatDrawKW - ambientKW),
    outputKW: heatDrawKW * .4, wasteKW: 0,
    ...fieldLift(heatDrawKW,massKg,gravity),
  };
}
