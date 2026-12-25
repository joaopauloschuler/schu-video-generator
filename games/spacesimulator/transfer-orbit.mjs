export function polar(radius, angle) {
  return { x: radius * Math.cos(angle), y: radius * Math.sin(angle) };
}

/** Position at seconds from the starting apsis, in the same units as a and b. */
export function ellipsePosition({ a, b, e, n }, time, angle, reflect) {
  const mean = n * time;
  // At e near one, starting Newton's method at the mean can diverge.
  let u = e > 0.8 && mean ? Math.PI : mean;
  for (let i = 0; i < 12; i++) {
    const delta = (u - e * Math.sin(u) - mean) / (1 - e * Math.cos(u));
    u -= delta;
    if (Math.abs(delta) < 1e-12) break;
  }
  const x = a * (Math.cos(u) - e);
  const y = b * Math.sin(u) * (reflect ? -1 : 1);
  const c = Math.cos(angle), s = Math.sin(angle);
  return { x: c * x - s * y, y: s * x + c * y };
}
