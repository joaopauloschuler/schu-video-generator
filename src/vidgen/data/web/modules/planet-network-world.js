// Body-fixed metres. The graph, terrain and driving API share road objects.
import {rng} from "./music-time.js";
import {illuminatedMap} from "./planet-earth-map.js";
import {EARTH} from "./planet-earth.js";
import {planetCivilization} from "./planet-civilization.js";
import {reservations,reservedRadius,roadSites} from "./planet-colonies.js";
import {buildHighways} from "./planet-network.js";
import {createTraverse,motorwayFor} from "./planet-motorway.js";
import {motorwayWorld} from "./planet-motorway-view.js";
import {settledWorld,starterPlan} from "./planet-settlements.js";
import {advance,distance,headingVector,onGlobe} from "./planet-surface.js";

function dryTraverse(world,road) {
  if (!world.liquid) return true;
  for (let s = 0; s <= road.length; s += 500) {
    for (const x of [-1750,0,1750]) if (world.floor(road.sample(s,x).up) < 100) return false;
  }
  for (const town of road.towns) {
    for (let z = -200; z <= town.maxZ; z += 200) {
      for (const x of [-120,100,320]) if (world.floor(town.pose(x,z).up) < 100) return false;
    }
  }
  return true;
}

// Rank a few open districts by relief before spending a full road survey.
// Screen saved towns last, so unrelated new settlements never reorder the choices.
function traverse(world,network,towns,length) {
  const {radius} = world, random = rng(world.seed), reserved = reservations(world);
  const margin = reservedRadius+length/2*radius/(radius-world.relief);
  const regions = [];
  for (let i = 0; i < 512 && regions.length < 12; i++) {
    const lat = 160*random()-80, lon = 360*random()-180, heading = 180*random();
    const up = onGlobe(lat,lon), forward = headingVector(up,heading);
    if (reserved.some(p => distance(up,p,radius) < margin) || network.nearby(up,margin).length) continue;
    let relief = 0, last;
    for (let d = -length/2; d <= length/2; d += 3000) {
      const h = world.floor(advance(up,forward,d,radius).up);
      if (world.liquid && h < 150) {
        relief = Infinity;
        break;
      }
      relief = Math.max(relief,Math.abs(h-(last ?? h)));
      last = h;
    }
    if (Number.isFinite(relief)) regions.push({relief,region:{center:{lat,lon},heading,length}});
  }
  for (const {region} of regions.sort((a,b) => a.relief-b.relief)) {
    const road = createTraverse(world,region), sites = roadSites(road);
    const conflict = up => sites.some(p => distance(p,up,radius) < reservedRadius);
    if (!towns.some(t => conflict(t.up)) && dryTraverse(world,road)) {
      road.townConflict = conflict;
      return road;
    }
  }
}

/** Append permanent sites after restored towns. The array stays live. Gas
 * giants return null and worlds without suitable land keep just their settlements. */
export function createNetworkWorld(base,{road,towns} = {}) {
  if (!base?.surface) return null;
  towns ??= [starterPlan(base)].filter(Boolean);
  road ??= motorwayFor(base);
  const graph = planetCivilization(base,{road,towns});
  const network = graph && buildHighways(base,graph);
  if (!network && (!road || base.liquid)) return settledWorld(base,towns);
  if (!road) road = traverse(base,network,towns,48000) ?? traverse(base,network,towns,24000);
  if (road) towns.push(...road.towns);
  if (network) towns.push(...graph.cities.map(city => network.hub(city).town));
  const world = motorwayWorld(base,road,towns,network);
  let coarse = base;
  if (base.id === EARTH.id) {
    const london = towns.find(t => t.shipyard);
    if (london) {
      world.shipyard = london.shipyard;
      // Allow for both coarse triangles on long final and the blend around new foundations.
      const zones = world.shipyard.runwayZones.map(([l,r,b,f]) => [l-400,r+400,b-400,f+400]);
      coarse = settledWorld(base,[{...london,zones}]);
      world.runwayConflict = up => {
        const p = london.local(up);
        return p && zones.some(([l,r,b,f]) => p.x>=l && p.x<=r && p.z>=b && p.z<=f);
      };
    }
    let atlas;
    world.earthMap = () => atlas ??= illuminatedMap(base.earthMap(),graph,road,towns);
  } else if (graph) {
    world.townConflict = up => graph.townConflict(up) || !!road?.townConflict?.(up);
  }
  // Coarse tiles span entire continents. Survey only once the grid can resolve the corridor.
  world.coarseSurface = (up,out) => {
    coarse.surface(up,out);
    out.roadOffset = out.aboveDeck = out.onRoute = 0;
    return out;
  };
  return world;
}

/** Earth includes the illuminated atlas, Alpine Motorway and London Shipyard. */
export function createEarth(base = EARTH,options) {
  if (base.id !== EARTH.id) throw new RangeError("Earth civilization requires Earth");
  return createNetworkWorld(base,options);
}
