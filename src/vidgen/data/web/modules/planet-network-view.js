import {Line3,Vector3} from "three";
import {createPlanet} from "./planet-engine.js";
import {createCity} from "./planet-city.js";
import {createMotorwayView} from "./planet-motorway-view.js";
import {RUNWAY_Z} from "./planet-shipyard.js";

/** Keep only nearby cities resident, including on a steered approach from a different site. */
export function cityView(scene,world,lamps) {
  const visible = new Map();
  const london = world.settlements.find(t => t.shipyard);
  const strip = london && new Line3(london.shipyard.toEarth([0,0,RUNWAY_Z]),
    london.shipyard.toEarth([0,0,RUNWAY_Z-london.runway.length]));
  const closest = new Vector3();
  function update(camera) {
    // Four nearby outposts can otherwise evict London during a roll along the strip.
    const runwayDistanceSq = strip && camera.position.distanceToSquared(
      strip.closestPointToPoint(camera.position,true,closest));
    const range = town => Math.min(camera.position.distanceToSquared(town.origin),
      town === london ? runwayDistanceSq : Infinity);
    const nearby = world.settlements.filter(town => range(town) < 20000**2)
      .sort((a,b) => range(a)-range(b)).slice(0,4);
    for (const town of nearby) {
      if (visible.has(town)) continue;
      const city = createCity(world,town);
      lamps?.lightCity(city.object);
      scene.add(city.object);
      visible.set(town,city);
    }
    for (const [town,city] of visible) {
      if (nearby.includes(town)) {
        city.update(camera);
        continue;
      }
      city.dispose();
      visible.delete(town);
    }
  }
  update.dispose = () => {
    for (const city of visible.values()) city.dispose();
    visible.clear();
  };
  return update;
}

/** Add object to the planet scene. Pass cities:false for an external cityView.
 * update accepts createPlanet options plus optional driving, traffic and trafficRoad. */
export function createPlanetView(renderer,world,{cities = true,...options} = {}) {
  const planet = createPlanet(renderer,world,options);
  const towns = cities && world.settlements ? cityView(planet.object,world,planet.air.lamps) : null;
  const roads = (world.motorway || world.network) &&
    createMotorwayView(world.motorway,{air:planet.air,network:world.network});
  if (roads) planet.object.add(roads.object);
  function update(camera,frame) {
    const stats = planet.update(camera,frame);
    towns?.(camera);
    roads?.update(camera,{driving:frame?.driving,traffic:frame?.traffic,trafficRoad:frame?.trafficRoad});
    return stats;
  }
  function dispose() {
    towns?.dispose();
    roads?.dispose();
    planet.dispose();
  }
  return {...planet,roads,update,dispose};
}
