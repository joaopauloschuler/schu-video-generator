// Shared Earth in body-fixed metres. The graph, terrain and driving API share road objects.
import {illuminatedMap} from "./planet-earth-map.js";
import {EARTH} from "./planet-earth.js";
import {earthCivilization} from "./planet-civilization.js";
import {buildHighways} from "./planet-network.js";
import {motorwayFor} from "./planet-motorway.js";
import {motorwayWorld} from "./planet-motorway-view.js";
import {starterPlan} from "./planet-settlements.js";

/** Append permanent sites after any restored player towns. The supplied array stays live. */
export function createEarth(base = EARTH,{road = motorwayFor(base),towns = [starterPlan(base)]} = {}) {
  const graph = earthCivilization(base), network = buildHighways(base,graph);
  towns.push(...road.towns,...graph.cities.map(city => network.hub(city).town));
  const world = motorwayWorld(base,road,towns,network);
  world.shipyard = towns.find(t => t.shipyard)?.shipyard;
  let atlas;
  world.earthMap = () => atlas ??= illuminatedMap(base.earthMap(),graph,road,towns);
  // Coarse tiles span entire continents. Survey only once the grid can resolve the corridor.
  world.coarseSurface = (up,out) => {
    base.surface(up,out);
    out.roadOffset = out.aboveDeck = out.onRoute = 0;
    return out;
  };
  return world;
}
