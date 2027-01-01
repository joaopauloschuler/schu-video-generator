// Local street plans in metres. X runs right, Z runs forward along the landing heading.
import {Matrix4, Quaternion, Vector3} from "three";
import {distance, groundAt, headingVector, onGlobe, surfaceGrid} from "./planet-surface.js";
import {mix, ramp} from "./planet-noise.js";
import {SHIPYARD_CITY,planShipyard} from "./planet-shipyard.js";

const vec = a => new Vector3(...a);
const dot = (v,a) => v.x*a[0]+v.y*a[1]+v.z*a[2];

function circuit() {
  const points = [[-10,0]];
  const corners = [[54,236],[166,236],[166,-76],[54,-76]];
  corners.forEach(([x,z],i) => {
    for (let j = 0; j <= 8; j++) {
      const angle = Math.PI*(i/2+j/16);
      points.push([x-64*Math.cos(angle),z+64*Math.sin(angle)]);
    }
  });
  points.push(points[0]);
  return points;
}

/** Initial transport hubs on the catalogue worlds. */
export function starterPlan(world) {
  const id = {earth:"prairie",moon:"crisium"}[world.id];
  const site = world.sites.find(s => s.id === id);
  return site && settlementPlan(world,site);
}

export const TOWN_RUNWAY = Object.freeze({x:-10,z:520,length:1040,width:46});

/** The first road is a closed circuit. London shares the Shipyard apron and Runway 36. */
export function settlementPlan(world,site,{height,maxGrade = Infinity,withAirport = true} = {}) {
  const {lat,lon,heading,level = 3} = site;
  const up = onGlobe(lat,lon), forward = vec(headingVector(up,heading)), normal = vec(up);
  const right = forward.clone().cross(normal), radius = world.radius+(height ?? world.height(up));
  const origin = normal.clone().multiplyScalar(radius);
  const quaternion = new Quaternion().setFromRotationMatrix(new Matrix4().makeBasis(right,normal,forward.clone().negate()));
  const loop = circuit(), roads = [{points:loop,width:18}];
  const yard = world.id === "earth" && site.id === SHIPYARD_CITY && level >= 3;
  const airport = level >= 2 && withAirport && !yard ? {x:-10,z:475} : null;
  const runway = airport && {...TOWN_RUNWAY};
  const spaceport = level >= 3 ? {x:170,z:3260,radius:52} : null;
  for (const z of [94,218]) roads.push({points:[[-10,z],[230,z]],width:13});
  roads.push({points:[[110,-140],[110,300]],width:13});
  if (airport || spaceport) roads.push({points:[[-10,236],[-10,runway?.z ?? 458]],width:18});
  if (spaceport) roads.push({points:[[-10,450],[170,450],[170,1660],[170,3090],[170,3260]],width:16});

  // Connect the graded runway and the distant launch site with one constant grade.
  const direction = (x,z,y) => origin.clone().addScaledVector(right,x).addScaledVector(forward,z)
    .addScaledVector(normal,y).normalize();
  const pad = spaceport && direction(spaceport.x,spaceport.z,0);
  const change = pad ? (world.radius+world.height(pad.toArray()))*pad.dot(normal)-radius : 0;
  const rise = yard ? 0 : Math.max(-1430*maxGrade,Math.min(1430*maxGrade,change));
  const grade = z => rise*Math.min(1,Math.max(0,(z-1660)/1430));
  function pose(x,z,bearing = 0) {
    const axis = direction(x,z,grade(z));
    const nose = forward.clone().applyAxisAngle(normal,-bearing*Math.PI/180).projectOnPlane(axis).normalize();
    return {up:axis.toArray(),forward:nose.toArray()};
  }
  function local(axis,height) {
    const cosine = dot(normal,axis);
    if (cosine <= 0) return null;
    const dz = dot(forward,axis)/cosine;
    const z = dz*radius;
    // Invert the perspective projection on the ramp, including on small moons.
    height ??= z <= 1660 ? 0 : dz*(radius+rise) >= 3090 ? rise : (z-1660)*rise/(1430-dz*rise);
    return {x:dot(right,axis)*(radius+height)/cosine,z:dz*(radius+height)};
  }

  const blocks = [];
  for (const x of [-50,31,79,141,189,270]) {
    for (const z of [-46,18,66,133,183,259]) {
      if (z === 259 && (x < 50 || x > 170)) continue;
      if (level === 1 && (x > 31 || z > 133)) continue;
      if (level === 2 && x > 141) continue;
      blocks.push({x,z,width:32,depth:36});
    }
  }
  const buildings = [...blocks];
  if (airport) {
    buildings.push({x:53,z:513,width:45,depth:20},{x:102,z:509,width:14,depth:14});
    for (let i = 0; i < 4; i++) buildings.push({x:84,z:runway.z+52+i*97,width:58,depth:60});
  }
  if (spaceport) for (const side of [-1,1]) {
    const x = spaceport.x+side*64;
    buildings.push({x,z:spaceport.z,width:12,depth:12},{x,z:spaceport.z+79,width:58,depth:42});
  }
  // Keep these bounds wide enough for terrain tiles on the approach.
  const zones = [[-100,320,-185,360]];
  if (airport || spaceport) zones.push([-110,235,300,yard ? 505 : 1660]);
  if (spaceport) zones.push([60,280,yard ? 400 : 1560,3400]);
  const maxZ = zones.at(-1)[3];
  const town = {site,up,origin,right,forward,normal,quaternion,pose,local,grade,loop,roads,airport,runway,spaceport,
    blocks,buildings,zones,maxZ};
  if (yard) {
    town.shipyard = planShipyard(town);
    town.airport = town.shipyard.parking;
    town.runway = town.shipyard.runway;
  }
  return town;
}

/** Fraction of a surface segment clear of buildings, including a vehicle margin in metres.
 * Allow departures from inside a footprint, e.g. an off-course touchdown or an older save. */
export function streetClearance(world,start,end,margin = 3) {
  let fraction = 1;
  for (const town of world.settlements ?? []) {
    const a = town.local(start,0), b = town.local(end,0);
    if (!a || !b || Math.min(a.x,b.x) > 400 || Math.max(a.x,b.x) < -400 ||
        Math.min(a.z,b.z) > town.maxZ || Math.max(a.z,b.z) < -200) continue;
    for (const block of town.buildings) {
      // A great circle projects to a line on the building's foundation plane.
      const height = town.grade(block.z);
      const from = height ? town.local(start,height) : a, to = height ? town.local(end,height) : b;
      const dx = to.x-from.x, dz = to.z-from.z;
      const x = block.x-from.x, z = block.z-from.z;
      const w = block.width/2+margin, d = block.depth/2+margin;
      if (!dx && Math.abs(x) >= w || !dz && Math.abs(z) >= d) continue;
      const first = Math.max(dx ? (x-Math.sign(dx)*w)/dx : -Infinity,dz ? (z-Math.sign(dz)*d)/dz : -Infinity);
      const last = Math.min(dx ? (x+Math.sign(dx)*w)/dx : Infinity,dz ? (z+Math.sign(dz)*d)/dz : Infinity);
      if (first >= 0 && first <= last && first < 1) {
        const hit = town.pose(from.x+first*dx,from.z+first*dz).up;
        fraction = Math.min(fraction,distance(start,hit,world.radius)/distance(start,end,world.radius));
      }
    }
  }
  return fraction;
}

/** Grade a settlement's foundations and blend the cut back into the surrounding terrain.
 * The supplied array stays live as the player builds. The catalogue world is unchanged. */
export function settledWorld(world,settlements) {
  const blend = 320, grid = surfaceGrid(world.radius,16000);
  // Players append towns and replace plans at the same site when expanding.
  let indexed = 0;
  function adjust(axis,h,out) {
    if (out && !world.motorway && !world.network) out.graded = false;
    while (indexed < settlements.length) {
      const {up,zones} = settlements[indexed];
      // Allow for a future spaceport and for the full diagonal of London's runway.
      let reach = 4100;
      for (const [left,right,back,front] of zones) {
        reach = Math.max(reach,Math.hypot(Math.max(-left,right)+blend,Math.max(-back,front)+blend));
      }
      grid.insert({index:indexed++,limit:Math.cos(reach/world.radius)},up,up,reach);
    }
    for (const {index,limit} of grid.lookup(axis)) {
      const town = settlements[index];
      const cosine = dot(town.normal,axis);
      if (cosine < limit) continue;
      const {x,z} = town.local(axis);
      let edge = Infinity;
      for (const [left,right,back,front] of town.zones) {
        edge = Math.min(edge,Math.max(left-x,x-right,back-z,z-front));
      }
      if (edge > blend || world.liquid && (out ? out.depth : world.isLiquid(axis))) continue;
      if (out && edge <= 0) {
        out.graded = true;
        if (world.vegetation) out.grass = out.forest = 0;
      }
      const datum = (town.origin.length()+town.grade(z))/cosine-world.radius;
      return mix(datum,h,ramp(0,blend,edge));
    }
    return h;
  }
  const height = axis => adjust(axis,world.height(axis));
  function surface(axis,out = {}) {
    world.surface(axis,out);
    out.height = adjust(axis,out.height,out);
    return out;
  }
  return {...world,settlements,height,surface,
    floor: axis => height(axis)-world.depth(axis),
    ground: (axis,reach = 1) => groundAt(axis,reach,world.radius,surface(axis),height),
    get sites() {
      return world.sites.concat(settlements.map(t => t.site).filter(site => !world.sites.includes(site)));
    },
  };
}
