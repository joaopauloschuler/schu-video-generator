// Diamond interchanges and paired service areas. Ramps use motorway stations,
// the link runs across them, then the city's own survey defines every street.
import {Vector3} from "three";
import {latLon,tangentFrame} from "./planet-surface.js";
import {mix,ramp} from "./planet-noise.js";
import {settlementPlan} from "./planet-settlements.js";

const {abs,min,max,cos,sin,PI} = Math;
const directions = [-1,1], reach = 760, lane = 2.4, avenue = 640;
const vector = a => new Vector3(...a);

export {lane as streetLane};

export const townTargets = town => town.airport ? ["city","airport","spaceport"] : ["city","spaceport"];

/** Orient a level city and extend its streets to the feeder and terminal apron. */
export function motorwayTown(world,{id,name},up,axis,height,maxGrade = .04) {
  const [lat,lon] = latLon(up), {east,north} = tangentFrame(up);
  const heading = (Math.atan2(axis.dot(vector(east)),axis.dot(vector(north)))*180/PI+360)%360;
  const site = {id,name,level:3,icon:"city",lat,lon,heading};
  const town = settlementPlan(world,site,{height:height-.4,maxGrade,withAirport:!!world.climate?.pressureKPa});
  // Blend onto the town's tangent plane. On small moons the street can
  // already stand several centimetres above a constant-radius approach.
  const radius = town.origin.length();
  town.approachLift = z => world.id === "earth" ? 0 : ramp(-505,-185,z)*(z*z+100)/(2*radius);
  town.roads.push({points:[[-10,-180],[-10,0]],width:13});
  if (town.airport && !town.shipyard) town.roads.push({points:[[-10,485],[20,485]],width:14});
  return town;
}

function junction(world,road,stop) {
  const {s,side} = stop, exit = stop.kind === "exit";
  const height = road.profile(s).height+(exit ? 8.3 : 0);
  const center = exit && road.sample(s,side*avenue);
  const town = exit ? motorwayTown(world,{id:road.id+"-"+s,name:stop.name},center.up,
    vector(center.right).multiplyScalar(side),height) : null;
  const offset = r => road.lanes.centers.at(-1)+4.25*ramp(reach,640,r)+101*ramp(690,76,r);
  const deck = (r,h) => mix(h,height,ramp(426,112,r));

  // Keep the main line at grade under the cross road. The wings reach the
  // level of the slip roads before they begin to climb.
  function foundation(station,x,h,ground,out) {
    const r = abs(station-s), d = abs(x);
    if (r > 880 || d < 19 || d > 550) return ground;
    const link = exit && side*x > 0;
    if (out && (abs(d-offset(r)) < 13 || r < 54 && d < 166 ||
        link && r < 26 || !exit && r < 91 && d >= 82 && d <= 176)) {
      out.graded = true;
      out.grass = out.forest = 0;
    }
    const extent = link ? mix(182,494,ramp(158,40,r)) : 182;
    const blend = ramp(880,730,r)*ramp(extent+56,extent,d);
    const top = mix(h,deck(r,h),ramp(21,47,d));
    return mix(ground,top-.4,blend);
  }

  // leg −1 runs from the motorway, +1 back onto it. Both enter the
  // right-hand lane on their respective side of the two-way cross road.
  function slip(direction,leg) {
    const points = [];
    for (let r = reach; r >= 40; r -= 4) {
      const station = s+leg*direction*r, h = road.profile(station).height;
      const limit = r > 600 ? 130 : r > 440 ? 95 : r > 210 ? 75 : r > 88 ? 55 : exit ? 30 : 25;
      points.push({s:station,x:direction*offset(r),height:deck(r,h),limit});
    }
    if (!exit) return points;
    const radius = 40-side*direction*lane;
    for (let i = 1; i <= 28; i++) {
      const a = i*PI/56;
      points.push({s:s+leg*direction*(40-radius*sin(a)),
        x:direction*offset(0)+side*radius*(1-cos(a)),height,limit:30});
    }
    return points;
  }

  function link(z,leg = 0) {
    const center = 10*ramp(190,430,z)+leg*lane;
    const meeting = road.project(town.pose(-center,z-avenue).up,s);
    const f = ramp(170,400,z);
    return {s:mix(s+side*center,meeting.s,f),x:mix(side*z,meeting.offset,f),
      height:height-.35*ramp(180,456,z)+(road.tangentApproach ? town.approachLift(z-avenue) : 0),
      limit:z < 175 ? 35 : z < 370 ? 55 : 40};
  }

  // On the right of each service lane, measured forwards and outwards in metres.
  function parking(direction,along = 0,outward = 0) {
    const p = road.sample(s+direction*along,direction*(offset(0)+outward));
    return {...p,height,grade:0,curve:direction*p.curve,forward:p.forward.map(v => direction*v),right:p.right.map(v => direction*v)};
  }

  const chargers = stop.charge ? directions.map(k => ({along:4.85*k,outward:9.4})) : [];
  // Conservative distance to the paired forecourts in the road survey. Allow
  // for shorter arcs on the inside of a bend and a 3 m vehicle radius.
  function parkingClearance(station,offsetRight) {
    const z = station-s, x = abs(offsetRight)-offset(0);
    const gap = (dz,dx) => max(.8*dz,dx)-3;
    let clear = stop.cafe ? gap(abs(z)-11.5,abs(x-21)-8.5) : Infinity;
    for (const {along,outward} of chargers)
      clear = min(clear,gap(abs(z-along)-.84,abs(x-outward)-.58));
    return clear;
  }

  const paths = new Map();
  const targets = town ? townTargets(town) : ["service"];
  /** Distance loop in metres with an intermediate arrival. sample() includes
   * the speed limit in km/h and a braking envelope in m/s, excluding the stop. */
  function route(direction,target = targets[0],returnDirection = direction) {
    if (!targets.includes(target) || !directions.includes(direction) || !directions.includes(returnDirection)
        || !town && direction !== returnDirection) return;
    const key = target+direction+"/"+returnDirection;
    if (!paths.has(key)) {
      const from = slip(direction,-1), to = slip(returnDirection,1);
      const point = ({s,x,height,limit}) => ({...road.sample(s,x),height,limit});
      const middle = town ? streets(road,town,target) : layby(direction);
      if (town) for (const [leg,points] of [[-1,from],[1,to]]) {
        for (let z = side*points.at(-1).x+4; z < 475; z += 4) points.push(link(z,leg));
      }
      const points = [...from.map(point),...middle,...to.reverse().map(point)];
      const path = drivePath(road,points,direction,returnDirection);
      paths.set(key,{...path,exitS:from[0].s,joinS:to.at(-1).s,direction,returnDirection,target});
    }
    return paths.get(key);
  }

  function layby(direction) {
    const points = [];
    for (let d = -38; d <= 38; d += 2) {
      const pull = 5.5*ramp(40,7,abs(d));
      points.push({...parking(direction,d,pull),limit:15,arrival:d === 0});
    }
    return points;
  }

  const gaps = [];
  for (const side of directions) for (const delta of [-1,1]) {
    const center = s+delta*678;
    gaps.push({side,start:center-78,end:center+78,merge:true});
  }
  return {stop,height,town,targets,gaps,foundation,slip,link,parking,route,chargers,parkingClearance,
    exitS:direction => s-direction*reach};
}

// Round right-angle street corners inside their paved widths. The return through
// town uses the opposite lanes. The airport loop turns on the terminal apron.
export function streets(road,town,target,curbside = false) {
  const points = [];
  function add(x,z,limit = 35,arrival = false) {
    const {up} = town.pose(x,z);
    const height = (town.origin.length()+town.grade(z)+.036)/town.normal.dot(vector(up))-road.radius;
    points.push({up,height,limit,arrival});
  }
  function bend(x,z,dx,dz,tx,tz,r = 10) {
    for (let i = 0; i <= 12; i++) {
      const a = i*PI/24;
      add(x+r*(dx*(sin(a)-1)+tx*(1-cos(a))),z+r*(dz*(sin(a)-1)+tz*(1-cos(a))),16);
    }
  }
  const inward = -10+lane, back = -10-lane;
  add(inward,-160);
  if (target === "city" && curbside) {
    for (let z = -40; z <= 40; z += 4) add(inward+2.5*ramp(40,6,abs(z)),z,18,z === 0);
  } else add(inward,0,35,target === "city");
  if (target === "city") {
    bend(inward,218-lane,0,1,1,0);
    bend(110-lane,218-lane,1,0,0,-1);
    bend(110-lane,94+lane,0,-1,-1,0);
    bend(back,94+lane,-1,0,0,-1);
  } else if (target === "airport" && !town.shipyard) {
    for (let i = 0; i <= 24; i++) {
      const a = i*PI/24;
      add(inward+12*(1-cos(a)),475+12*sin(a),15,i === 16);
    }
    bend(inward+24,450+lane,0,-1,-1,0);
    bend(back,450+lane,-1,0,0,-1);
  } else {
    const yard = target !== "spaceport" && town.shipyard;
    const roadX = town.spaceport.x, {x,z} = yard ? yard.apron : town.spaceport;
    const end = yard ? yard.entry-20 : z-50;
    const radius = yard ? yard.apron.radius : lane+10;
    function approach(k) {
      for (let t = k > 0 ? 480 : end-5; t >= 480 && t < end; t += 5*k)
        add(roadX+k*lane,t,t < 585 || t > end-110 ? 40 : 78);
    }
    function apron(k) {
      for (let i = 0; i <= 36; i++) {
        const f = (k > 0 ? i : 36-i)/36;
        add(x+k*(lane+(radius-lane)*ramp(0,1,f)),z-50+50*f,20,!!yard && k > 0 && i === 36);
      }
    }
    bend(inward,450-lane,0,1,1,0);
    bend(roadX+lane,450-lane,1,0,0,1);
    approach(1);
    if (yard) {
      bend(roadX+lane,yard.entry-lane,0,1,1,0);
      bend(x+lane,yard.entry-lane,1,0,0,1);
    }
    apron(1);
    for (let i = 1; i < 28; i++) {
      add(x+radius*cos(i*PI/28),z+radius*sin(i*PI/28),16,!yard && i === 14);
    }
    apron(-1);
    if (yard) {
      bend(x-lane,yard.entry+lane,0,-1,-1,0);
      bend(roadX-lane,yard.entry+lane,-1,0,0,-1);
    }
    approach(-1);
    bend(roadX-lane,450+lane,0,-1,-1,0);
    bend(back,450+lane,-1,0,0,-1);
  }
  add(back,-160);
  return points;
}

/** Survey sites with room for the slips on both sides of the station. */
export function motorwayJunctions(road,world) {
  return road.stops.filter(stop => ["exit","service"].includes(stop.kind)
    && stop.s >= reach && stop.s+reach <= road.length)
    .map(stop => junction(world,road,directions.includes(stop.side) ? stop : {...stop,side:1}));
}

// Interpolate the actual 3D chord lengths. Short tangents at street corners
// keep the nose continuous without bowing the long straights into buildings.
export function drivePath(road,points,direction = 1,returnDirection = 1) {
  let length = 0, arrival;
  const nodes = [];
  for (const p of points) {
    const position = vector(p.up).multiplyScalar(road.radius+p.height);
    const previous = nodes.at(-1);
    const distance = previous ? previous.position.distanceTo(position) : 0;
    if (distance > 12) for (const d of [4,distance-4]) {
      nodes.push({position:previous.position.clone().lerp(position,d/distance),at:length+d,limit:35});
    }
    length += distance;
    if (p.arrival) arrival = length;
    nodes.push({position,at:length,limit:p.limit});
  }
  for (let i = nodes.length-1; i >= 0; i--) {
    const p = nodes[i], next = nodes[i+1], last = nodes[i-1];
    p.tangent = (next ?? p).position.clone().sub((last ?? p).position).normalize();
    if (!last || !next) {
      const end = last ? points.at(-1) : points[0];
      p.tangent = vector(end.forward).multiplyScalar(Math.sqrt(1-end.grade**2))
        .addScaledVector(vector(end.up),end.grade).multiplyScalar(last ? returnDirection : direction);
    }
    p.speed2 = (p.limit/3.6)**2;
    if (next) p.speed2 = min(p.speed2,next.speed2+4*(next.at-p.at));
  }
  function sample(metres) {
    const d = max(0,min(length,metres));
    let lo = 0, hi = nodes.length-1;
    while (hi > lo+1) {
      const mid = (lo+hi)>>1;
      if (d < nodes[mid].at) hi = mid;
      else lo = mid;
    }
    const a = nodes[lo], b = nodes[hi], step = b.at-a.at, t = (d-a.at)/step;
    const chord = b.position.clone().sub(a.position).multiplyScalar(1/step);
    const c = chord.clone().multiplyScalar(3).addScaledVector(a.tangent,-2).sub(b.tangent);
    const e = a.tangent.clone().add(b.tangent).addScaledVector(chord,-2);
    const up = a.position.clone().addScaledVector(a.tangent,t*step)
      .addScaledVector(c,t*t*step).addScaledVector(e,t*t*t*step);
    const height = up.length()-road.radius;
    up.normalize();
    const nose = a.tangent.clone().addScaledVector(c,2*t).addScaledVector(e,3*t*t).normalize();
    const grade = nose.dot(up), forward = nose.projectOnPlane(up).normalize();
    const right = forward.clone().cross(up);
    const curve = (2*c.dot(right)+6*t*e.dot(right))/step;
    const limit = t < 1 ? a.limit : b.limit;
    const speed = Math.sqrt(min((limit/3.6)**2,mix(a.speed2,b.speed2,t)));
    return {up:up.toArray(),forward:forward.toArray(),right:right.toArray(),height,grade,curve,
      limit,speed};
  }
  return {length,arrival,sample};
}
