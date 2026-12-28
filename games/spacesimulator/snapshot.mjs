/** Compare immutable handoff fields without importing the flight loop. */
export const matches = (flight, fields) => Object.entries(fields).every(([key, value]) => flight[key] === value);

/** Require exactly the expected flat fields with finite numbers in range. */
export function matchesShape(flight, shape) {
  return Object.keys(flight).length === Object.keys(shape).length &&
    Object.entries(shape).every(([key, sample]) => typeof sample === 'number'
      ? Number.isFinite(flight[key]) && Math.abs(flight[key]) < 1e12
      : typeof flight[key] === typeof sample);
}
