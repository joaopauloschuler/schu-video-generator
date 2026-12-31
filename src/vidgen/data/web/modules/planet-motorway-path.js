// A centreline on a sphere. Stations s measure distance along the deck, including its grade.
import {advance, headingVector, onGlobe} from "./planet-surface.js";
import {hash, mix, ramp, seedKey} from "./planet-noise.js";

const {abs,cos,sin,sqrt,min,max,floor} = Math;
const dot = (a,b) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const cross = (a,b) => [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const turn = (f,up,a) => {
  const right = cross(f,up), c = cos(a), s = sin(a);
  return f.map((v,i) => v*c+right[i]*s);
};

function alignment(phase,s) {
  const bends = .55+.18*sin(s/6300+phase[0]);
  return .21*sin(s/16200+phase[1])+.19*sin(s/2770+phase[2])
    + bends*(.204*sin(s/1170+phase[3])+.139*sin(s/523+phase[4])+.033*sin(s/255+phase[5]));
}

// Integrate from the surveyed midpoint in both directions. Parallel transport preserves
// the bend angles across meridians. Shorten each step for curvature, altitude and rise.
function trace(origin,angles,h,step,radius) {
  const n = h.length-1, points = new Array(n+1);
  points[n/2] = origin;
  for (const sign of [-1,1]) {
    for (let i = n/2; i > 0 && i < n; i += sign) {
      const j = i+sign, {up,forward} = points[i];
      const a = angles[2*i], b = angles[2*j], mid = (a+4*angles[i+j]+b)/6;
      const arc = sqrt(step**2-(h[j]-h[i])**2)*(1-(b-a)**2/24);
      const p = advance(up,turn(forward,up,mid-a),sign*arc,radius+(h[i]+h[j])/2);
      points[j] = {up:p.up,forward:turn(p.forward,p.up,b-mid)};
    }
  }
  return points;
}

export function smooth(values,span) {
  const n = values.length, out = new Float64Array(n);
  let sum = span*values[0];
  for (let i = -span; i < n; i++) {
    sum += values[min(n-1,i+span)];
    if (i > 0) sum -= values[max(0,i-span-1)];
    if (i >= 0) out[i] = sum/(1+2*span);
  }
  return out;
}

// Two slope-limited envelopes bracket the high ridges and valley bottoms. Favour the
// lower envelope so the surrounding terrain still rises above the road.
function verticalProfile(ground,step,stops) {
  const rolling = smooth(ground,6);
  const rise = rolling.map((h,i) => step*(.027+.011*Math.tanh((h-rolling[max(0,i-6)])/50)));
  for (const {s} of stops) {
    for (let i = max(0,floor((s-1200)/step)); i < rise.length && i*step <= s+1200; i++) {
      rise[i] *= mix(.24,1,ramp(200,1200,abs(i*step-s)));
    }
  }
  return smooth(smooth(gradeEnvelope(rolling,rise,.16),11),11);
}

// rise[i] bounds the height change from sample i−1 to i in both directions.
export function gradeEnvelope(rolling,rise,weight) {
  const low = rolling.slice(), high = low.slice();
  for (const d of [1,-1]) {
    for (let i = d > 0 ? 1 : low.length-2; i >= 0 && i < low.length; i += d) {
      low[i] = min(low[i],low[i-d]+rise[max(i,i-d)]);
      high[i] = max(high[i],high[i-d]-rise[max(i,i-d)]);
    }
  }
  return low.map((h,i) => mix(h,high[i],weight));
}

// Cubic Hermite interpolation with a continuous grade at every survey station.
export function deckElevation(h,grade,step) {
  const n = h.length-1;
  return function elevation(s,out) {
    const i = min(n-1,floor(s/step)), t = s/step-i;
    const d = (h[i+1]-h[i])/step, c = 3*d-2*grade[i]-grade[i+1], b = grade[i]+grade[i+1]-2*d;
    out.height = h[i]+step*t*(grade[i]+t*(c+t*b));
    out.grade = grade[i]+t*(2*c+t*3*b);
    return out;
  };
}

const stride = 12;
function coefficients(points,h,grade,radius,step) {
  const path = new Float64Array((h.length-1)*stride);
  const rate = i => step*sqrt(1-grade[i]**2)*radius/(radius+h[i]);
  for (let i = 0; i+1 < points.length; i++) {
    const a = points[i], b = points[i+1];
    for (let k = 0; k < 3; k++) {
      const j = i*stride+4*k, delta = radius*(b.up[k]-a.up[k]);
      const u = rate(i)*a.forward[k], v = rate(i+1)*b.forward[k];
      path[j] = a.up[k]*radius;
      path[j+1] = u;
      path[j+2] = 3*delta-2*u-v;
      path[j+3] = u+v-2*delta;
    }
  }
  return path;
}

/** Fit a graded path to world.height(). Projection is local to the road corridor. */
export function motorwayPath(world,{center,heading,length,seed,stops = []}) {
  const {radius} = world, n = 2*Math.ceil(length/100), step = length/n;
  const up = onGlobe(center.lat,center.lon), axis = headingVector(up,heading);
  const phase = Array.from({length:6},(_,i) => hash(seedKey(seed)+i)*Math.PI/2147483648);
  const angles = Float64Array.from({length:2*n+1},(_,i) => alignment(phase,(i-n)*step/2));
  const origin = {up,forward:turn(axis,up,angles[n])};
  const survey = trace(origin,angles,new Float64Array(n+1),step,radius);
  const ground = Float64Array.from(survey,p => world.height(p.up));
  const h = verticalProfile(ground,step,stops);
  const grade = h.map((_,i) => (h[min(n,i+1)]-h[max(0,i-1)])/(step*(i && i < n ? 2 : 1)));
  const points = trace(origin,angles,h,step,radius);
  const path = coefficients(points,h,grade,radius,step);

  const elevation = deckElevation(h,grade,step);

  function frame(out,offset) {
    const u = out.s/step, i = min(n-1,floor(u)), t = u-i;
    const p = [], f = [], accel = [];
    for (let k = 0; k < 3; k++) {
      const j = stride*i+4*k, a = path[j+1], b = path[j+2], c = path[j+3];
      p[k] = (path[j]+t*(a+t*(b+t*c)))/radius;
      f[k] = a+t*(2*b+t*3*c);
      accel[k] = 2*b+t*6*c;
    }
    const speed = sqrt(dot(f,f)), radial = dot(p,f), r = radius+out.height;
    for (let k = 0; k < 3; k++) f[k] = (f[k]-p[k]*radial)/speed;
    const right = cross(f,p);
    out.curve = dot(accel,right)*radius/(r*speed**2);
    out.up = offset ? advance(p,right,offset,r).up : p;
    out.forward = f;
    out.right = offset ? cross(f,out.up) : right;
    out.offset = offset;
    return out;
  }

  // The same deck distance spans a larger angle below datum. Allow a step of
  // interpolation margin in the coarse bounds, then test the arc at the actual height.
  const reach = 1800, minRadius = radius+h.reduce((a,b) => min(a,b))-step;
  const horizon = cos((length*.51+reach)/minRadius), bound = reach*radius/minRadius;

  // Bounded yaw makes the chord coordinate strictly increasing along the entire route.
  // One bin lookup seeds Newton's nearest-point iteration, including across tile boundaries.
  const x = Float64Array.from(points,p => dot(axis,p.up)*radius);
  const bins = new Uint32Array(1+Math.ceil((x[n]-x[0])/step));
  for (let j = 0, i = 0; j < bins.length; j++) {
    while (i+1 < n && x[i+1] <= x[0]+j*step) i++;
    bins[j] = i;
  }
  const level = {}, delta = [0,0,0], tangent = [0,0,0];
  /** Find station and signed offset within 1.8 km, otherwise null. Distance includes
   * travel beyond an endpoint. Supply an output object to reuse it for terrain vertices. */
  function project(q,hintS,out = {}) {
    if (dot(q,up) < horizon) return null;
    const along = dot(axis,q)*radius;
    if (along < x[0]-bound || along > x[n]+bound) return null;
    const index = bins[max(0,floor((min(along,x[n])-x[0])/step))];
    let u = Number.isFinite(hintS) && abs(hintS/step-index) < 3 ? hintS/step
      : index+(along-x[index])/(x[index+1]-x[index]);
    u = min(n,max(0,u));
    let left = 0, right = n;
    for (let pass = 0; pass < 16; pass++) {
      const i = min(n-1,floor(u)), t = u-i;
      let jacobian = 0, slope = 0, dist2 = 0, speed2 = 0;
      for (let k = 0; k < 3; k++) {
        const j = stride*i+4*k, a = path[j+1], b = path[j+2], c = path[j+3];
        const v = tangent[k] = a+t*(2*b+t*3*c);
        const d = delta[k] = path[j]+t*(a+t*(b+t*c))-q[k]*radius;
        slope += d*v;
        jacobian += v*v+d*(2*b+6*c*t);
        dist2 += d*d;
        speed2 += v*v;
      }
      if (pass === 0 && dist2 > (3*bound)**2) return null;
      if (slope > 0) right = u;
      else left = u;
      let next = min(n,max(0,u-slope/max(jacobian,.05*speed2)));
      if (next < left || next > right) next = (left+right)/2;
      if (abs(next-u) < 1e-9) {
        if (dist2 > bound**2) return null;
        const s = u*step, r = radius+elevation(s,level).height;
        const distance = 2*r*Math.asin(sqrt(dist2)/(2*radius));
        if (distance > reach+1e-7) return null;
        out.s = s;
        out.height = level.height;
        out.distance = distance;
        // Use the small differences in the scalar triple product to retain lane precision.
        let side = 0;
        for (let k = 0; k < 3; k++) {
          const a = (k+1)%3, b = (k+2)%3;
          side += tangent[k]*(delta[a]*q[b]-delta[b]*q[a]);
        }
        out.offset = Math.asin(side/(radius*sqrt(speed2)))*r;
        return out;
      }
      u = next;
    }
    return null;
  }
  return {step,ground,h,elevation,frame,project};
}
