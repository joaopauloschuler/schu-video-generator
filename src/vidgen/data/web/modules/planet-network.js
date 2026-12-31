// World graph links use great-circle metres as stations, from edge.a towards edge.b.
import {cross,dot,unit} from "vidgen/space-camera";
import {advance,distance} from "./planet-surface.js";
import {highwayHub,trim} from "./planet-network-hub.js";
import {hash} from "./planet-noise.js";
import {deckProjection,projectionReach,surveyHighway} from "./planet-network-road.js";

const {sin,cos,asin,sqrt,abs,atan2,floor,min,max} = Math;
const gridReach = 16000, sway = 50;

function alignment(edge,a,b,radius,seed) {
  const {length,normal} = edge, axis = cross(normal,a.up);
  const phase = hash(seed)*Math.PI/2147483648, second = hash(seed+1)*Math.PI/2147483648;
  const bend = {};

  // Lateral displacement and its first two derivatives. Ease out the bends
  // towards either junction so a circular hub can trim either end identically.
  function turn(s) {
    const d = min(s,length-s);
    if (d <= 1000) {
      bend.y = bend.slope = bend.accel = 0;
      return;
    }
    const u = s/1030+phase, v = s/372+second;
    const slow = 37*sin(u), fast = 12*sin(v);
    const y = slow+fast, m = 37/1030*cos(u)+12/372*cos(v);
    const k = -slow/1030**2-fast/372**2;
    const t = min(1,(d-1000)/4000), rate = (s < length/2 ? 1 : -1)/4000;
    const f = t**3*(10+t*(6*t-15)), df = 30*t*t*(1-t)**2*rate;
    const ddf = 60*t*(1-t)*(1-2*t)*rate**2;
    bend.y = y*f;
    bend.slope = m*f+y*df;
    bend.accel = k*f+2*m*df+y*ddf;
  }

  function up(s) {
    turn(s);
    if (s === 0 || s === length) return (s ? b : a).up.slice();
    const x = s/radius, y = bend.y/radius;
    const u = cos(x)*cos(y), v = sin(x)*cos(y), w = -sin(y);
    return a.up.map((c,i) => c*u+axis[i]*v+normal[i]*w);
  }

  function frame(out,offset) {
    const p = up(out.s), {y,slope,accel} = bend;
    const c = cos(y/radius), f = cross(normal,p), g = cross(f,p);
    const forward = unit(f.map((x,i) => x+g[i]*slope/c)), right = cross(forward,p);
    const r = radius+out.height;
    out.up = offset ? advance(p,right,offset,r).up : p;
    out.forward = forward;
    out.right = offset ? cross(forward,out.up) : right;
    out.offset = offset;
    out.curve = (c*accel*radius+sin(y/radius)*(c*c+2*slope*slope))/(r*(c*c+slope*slope)**1.5);
    return out;
  }

  const station = q => radius*atan2(dot(q,axis),dot(q,a.up));
  function near(q,metres) {
    if (abs(dot(q,normal))*radius > metres+sway) return false;
    const x = station(q);
    if (x < 0 || x > length) return distance(q,x < 0 ? a.up : b.up,radius) <= metres+sway;
    return true;
  }

  // In the edge's rotating frame, solve q · tangent(s) = 0. This avoids
  // subtracting nearly equal planet-sized coordinates for lane-scale offsets.
  function locate(q,out,limit) {
    const side = -dot(q,normal);
    if (abs(side)*radius > limit+sway) return null;
    const x = station(q);
    if (x < -limit-sway || x > length+limit+sway) return null;
    const h = sqrt(1-side*side);
    let s = min(length,max(0,x));
    for (let i = 0; i < 6; i++) {
      turn(s);
      const y = bend.y/radius, m = bend.slope, c = cos(y), delta = (x-s)/radius;
      const along = h*sin(delta), across = side*c-h*cos(delta)*sin(y);
      const shift = radius*(along*c+across*m)/(1+m*m-across*radius*bend.accel);
      const next = min(length,max(0,s+shift));
      if (abs(next-s) < 1e-7) {
        const d = radius*asin(sqrt(along*along+across*across));
        if (d > limit+1e-7) return null;
        out.s = s;
        out.offset = radius*asin((across*c-along*m)/sqrt(c*c+m*m));
        out.distance = d;
        out.edge = edge;
        return out;
      }
      s = next;
    }
    return null;
  }
  return {edge,a,b,seed,up,frame,near,station,locate};
}

// Sparse geocentric cells work unchanged across the date line and at the poles.
// Pad a chord's box for the arc sagitta, lateral bends and camera search radius.
function spatialIndex(paths,radius) {
  const cells = new Map(), scale = radius/48000, pad = (gridReach+sway+100)/48000;
  const key = (x,y,z) => (x*512+y)*512+z;
  for (const path of paths) {
    const {length,normal} = path.edge, start = path.a.up, axis = cross(normal,start);
    const n = Math.ceil(length/48000);
    let last = start;
    for (let i = 1; i <= n; i++) {
      const q = advance(start,axis,length*i/n,radius).up;
      const lo = q.map((v,j) => floor(min(last[j],v)*scale-pad));
      const hi = q.map((v,j) => floor(max(last[j],v)*scale+pad));
      for (let x = lo[0]; x <= hi[0]; x++) for (let y = lo[1]; y <= hi[1]; y++) {
        for (let z = lo[2]; z <= hi[2]; z++) {
          const id = key(x,y,z), list = cells.get(id);
          if (!list) cells.set(id,[path]);
          else if (list.at(-1) !== path) list.push(path);
        }
      }
      last = q;
    }
  }
  const empty = [];
  return q => cells.get(key(floor(q[0]*scale),floor(q[1]*scale),floor(q[2]*scale))) ?? empty;
}

/** Index a graph once. Only edgeRoad and project survey terrain. Keep eight
 * recent roads, so flying to another continent retires old elevation data. */
export function buildHighways(world,graph) {
  const {radius} = world, {edges,byId} = graph;
  const paths = edges.map((edge,index) => {
    let seed = world.seed;
    for (const c of edge.id) seed = hash(seed ^ c.charCodeAt(0));
    const path = alignment(edge,byId.get(edge.a),byId.get(edge.b),radius,seed);
    path.number = edge.corridor === "World Lap" ? "W1" : "H"+(index+1);
    return path;
  });
  const byEdge = new Map(paths.map(path => [path.edge,path]));
  const candidates = spatialIndex(paths,radius), cache = new Map(), levels = new Map();
  function hubHeight(node) {
    if (!levels.has(node)) levels.set(node,max(30,world.height(node.up)+.4));
    return levels.get(node);
  }
  const hubs = new Map();
  function hub(node) {
    if (!hubs.has(node)) {
      const links = graph.adjacency.get(node.id).map(link => ({...link,
        number:byEdge.get(link.edge).number,name:graph.byId.get(link.to).name}));
      hubs.set(node,highwayHub(world,node,hubHeight(node),links));
    }
    return hubs.get(node);
  }
  let last;
  function edgeRoad(edge) {
    if (last?.edge === edge) return last;
    let road = cache.get(edge);
    if (road) cache.delete(edge);
    else {
      const path = byEdge.get(edge);
      road = surveyHighway(world,path,hubHeight(path.a),hubHeight(path.b));
      if (cache.size >= 8) cache.delete(cache.keys().next().value);
    }
    last = road;
    cache.set(edge,road);
    return road;
  }

  /** Conservative list of edges near a unit direction. No elevations required. */
  function nearby(up,metres) {
    const list = metres <= gridReach ? candidates(up) : paths;
    return list.filter(path => path.near(up,metres)).map(path => path.edge);
  }

  /** Nearest road within 1800 m at sea level, without surveying any terrain. */
  function locate(up,out = {}) {
    let best = projectionReach, found = null;
    for (const path of candidates(up)) {
      if (path.locate(up,out,best)) {
        best = out.distance;
        found = out;
      }
    }
    return found;
  }

  const level = {};
  /** As locate, with the road, elevation and distances measured at deck height. */
  function project(up,out = {}) {
    if (!locate(up,out)) return null;
    const road = out.road = edgeRoad(out.edge);
    return deckProjection(out,road.profile(out.s,level).height,radius);
  }
  const station = (edge,up) => min(edge.length,max(0,byEdge.get(edge).station(up)));
  return {edgeRoad,hubHeight,hub,trim,nearby,station,locate,project};
}
