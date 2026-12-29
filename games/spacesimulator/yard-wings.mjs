// One panel per hardpoint. Stations run outboard in local metres
// [span, rise, leading Z, trailing Z, livery]. Forward is −Z.
export const plans = {
  gliderWing:[
    [-.68,0,-1.4,1.46,'navy'], [.35,.04,-1.42,1.48,'mint'],
    [.66,.06,-1.4,1.48], [6,.31,-1.03,1.48], [10,.56,-.48,1.46,'navy'],
    [10.28,.58,-.41,1.46,'mint'], [11,.63,-.24,1.46],
    [13.65,.89,.42,1.45,'mint'], [14,.99,.52,1.44,'navy'],
    [14.4,1.32,.71,1.43,'mint'], [14.55,2.03,1.17,1.52],
  ],
  deltaWing:[
    [-.66,0,-3.9,4.93,'carbon'], [.05,0,-3.63,4.93,'copper'],
    [.27,0,-3.44,4.93,'graphite'], [2.4,.08,-1.64,4.92,'silver'],
    [2.54,.085,-1.51,4.92,'graphite'], [5.8,.18,1.32,4.9,'carbon'],
    [6.1,.19,1.58,4.9,'copper'], [6.67,.21,2.06,4.89,'graphite'],
    [7.7,.25,2.98,4.88,'carbon'], [8.35,.29,3.8,4.75,'copper'],
    [8.43,.31,4.12,4.68],
  ],
  swingWing:[
    [0,0,-.83,.74,'navy'], [.94,0,-1.98,1.42,'silver'],
    [1.2,0,-1.95,1.58], [4.2,.07,-1.29,2],
    [6.93,.13,-.6,2.13,'navy'], [7.24,.14,-.51,2.14,'orange'],
    [7.96,.16,-.29,2.17], [8.26,.17,-.2,2.18,'navy'],
    [9.76,.24,.43,2.15,'orange'], [10.12,.28,.86,2.08],
  ],
};
export const sweepAngle = fraction => fraction * Math.PI/3;

// Interpolate at the actual hinge angle, including during a reversal.
// The mass centre lies inboard of the pressure centre due to the root spar.
export function wingProfile(block, sweep = 0) {
  const { part } = block;
  const s = part.type==='swingWing' ? sweep : 0;
  const angle = sweepAngle(s), c = Math.cos(angle), d = Math.sin(angle);
  const [span,z] = block.pressure;
  const offset = block.forward.clone().cross(block.up).multiplyScalar((span*c-z*d)*part.side)
    .addScaledVector(block.forward,-(span*d+z*c)).multiplyScalar(part.scale);
  return {
    offset, liftM2:block.liftM2*(1-.27*s), dragM2:block.dragM2*(1-.65*s),
    maxCL:block.maxCL*(1-.32*s), bias:block.bias*(1-.49*s),
    slope:block.slope*(1-.38*s), induced:block.induced*(1+.65*s),
    heating:block.heating*(1-.42*s),
  };
}

// The same planform supplies ground contact, framing, clearance and docking.
// A positive sweep rotates the right tip aft. Mirror after rotating.
export function wingPoints(part, sweep = 0, spacing = Infinity) {
  const stations = plans[part.type], scale = part.scale;
  const angle = part.type==='swingWing' ? sweepAngle(sweep) : 0, c = Math.cos(angle), d = Math.sin(angle);
  const points = [];
  for (let i=0;i<stations.length;i++) {
    const a = stations[i], b = stations[i+1] ?? a;
    const strips = Math.max(1,Math.ceil((b[0]-a[0])*scale/spacing));
    for (let j=0;j<strips;j++) {
      const [x,y,front,aft] = a.slice(0,4).map((v,k) => v+(b[k]-v)*j/strips);
      const count = Math.max(1,Math.ceil((aft-front)*scale/spacing));
      for (let k=0;k<=count;k++) {
        const z = front+(aft-front)*k/count;
        points.push([(x*c-z*d)*part.side*scale,y*scale,(x*d+z*c)*scale]);
      }
    }
  }
  return points;
}
