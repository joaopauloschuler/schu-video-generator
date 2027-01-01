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

// Dihedral, leading and trailing edges along the half-span.
export const swanSections = [[.07,-.96,.96],[.13,-.79,1.08],[.18,-.59,1.21],[.22,-.32,1.38],
  [.27,.02,1.58],[.33,.48,1.88],[.44,1.04,2.23]];
export const swanWings = ['swanRoot','swanInner','swanMid','swanOuter','swanSweep','swanWrist'];

export const sailplanePlans = {
  longRoot: [[-1,.07,-.68,.76],[1,.12,-.63,.69]],
  longPanel: [[-1,.12,-.63,.69],[1,.18,-.52,.56]],
  longOuter: [[-1,.18,-.52,.56],[.53,.23,-.40,.47,'ink',.22],
    [.59,.232,-.395,.465,'vermilion',.22],[.77,.238,-.38,.45,'pearl',.22],[1,.25,-.35,.45]],
  longTip: [[-1,.25,-.35,.45],[-.14,.30,-.24,.415,'vermilion',.23],
    [.04,.32,-.205,.41,'pearl',.23],[.17,.34,-.18,.405,'vermilion',.23],
    [.65,.41,-.055,.41,'vermilion'],[.85,.49,.04,.42,'ink'],[.95,.66,.14,.43,'vermilion'],[1,.97,.34,.46]],
  swiftRoot: [[-1,.07,-.68,.76,'teal'],[1,.10,-.73,.87,'teal']],
  swiftPanel: [[-1,.10,-.73,.87,'teal'],[-.48,.11,-.61,.85,'ink',.51],
    [-.20,.12,-.53,.84,'pearl',.51],[1,.16,-.20,.85]],
  swiftTip: [[-1,.16,-.20,.85],[-.56,.18,-.04,.87,'teal',.40],
    [-.41,.19,.02,.88,'pearl',.40],[-.28,.20,.07,.89,'ink',.40],
    [.66,.26,.5,.96,'teal'],[.9,.29,.69,.96,'teal'],[1,.3,.87,.94]],
  gullRoot: [[-1,.07,-.96,.96,'blue'],[.7,.59,-.92,.91,'blue'],[1,.63,-.91,.89]],
  gullPanel: [[-1,.63,-.91,.89,'blue'],[-.70,.63,-.89,.86,'gold',.38],
    [-.47,.61,-.87,.84,'pearl',.38],[-.34,.59,-.85,.83,'blue',.38],[1,.39,-.74,.79]],
  gullOuter: [[-1,.39,-.74,.79,'blue'],[-.82,.37,-.70,.78,'pearl',.49],
    [.34,.24,-.47,.78,'gold',.42],[.46,.23,-.45,.78,'pearl',.42],[1,.18,-.32,.78]],
  gullTip: [[-1,.18,-.32,.78],[-.87,.17,-.29,.78,'blue',.45],
    [.39,.15,.02,.81,'gold',.31],[.75,.17,.2,.81,'gold'],[.94,.19,.4,.76,'gold'],[1,.22,.63,.69]],
  swanTip:[[-1,...swanSections.at(-1),'graphite'],[-.56,.48,1.2,2.31,'copper',.34],
      [-.41,.505,1.26,2.34,'champagne',.34],[-.35,.52,1.28,2.35,'carbon',.34],
      [.38,.72,1.72,2.52,'graphite'],[.68,.92,2,2.63,'copper'],[.88,1.23,2.29,2.74,'carbon'],
      [.97,1.56,2.58,2.83,'champagne'],[1,1.8,2.86,2.91]],
};

swanWings.forEach((name,i) => {
  sailplanePlans[name] = [[-1,...swanSections[i]],[1,...swanSections[i+1]]];
});

/** Point on either skin at a fraction of the chord, in starboard panel metres. */
export function foilPoint([x,y,front,back,,skew=0],u,upper,camber=true) {
  const chord = back-front, thickness = .16*Math.sqrt(u)*(1-u);
  const height = ((camber ? .065 : 0)*u*(1-u)+(upper ? thickness : -thickness))*chord;
  return [x+skew*u,y+height,front+chord*u];
}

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
