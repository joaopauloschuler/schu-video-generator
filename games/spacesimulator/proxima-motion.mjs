// Solar frame, with c = 1 light-year per Julian year. The sail and the
// speculative fusion brake each sustain constant proper acceleration.
export const YEAR = 31557600, PROXIMA_LY = 4.24, CRUISE_BETA = 0.8;
export const GAMMA = 1 / Math.sqrt(1 - CRUISE_BETA ** 2);
const PUSH_LY = 0.8;
const burnYears = distance => distance * GAMMA * CRUISE_BETA / (GAMMA - 1);
export const PUSH_YEARS = burnYears(PUSH_LY);
export const coastYears = ly => PUSH_YEARS + (ly - PUSH_LY) / CRUISE_BETA;
export const arrivalYears = brakeRange => coastYears(PROXIMA_LY - brakeRange) + burnYears(brakeRange);

function accelerate(years, distance) {
  const a = (GAMMA - 1) / distance, momentum = a * years;
  const gamma = Math.hypot(1, momentum);
  return { beta: momentum / gamma, lightYears: (gamma - 1) / a, shipYears: Math.asinh(momentum) / a };
}

/** Evaluate both clocks and position on one trajectory. The last burn mirrors a launch from rest. */
export function crossingMotion(earthYears, brakeRange = 0) {
  if (earthYears < PUSH_YEARS) return { earthYears, ...accelerate(earthYears, PUSH_LY) };
  const pushed = accelerate(PUSH_YEARS, PUSH_LY);
  const coast = earthYears - PUSH_YEARS;
  if (!brakeRange || earthYears < coastYears(PROXIMA_LY - brakeRange)) {
    return { earthYears, beta: CRUISE_BETA, lightYears: PUSH_LY + CRUISE_BETA * coast,
      shipYears: pushed.shipYears + coast / GAMMA };
  }
  const remaining = accelerate(arrivalYears(brakeRange) - earthYears, brakeRange);
  const stop = accelerate(burnYears(brakeRange), brakeRange);
  const drift = (PROXIMA_LY - PUSH_LY - brakeRange) / CRUISE_BETA;
  return { earthYears, beta: remaining.beta, lightYears: PROXIMA_LY - remaining.lightYears,
    shipYears: pushed.shipYears + drift / GAMMA + stop.shipYears - remaining.shipYears };
}

/** Direction cosine of a star toward the bow in the solar frame → apparent cosine and frequency ratio. */
export function starShift(beta, cosine) {
  const factor = 1 + beta * cosine;
  return { cosine: (cosine + beta) / factor, doppler: factor / Math.sqrt(1 - beta ** 2) };
}
