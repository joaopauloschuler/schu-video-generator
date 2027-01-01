// Settlement sites for the solid worlds beyond Earth. All distances are metres.
import {rng} from "./music-time.js";
import {hash} from "./planet-noise.js";
import {distance,latLon,offsetDirection,onGlobe} from "./planet-surface.js";

export const reservedRadius = 11000;
const roots = ["Alt","Av","Cal","Cer","Cor","Eri","Fen","Hel","Ith","Kel","Lor","Lys",
  "Mir","Nor","Or","Pel","Ryn","Ser","Sol","Tal","Tor","Val","Vel","Zar"];
const endings = ["ara","avia","ena","eris","essa","ia","ion","ora","os","une","yn"];
const districts = ["civic","culture","market","finance","industry"];
const materials = ["stone","glass","concrete","sandstone"];

// The feeder, city, runway and launch pad fit within 5 km of the motorway hub.
// Sample the whole footprint before the graph has determined the city's bearing.
function siteScore(world,up) {
  const h = world.floor(up);
  if (world.liquid && h < 150) return Infinity;
  let score = 0;
  for (const range of world.liquid ? [1500,3200,5100] : [3000]) {
    const count = world.liquid ? 16 : 6;
    for (let i = 0; i < count; i++) {
      const angle = 2*Math.PI*i/count;
      const q = offsetDirection(up,range*Math.cos(angle),range*Math.sin(angle),world.radius);
      const elevation = world.floor(q);
      if (world.liquid && elevation < 100) return Infinity;
      score = Math.max(score,Math.abs(elevation-h)/range);
    }
  }
  return score;
}

export function roadSites(road) {
  const n = Math.ceil(road.length/8000);
  return Array.from({length:n+1},(_,i) => road.sample(i*road.length/n).up);
}

/** Keep catalogue landing sites, vents and the entire regional road clear. */
export function reservations(world,road) {
  const points = world.sites.map(s => onGlobe(s.lat,s.lon));
  for (const vent of world.vents ?? []) points.push(vent.up);
  if (road) points.push(...roadSites(road));
  return points;
}

/** Space the lap by longitude. Search each sector for gentle land and use
 * uninhabited waypoints to carry the lap through stretches of open sea. */
export function colonies(world,reserved,attempt) {
  const {radius} = world;
  let seed = world.seed;
  for (const c of world.id) seed = hash(seed ^ c.charCodeAt(0));
  const random = rng(hash(seed+attempt)), pick = list => list[Math.floor(random()*list.length)];
  const count = Math.min(22,10+2*Math.round(radius/1e6)), span = 360/count;
  const start = random()*360, phase = random()*2*Math.PI;
  const nodes = [], lap = [], names = new Set();

  function site(lat,lon,required) {
    let score = Infinity, anchor, best;
    for (let i = 0; i < (world.liquid ? 32 : 5); i++) {
      const up = onGlobe(lat+(random()-.5)*span*.58,lon+(random()-.5)*span*.52);
      if (reserved.some(p => distance(p,up,radius) < reservedRadius)) continue;
      anchor ??= up;
      const value = siteScore(world,up);
      if (value < score) {
        score = value;
        best = up;
        if (score < .025) break;
      }
    }
    if (!best && (!required || !anchor)) return;
    const up = best ?? anchor, [latitude,longitude] = latLon(up);
    const node = {up,lat:latitude,lon:longitude};
    if (!best) return {...node,id:"relay-"+nodes.length,name:"Relay "+(nodes.length+1),kind:"waypoint"};
    let name;
    do name = pick(roots)+pick(endings); while (names.has(name));
    names.add(name);
    const importance = 1+Math.floor(random()*5);
    return {...node,id:world.id+"-"+name.toLowerCase(),name,kind:"city",
      sourceLat:latitude,sourceLon:longitude,seed:hash(seed+nodes.length) >>> 0,
      region:Math.abs(latitude) < 20 ? "Equatorial" : latitude > 0 ? "Northern" : "Southern",
      climate:world.label ?? (world.climate.air ? world.name : "Airless"),
      architecture:pick(materials),district:pick(districts),importance,
      population:Math.round(250000*importance**2*(.7+.6*random()))};
  }

  for (let i = 0; i < count; i++) {
    const lat = 12*Math.sin(phase+i*2*Math.PI/count);
    const node = site(lat,start+i*span,true);
    if (!node) return null;
    nodes.push(node);
  }
  const first = nodes.findIndex(n => n.kind === "city");
  if (first < 0) return null;
  for (let i = first; i <= first+count; i++) lap.push(nodes[i%count].id);
  for (let i = 0; i < count; i++) {
    const node = site((i%2 ? 1 : -1)*(36+random()*14),start+(i+.5)*span,false);
    if (node) nodes.push(node);
  }
  return {nodes,corridors:{"World Lap":lap}};
}
