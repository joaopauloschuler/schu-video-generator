// A right-hand rotary in deck metres. Each arm points away from the centre.
// Bearings increase clockwise from north. Cars circle in decreasing order.
import {Vector3} from "three";
import {cross,dot} from "vidgen/space-camera";
import {advance,headingVector,tangentFrame} from "./planet-surface.js";
import {chord,mix,ramp} from "./planet-noise.js";
import {lanes} from "./planet-motorway.js";
import {SHIPYARD_CITY,planShipyard} from "./planet-shipyard.js";
import {cityDistricts} from "./planet-districts.js";
import {motorwayTown,drivePath,streets,streetLane,townTargets} from "./planet-motorway-junctions.js";

const {PI,cos,sin,asin,abs,atan2,max,ceil} = Math;
export const trim = 600;
const ring = 185, fillet = 41, avenue = 1280;

function arm(angle,end,lane,link,town) {
  const delta = asin((lane+fillet)/(ring+fillet));
  const start = (ring+fillet)*cos(delta);
  const map = (z,x,h = 0) => [z*cos(angle)-x*sin(angle),z*sin(angle)+x*cos(angle),h];
  // The fillet centre is one radius outside the lane and one radius beyond
  // the rotary. Two fillets consume less than the smallest (30°) gap.
  function bend(t,side,offset = 0,h = 0) {
    const a = t*(PI/2-delta), r = fillet-offset;
    return map(start-r*sin(a),side*(lane+fillet-r*cos(a)),h);
  }
  const lift = z => link ? 0 : -.364*ramp(end-215,end-22,z)+town.approachLift(z-avenue);
  const limit = z => link ? (z >= 418 ? 130 : z >= 248 ? 90 : 35)
    : z < 248 || z > end-93 ? 35 : 55;
  return {...link,angle,start,end,lane,delta,map,bend,lift,limit};
}

function district(world,node,height,radius) {
  const heading = headingVector(node.up,node.heading);
  const axis = advance(node.up,heading,avenue,radius);
  const up = advance(axis.up,cross(axis.forward,axis.up),10,radius).up;
  // A level spaceport road lets the apron and runway share one tangent plane.
  const yard = node.id === SHIPYARD_CITY;
  const town = motorwayTown(world,node,up,new Vector3(...axis.forward),height,yard ? 0 : undefined);
  cityDistricts(town,node);
  if (yard) town.shipyard = planShipyard(town);
  return town;
}

// Split the continuous town circuit at its parking position. Preserve the
// tangent from both sides, even when the two trips use different motorways.
function streetLeg(world,town,target,depart) {
  const points = streets(world,town,target,true), i = points.findIndex(p => p.arrival);
  const position = p => new Vector3(...p.up).multiplyScalar(world.radius+p.height);
  const stop = points[i], up = new Vector3(...stop.up);
  const forward = position(points[i+1]).sub(position(points[i-1])).normalize();
  stop.grade = forward.dot(up);
  stop.forward = forward.projectOnPlane(up).normalize().toArray();
  return depart ? points.slice(i) : points.slice(0,i+1);
}

/** Plan a graph node without surveying any of its incident edges. */
export function highwayHub(world,node,height,links) {
  const {east,north} = tangentFrame(node.up), radius = world.radius+height;
  const arms = links.map(link => {
    const dir = cross(link.edge.normal,node.up);
    const angle = atan2(link.sign*dot(dir,east),link.sign*dot(dir,north));
    return arm(angle,trim*radius/world.radius,lanes.centers.at(-1),link);
  });
  const town = node.kind === "city" ? district(world,node,height,radius) : null;
  const feeder = town && arm(node.heading*PI/180,avenue-174,streetLane,null,town);
  if (feeder) arms.push(feeder);
  const targets = town ? townTargets(town) : [];
  if (town?.shipyard) targets.push("shipyard");

  // The mesh uses the same local axes via roadBatch.
  function sample(s,x = 0) {
    const {up,forward} = advance(node.up,north,s,radius);
    return {s,height,forward,right:east,up:x ? advance(up,east,x,radius).up : up};
  }
  function point([z,x,lift],limit) {
    return {up:sample(z,x).up,height:height+lift,limit};
  }
  function leg(path,key,side) {
    const points = [], n = ceil((path.end-path.start)/8);
    for (let i = 0; i <= n; i++) {
      const z = mix(path.end,path.start,i/n);
      points.push(point(path.map(z,side*path.lane,path.lift(z)),path.limit(z)));
    }
    for (let i = 1; i <= 20; i++) points.push(point(path.bend(i/20,side),35));
    if (path === feeder) {
      const street = streetLeg(world,town,key,side < 0);
      points.unshift(...(side < 0 ? street : street.reverse()));
    } else {
      const dir = cross(path.edge.normal,node.up);
      const {forward} = advance(node.up,dir.map(v => v*path.sign),trim,world.radius);
      points[0].forward = forward.map(v => v*side);
      points[0].grade = 0;
    }
    return side < 0 ? points : points.reverse();
  }

  /** Pass edge objects or city, airport, spaceport, shipyard. Limits are km/h, speed
   * is the braking envelope in m/s before applying an optional stop. */
  function route(from,to) {
    const find = key => targets.includes(key) ? feeder : arms.find(a => a.edge && a.edge === key);
    const a = find(from), b = find(to);
    if (!a || !b) return;
    const points = leg(a,from,-1);
    const start = a.angle-a.delta, turn = (start-b.angle-b.delta+4*PI)%(2*PI);
    const n = ceil(turn*ring/5);
    for (let i = 1; i < n; i++) {
      const angle = start-turn*i/n;
      points.push(point([ring*cos(angle),ring*sin(angle),0],55));
    }
    points.push(...leg(b,to,1));
    const {length,sample} = drivePath(world,points);
    return {length,sample};
  }

  /** Apply after the highway cut, before settledWorld. Reclaim the platform
   * even at marine junctions, without flattening the adjacent open water. */
  function foundation(up,ground,out) {
    const d = chord(up,node.up,radius);
    let blend = ramp(890,625,d);
    if (town && d < 1450) {
      const {x,z} = town.local(up);
      const edge = max(abs(x+10)-46,z+61,-z-760);
      blend = max(blend,ramp(170,0,edge));
    }
    if (!blend) return ground;
    if (out?.depth > 0) {
      out.r = .16;
      out.g = .19;
      out.b = .08;
      out.rock = 1-blend;
      out.depth = 0;
      out.river = false;
    }
    if (out && blend === 1) {
      out.graded = true;
      out.grass = out.forest = 0;
    }
    return mix(ground,height-.4,blend);
  }
  return {node,height,arms,ring,town,targets,route,foundation,radius:world.radius,sample};
}
