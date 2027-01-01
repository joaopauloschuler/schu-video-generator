// SCHU Civilization Engine. Motorway stations measure great-circle metres on the host world.
import {cross, dot, square, unit} from "vidgen/space-camera";
import {EARTH} from "./planet-earth.js";
import {geography} from "./planet-earth-map.js";
import {advance, distance, latLon, offsetDirection, onGlobe, tangentFrame} from "./planet-surface.js";
import {hash} from "./planet-noise.js";
import {colonies, reservations, reservedRadius} from "./planet-colonies.js";
import {cities, corridors, waypoints} from "./planet-civilization-data.js";

const rad = Math.PI/180, maxCosine = Math.cos(30*rad), clearance = 20000;
const detour = 1.55;

function drySite(city,seed) {
  const {radius} = EARTH;
  const {sourceLat,sourceLon,id} = city, origin = onGlobe(sourceLat,sourceLon);
  const sample = {};
  // Leave room for both the terrain noise and a runway or launch pad in any direction.
  function dry(up) {
    const [lat,lon] = latLon(up);
    geography(lon,lat,sample);
    return sample.coast > 11500 && sample.river > 4300;
  }
  for (let r = 0; r <= 80000; r += 2500) {
    for (let i = 0; i < (r ? 24 : 1); i++) {
      const angle = i*15*rad;
      const up = offsetDirection(origin,r*Math.sin(angle),r*Math.cos(angle),radius);
      if (!dry(up)) continue;
      let clear = true;
      for (let j = 0; j < 16 && clear; j++) {
        const a = j*22.5*rad;
        clear = dry(offsetDirection(up,5000*Math.sin(a),5000*Math.cos(a),radius));
      }
      if (clear) {
        const [lat,lon] = latLon(up);
        for (const c of id) seed = hash(seed ^ c.charCodeAt(0));
        return {...city,kind:"city",lat,lon,up,seed:seed >>> 0};
      }
    }
  }
  throw new Error(`No dry site for ${city.name}`);
}

function projectsInside(start,end,normal,up,epsilon = 0) {
  return dot(cross(start,up),normal) > epsilon && dot(cross(up,end),normal) > epsilon;
}

/** Strict intersection of two minor arcs between unit directions. Interpolate
 * chord CD at the plane of AB, then exclude the opposite-hemisphere solution. */
export function arcIntersection(a,b,c,d) {
  const normal = cross(a,b), u = dot(normal,c), v = dot(normal,d);
  if (u*v >= 0 || Math.min(Math.abs(u),Math.abs(v)) < 1e-14) return null;
  const up = unit(c.map((x,i) => x*Math.abs(v)+d[i]*Math.abs(u)));
  return projectsInside(a,b,normal,up,1e-14) ? up : null;
}

// Sample an approximate construction cost. The full deck survey stays lazy.
function survey(world,a,b,corridor) {
  const {radius} = world, earth = world.id === EARTH.id;
  const normal = unit(cross(a.up,b.up)), forward = cross(normal,a.up);
  const length = distance(a.up,b.up,radius);
  const steps = earth ? Math.ceil(length/55000) : Math.max(6,Math.min(32,Math.ceil(length/30000)));
  let wet = 0, mountains = 0;
  const sample = {};
  let previous = earth ? 0 : world.height(a.up);
  for (let i = 0; i < steps; i++) {
    const up = advance(a.up,forward,(i+.5)*length/steps,radius).up;
    if (earth) {
      const [lat,lon] = latLon(up);
      geography(lon,lat,sample);
      if (sample.coast < 0 || sample.river < 1090) wet++;
      else mountains += sample.belt;
    } else {
      world.surface(up,sample);
      if (sample.depth > 0) wet++;
      else mountains += Math.min(1,Math.abs(sample.height-previous)/(length/steps*.03));
      previous = sample.height;
    }
  }
  const waterFraction = wet/steps, relief = mountains/steps;
  // Water and rugged terrain cost more to build across than to drive across.
  const construction = length*(1+2.8*waterFraction+.9*relief);
  const cost = length*(1+.3*waterFraction+.25*relief);
  return {id:[a.id,b.id].sort().join("~"),a:a.id,b:b.id,normal,length,waterFraction,relief,construction,cost,corridor};
}

function junctions(nodes) {
  return new Map(nodes.map(n => [n.id,[]]));
}

function connect(adjacency,edge) {
  const {a,b} = edge;
  adjacency.get(a).push({edge,to:b,sign:1});
  adjacency.get(b).push({edge,to:a,sign:-1});
}

function interchange(id,up,number) {
  const [lat,lon] = latLon(up);
  return {id,name:`Interchange ${number}`,kind:"junction",lat,lon,up};
}

function canLeave(exits,normal,sign) {
  return exits.length < 4 && exits.every(link =>
    dot(normal,link.edge.normal)*sign*link.sign <= maxCosine);
}

function planningArea(world,reserved) {
  const {radius} = world, earth = world.id === EARTH.id;
  const passesNear = (start,end,normal,up,metres = clearance) =>
    Math.abs(dot(normal,up))*radius <= metres && projectsInside(start,end,normal,up);
  return {
    radius,passesNear,earth,
    separation:(a,b) => distance(a,b,radius),
    survey:(a,b,name) => survey(world,a,b,name),
    blocked:(a,b,normal) => reserved.some(up => passesNear(a,b,normal,up,reservedRadius)),
    maxLink:earth ? 3400000 : 1.3*radius,
    maxConstruction:earth ? 3200000 : 1.25*radius,
  };
}

// Dijkstra. The same weights decide which detours justify another motorway.
function shortest(adjacency,from,to) {
  if (!adjacency.has(from) || !adjacency.has(to)) return null;
  const previous = new Map(), costs = new Map([[from,0]]), pending = new Set([from]);
  while (pending.size) {
    let id, cost = Infinity;
    for (const key of pending) if (costs.get(key) < cost) {
      id = key;
      cost = costs.get(key);
    }
    if (id === to) {
      const path = [to];
      while (id !== from) path.push(id = previous.get(id));
      return {cost,path:path.reverse()};
    }
    pending.delete(id);
    for (const {edge,to:next} of adjacency.get(id)) {
      const value = cost+edge.cost;
      if (value >= (costs.get(next) ?? Infinity)) continue;
      costs.set(next,value);
      previous.set(next,id);
      pending.add(next);
    }
  }
  return null;
}

function plan(nodes,byId,sites,corridors,area) {
  const {separation,survey,passesNear,blocked,maxLink,maxConstruction} = area;
  const adjacency = junctions(nodes), lines = [];
  function accept(edge) {
    const {a,b,normal} = edge, start = byId.get(a).up, end = byId.get(b).up;
    if (!canLeave(adjacency.get(a),normal,1) || !canLeave(adjacency.get(b),normal,-1)) return false;
    if (blocked(start,end,normal)) return false;
    // Keep through traffic away from unrelated junctions, even on near misses.
    for (const node of nodes) {
      if (node.id !== a && node.id !== b && passesNear(start,end,normal,node.up)) return false;
    }
    const crossings = [];
    for (const line of lines) {
      const {a:c,b:d} = line.edge;
      if (a === c || a === d || b === c || b === d) continue;
      const up = arcIntersection(start,end,byId.get(c).up,byId.get(d).up);
      if (!up) continue;
      if (Math.abs(dot(normal,line.edge.normal)) > maxCosine ||
          nodes.some(node => separation(node.up,up) < clearance) ||
          crossings.some(hit => separation(hit.up,up) < clearance)) return false;
      crossings.push({line,up});
    }
    const cuts = [];
    for (const {line,up} of crossings) {
      const id = "x-"+[line.edge.id,edge.id].sort().join("_");
      const node = interchange(id,up,nodes.length+1);
      byId.set(id,node);
      nodes.push(node);
      cuts.push(node);
      line.cuts.push(node);
    }
    connect(adjacency,edge);
    lines.push({edge,cuts});
    return true;
  }

  for (const [name,path] of Object.entries(corridors)) {
    for (let i = 1; i < path.length; i++) {
      const edge = survey(byId.get(path[i-1]),byId.get(path[i]),name);
      if (!accept(edge)) return null;
    }
  }

  const candidates = [];
  sites.forEach((a,i) => {
    for (const b of sites.slice(i+1)) {
      if (separation(a.up,b.up) > maxLink) continue;
      const edge = survey(a,b,"Regional");
      candidates.push({edge,priority:edge.construction/(1+.03*((a.importance ?? 0)+(b.importance ?? 0)))});
    }
  });
  candidates.sort((a,b) => a.priority-b.priority);
  // Join separate components, remove dead ends, then shorten large detours.
  // Plan whole corridors first. Junctions offer extra turns on the finished network.
  for (const pass of ["connect","second","detour"]) {
    for (const {edge} of candidates) {
      const {a,b,cost} = edge, left = adjacency.get(a), right = adjacency.get(b);
      if (left.length >= 4 || right.length >= 4 || left.some(link => link.to === b)) continue;
      if (pass === "second" && left.length >= 2 && right.length >= 2) continue;
      if (pass === "connect" && shortest(adjacency,a,b)) continue;
      if (pass === "detour" &&
          (edge.construction > maxConstruction || shortest(adjacency,a,b)?.cost <= cost*detour)) continue;
      accept(edge);
    }
  }
  const reached = new Set([corridors["World Lap"][0]]);
  for (const id of reached) for (const {to} of adjacency.get(id)) reached.add(to);
  if (reached.size !== adjacency.size || sites.some(n => adjacency.get(n.id).length < 2)) return null;
  return lines;
}

// Project onto each existing motorway after splitting its crossings. Compare the
// travel saved to either end with the cost of building just the new city spur.
function addSpurs(sites,nodes,byId,edges,adjacency,area) {
  const {radius,separation,survey,passesNear,blocked,maxConstruction} = area;
  const point = id => byId.get(id).up;
  for (const edge of edges.slice()) {
    const a = byId.get(edge.a), b = byId.get(edge.b);
    let best;
    for (const city of sites) {
      const exits = adjacency.get(city.id);
      if (exits.length >= 4 || city === a || city === b ||
          Math.abs(dot(city.up,edge.normal))*radius > edge.length ||
          !projectsInside(a.up,b.up,edge.normal,city.up)) continue;
      const up = square(city.up,edge.normal);
      const node = interchange("t-"+city.id+"_"+edge.id,up,nodes.length+1);
      const spur = survey(city,node,"Regional");
      if (spur.length >= edge.length || spur.construction > maxConstruction ||
          !canLeave(exits,spur.normal,1) || blocked(city.up,up,spur.normal)) continue;
      if (nodes.some(n => separation(n.up,up) <= clearance ||
          (n !== city && passesNear(city.up,up,spur.normal,n.up)))) continue;
      if (edges.some(e => e !== edge && (passesNear(point(e.a),point(e.b),e.normal,up) ||
          arcIntersection(city.up,up,point(e.a),point(e.b))))) continue;
      const left = survey(a,node,edge.corridor), right = survey(node,b,edge.corridor);
      const saved = Math.max(shortest(adjacency,city.id,a.id).cost-left.cost,
        shortest(adjacency,city.id,b.id).cost-right.cost)-spur.cost;
      const gain = saved/spur.construction;
      if (gain > (best?.gain ?? detour-1)) best = {node,spur,left,right,gain};
    }
    if (!best) continue;
    const {node,spur,left,right} = best;
    nodes.push(node);
    byId.set(node.id,node);
    adjacency.set(node.id,[]);
    for (const id of [a.id,b.id]) adjacency.set(id,adjacency.get(id).filter(l => l.edge !== edge));
    edges.splice(edges.indexOf(edge),1,left,right);
    edges.push(spur);
    for (const part of [left,right,spur]) connect(adjacency,part);
  }
}

function cityHeading(city,exits,byId) {
  const {east,north} = tangentFrame(city.up);
  const bearings = exits.map(({to}) => {
    const dir = square(byId.get(to).up,city.up);
    return Math.atan2(dot(dir,east),dot(dir,north))/rad;
  }).sort((a,b) => a-b);
  bearings.push(bearings[0]+360);
  let gap = 0, heading = 0;
  for (let i = 1; i < bearings.length; i++) {
    const span = bearings[i]-bearings[i-1];
    if (span > gap) {
      gap = span;
      heading = (bearings[i]-span/2+360)%360;
    }
  }
  return heading;
}

function graph(area,nodes,corridors) {
  const {separation,survey} = area;
  const sites = nodes.filter(n => n.kind === "city");
  const byId = new Map(nodes.map(n => [n.id,n]));
  const lines = plan(nodes,byId,area.earth ? sites : nodes.slice(),corridors,area);
  if (!lines) return null;
  const adjacency = junctions(nodes), edges = [];
  for (const {edge,cuts} of lines) {
    const a = byId.get(edge.a), b = byId.get(edge.b);
    cuts.sort((u,v) => separation(a.up,u.up)-separation(a.up,v.up));
    const path = [a,...cuts,b];
    for (let i = 1; i < path.length; i++) {
      const part = cuts.length ? survey(path[i-1],path[i],edge.corridor) : edge;
      connect(adjacency,part);
      edges.push(part);
    }
  }
  addSpurs(sites,nodes,byId,edges,adjacency,area);
  const itinerary = [corridors["World Lap"][0]];
  for (const edge of edges) if (edge.corridor === "World Lap") itinerary.push(edge.b);
  for (const city of sites) city.heading = cityHeading(city,adjacency.get(city.id),byId);
  const route = (from,to) => shortest(adjacency,from,to)?.path ?? [];
  const lap = (sign = 1) => sign < 0 ? itinerary.slice().reverse() : itinerary.slice();
  return {cities:sites,nodes,edges,byId,adjacency,route,lap};
}

/** Build the Earth graph. route and lap return ordered node IDs. Each adjacency
 * entry gives the next ID, edge and sign (+1 from edge.a to edge.b). */
export function earthCivilization(world = EARTH) {
  if (world.id !== EARTH.id) throw new RangeError("Earth civilization requires Earth");
  const sites = cities.map(city => drySite(city,world.seed));
  const nodes = sites.concat(waypoints.map(([id,name,lat,lon]) =>
    ({id,name,lat,lon,up:onGlobe(lat,lon),kind:"waypoint"})));
  const result = graph(planningArea(world,[]),nodes,corridors);
  if (!result) throw new Error("Conflicting Earth corridors");
  return result;
}

// Reserve 8 km for the level approaches and charging stop on a short link.
// The detailed survey allows a 3.3% grade between those sections.
function feasibleGrades(world,{nodes,edges}) {
  const heights = new Map(nodes.map(node => [node.id,world.height(node.up)]));
  return edges.every(({a,b,length}) => length > clearance &&
    Math.abs(heights.get(a)-heights.get(b)) <= .028*(length-8000));
}

// Check complete proposals so new settlements clear of the existing roads
// cannot change the random sequence, the network or saved journey addresses.
function overlapsTown({nodes,edges,byId},up,area) {
  // Facing spaceports extend nearly 5 km from a city hub and 4 km from a player town.
  return nodes.some(n => area.separation(n.up,up) < (n.kind === "city" ? 9000 : 6000)) ||
    edges.some(e => area.passesNear(byId.get(e.a).up,byId.get(e.b).up,e.normal,up,6000));
}

/** Build the graph on an ungraded world. Pass the existing regional motorway and
 * restored town plans. Return null for atmospheric destinations or unsuitable land. */
export function planetCivilization(world,{road,towns = []} = {}) {
  if (!world?.surface) return null;
  if (world.id === EARTH.id) return earthCivilization(world);
  const reserved = reservations(world,road), area = planningArea(world,reserved);
  for (let attempt = 0; attempt < 24+4*towns.length; attempt++) {
    const layout = colonies(world,reserved,attempt);
    if (!layout) continue;
    const result = graph(area,layout.nodes,layout.corridors);
    if (!result || result.cities.length < 3 || !feasibleGrades(world,result)) continue;
    result.townConflict = up => overlapsTown(result,up,area);
    if (!towns.some(t => result.townConflict(t.up))) return result;
  }
  return null;
}
