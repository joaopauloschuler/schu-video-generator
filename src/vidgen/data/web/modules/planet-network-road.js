// Build the detailed survey only for links in the driving or camera window.
import {ramp,mix} from "./planet-noise.js";
import {routeStops,surveyedMotorway} from "./planet-motorway.js";
import {smooth,gradeEnvelope,deckElevation} from "./planet-motorway-path.js";

const {abs,min,max,round,ceil} = Math;

function services(world,path,step,ground,wet,number) {
  const {length} = path.edge, count = max(1,round(length/108000)), spacing = length/count;
  const stops = [[0,path.a.name,"terminal"]];
  const search = min(12000,spacing/2-3000,max(3000,(148000-spacing)/2));
  // Prefer broad, level dry sites, within a short detour along the survey.
  // At sea the junction foundations form a pair of artificial islands.
  const flank = ceil(900/step);
  for (let j = 0; j < count; j++) {
    const target = spacing*(j+.5);
    let best = Infinity, s;
    for (let i = ceil((target-search)/step); i*step <= target+search; i++) {
      let low = Infinity, high = -Infinity, water = false;
      for (let k = i-flank; k <= i+flank; k++) {
        low = min(low,ground[k]);
        high = max(high,ground[k]);
        if (wet[k]) water = true;
      }
      const score = (water ? 5000 : 0)+high-low+abs(i*step-target)/500;
      if (score < best) {
        best = score;
        s = i*step;
      }
    }
    stops.push([s,number+" · "+round(s/1000),"service"]);
  }
  stops.push([length,path.b.name,"terminal"]);
  const result = routeStops(stops);
  for (const stop of result) {
    if (stop.kind !== "service") continue;
    stop.dry = true;
    for (let d = -1000; d <= 1000 && stop.dry; d += 250) {
      for (const offset of [-220,0,220]) {
        const p = path.frame({s:stop.s+d,height:0},offset);
        if (world.isLiquid(p.up)) stop.dry = false;
      }
    }
  }
  return result;
}

// Dry basins can lie kilometres below the reference sphere.
export const deckFloor = world => world.liquid ? 30 : -Infinity;

function levels(ground,wet,step,stops,start,end,floor) {
  const n = ground.length-1;
  const rise = new Float64Array(n+1).fill(.033*step);
  const reserved = new Uint8Array(n+1);
  for (const {s} of stops) {
    const center = round(s/step), margin = ceil(1200/step);
    for (let i = max(0,center-margin); i <= min(n,center+margin); i++) {
      reserved[i] = 1;
      rise[i] *= mix(.12,1,ramp(300,1200,abs(i-center)*step));
    }
  }
  const target = ground.map(h => max(floor,h+.4));
  const profile = gradeEnvelope(smooth(target,1),rise,.22);
  // Carry the sea crossing's clearance through the coastal approaches,
  // then pin each end with a slope-limited envelope from its shared hub.
  for (let i = 0; i <= n; i++) if (wet[i]) profile[i] = floor;
  const h = gradeEnvelope(profile,rise,0), flat = ceil(1000/step)+6;
  for (let d = 0, from = 0, to = 0; d <= n; d++) {
    const j = n-d;
    if (d > flat) {
      from += rise[d];
      to += rise[j+1];
    }
    h[d] = max(start-from,min(start+from,h[d]));
    h[j] = max(end-to,min(end+to,h[j]));
  }
  const deck = smooth(smooth(h,2),2);
  // Avoid cumulative roundoff from the running sums at the far hub.
  for (let i = 0; i <= flat-4; i++) {
    deck[i] = start;
    deck[n-i] = end;
  }
  // Limit the tangent on approach to a level span. An unconstrained cubic
  // would dip just below the minimum clearance where a hill meets a bridge.
  for (let i = 0; i <= n; i++) deck[i] = max(floor,deck[i]);
  const grade = deck.map((h,i) => {
    if (!i || i === n) return 0;
    const a = h-deck[i-1], b = deck[i+1]-h;
    if (a*b <= 0) return 0;
    return Math.sign(a)*min(abs(a+b)/2,2*abs(a),2*abs(b))/step;
  });
  return {deck,reserved,elevation:deckElevation(deck,grade,step)};
}

function structures(length,step,ground,wet,deck,reserved) {
  const result = [], relief = smooth(ground,1);
  for (let i = 0; i < ground.length; i++) {
    const delta = relief[i]-deck[i];
    let kind = "pass";
    if (!reserved[i]) {
      if (wet[i] || wet[i-1] || wet[i+1] || delta < -36) kind = "viaduct";
      else if (delta > 65) kind = "tunnel";
      else if (delta > 28) kind = "cut";
      else if (delta < -17) kind = "embankment";
    }
    const prev = result.at(-1), end = min(length,(i+.5)*step);
    if (prev?.kind === kind) prev.end = end;
    else {
      const start = prev?.end ?? 0;
      const title = kind === "tunnel" ? "Tunnel" : kind === "viaduct" ? "Viaduct" : "";
      result.push({start,end,kind,name:title ? title+" "+round(start/1000) : ""});
    }
  }
  return result;
}

function earthworks(kind,inside,height,raw,distance) {
  const bed = height-.4;
  let ground = bed;
  if (kind === "tunnel") {
    const cover = 15*ramp(0,20,inside)+max(0,raw-height-15)*ramp(20,320,inside);
    ground += cover;
  } else if (kind === "viaduct") {
    ground = mix(bed,min(height-12,raw),ramp(0,40,inside));
  }
  const width = min(1750,200+2*abs(raw-ground));
  return mix(ground,raw,ramp(48,width,distance));
}

export const projectionReach = 1800;

// Below datum the same deck distance subtends a wider angle.
export const surveyReach = world => world.liquid ? projectionReach :
  projectionReach*world.radius/(world.radius-world.relief);

// Convert sea-level arc distances to the deck datum before applying the cutoff.
export function deckProjection(out,height,radius) {
  const scale = 1+height/radius;
  out.height = height;
  out.distance *= scale;
  out.offset *= scale;
  return out.distance <= projectionReach+1e-7 ? out : null;
}

/** Fit one graph link to actual land and water samples. End elevations are fixed. */
export function surveyHighway(world,path,start,end) {
  const {edge,seed,number} = path, {id,length,corridor} = edge;
  const n = ceil(length/250), step = length/n, reach = surveyReach(world);
  const ground = new Float64Array(n+1), wet = new Uint8Array(n+1), sample = {};
  for (let i = 0; i <= n; i++) {
    const up = path.up(i*step);
    if (world.liquid) {
      world.surface(up,sample);
      ground[i] = sample.height;
      wet[i] = Number(sample.depth > 0);
    } else ground[i] = world.height(up);
  }
  const stops = services(world,path,step,ground,wet,number);
  const {deck,reserved,elevation} = levels(ground,wet,step,stops,start,end,deckFloor(world));
  const spans = structures(length,step,ground,wet,deck,reserved);
  const spec = {id,edge,number,name:corridor,length,seed,stops,enclosedCafe:true};
  function project(up,hintS,out = {}) {
    if (!path.locate(up,out,reach)) return null;
    return deckProjection(out,elevation(out.s,sample).height,world.radius);
  }
  return surveyedMotorway(world,spec,{frame:path.frame,project,elevation,earthworks},spans);
}
