import { createCircuit } from 'vidgen/planet-city';
import { createAircraft } from 'vidgen/planet-aircraft';
import { createPlanetRover } from 'vidgen/planet-rover';
import { localCircuit } from './mars-explorer-race.mjs';
import { navigation } from './mars-explorer-rover.mjs';
import { departurePad } from './mars-explorer-route.mjs';
import { chaseMotorway, deckHeight } from './mars-explorer-motorway-view.mjs';
import { terminal } from './mars-explorer-aircraft.mjs';

const byId = id => document.getElementById(id);

/** Keep the surface vehicles and timing gates in the lander's body-fixed scene. */
export function transport(scene,world,flight,{navigationPanel,metres,roverKey}) {
  let gates, course, vehicle;
  const models = new Map();
  const earth = world.id === 'earth';
  const carLabel = earth ? 'Hatchback' : 'Race car';

  for (const [id,key] of Object.entries({race:'L','board-plane':'F',car:'G',rover:'V',fly:'O'})) {
    byId(id).onclick = () => roverKey('Key'+key);
  }

  function modelFor(kind) {
    if (!models.has(kind)) {
      const vehicle = kind === 'plane' ? createAircraft(world) :
        createPlanetRover(world,{racer:kind === 'racer',roadCar:kind === 'car'});
      models.set(kind,vehicle);
      scene.add(vehicle.object);
    }
    return models.get(kind);
  }

  function parkedPlane(rover,seconds,sun) {
    if (!world.climate.pressureKPa || rover.rate !== 1) return;
    for (const town of world.settlements) {
      if (!town.airport) continue;
      const {x,z} = town.airport;
      const apron = town.shipyard?.runwayPose() ?? town.pose(x+28,z+33);
      const {range} = navigation(rover,apron);
      if (range > 250 || range < 12) continue;
      const vehicle = modelFor('plane');
      vehicle.object.visible = true;
      vehicle.update({...apron,seconds,sun,lift:0,speed:0,pitch:0,bank:0});
      break;
    }
  }

  // The service forecourt sits above graded terrain, even in free drive.
  function parkingHeight(trip) {
    if (trip?.navigation?.target !== 'service') return;
    const road = world.motorway;
    const junction = road.junctions.find(j => j.stop.s === trip.navigation.station);
    const axis = junction.parking(trip.direction).offset;
    return up => {
      const hit = road.project(up);
      if (hit && Math.abs(hit.s-junction.stop.s) <= 75) {
        const out = trip.direction*(hit.offset-axis);
        if (out >= -17 && out <= 47) return junction.height;
      }
      return world.height(up);
    };
  }

  function update(camera,lens,sun) {
    const {plane,rover,race,clock,dive} = flight;
    // The saved racer flag selects four-wheel handling for both everyday drives and timed laps.
    const carKind = earth && !race ? 'car' : 'racer';
    const kind = plane ? 'plane' : rover?.racer ? carKind : 'rover';
    const active = rover && flight.mode !== 'dive';
    vehicle = active ? modelFor(kind) : null;
    for (const [key,model] of models) model.object.visible = !!active && kind === key;
    if (race?.town !== course) {
      gates?.dispose();
      course = race?.town;
      gates = course && createCircuit(course,race.gates);
      if (gates) scene.add(gates.object);
    }
    gates?.update(race.next);
    byId('board-ship').hidden = !departurePad(flight);
    byId('garage').hidden = !active || !!dive || !!plane && !plane.dock;
    byId('fly').hidden = !plane || !plane.targets.spaceport || plane.dock === 'spaceport';
    if (!active) return;
    if (flight.mode === 'motorway' || flight.mode === 'journey') {
      byId('garage').hidden = true;
      const {journey} = flight;
      const road = journey ? journey.road ?? journey.hub : world.motorway;
      const trip = journey?.trip ?? flight.motorway;
      const driveHeight = deckHeight(road,trip);
      if (journey ? ['airport','shipyard'].includes(journey.target) && journey.index === journey.path.length-1 :
          trip.navigation?.target === 'airport' && trip.navigation.metres != null)
        parkedPlane(rover,clock.seconds,sun);
      const deck = chaseMotorway(camera,road,trip,lens);
      vehicle.update({...rover,seconds:clock.seconds,sun,driveHeight,tunnel:deck.structure === 'tunnel'});
      return vehicle.object.position;
    }
    const car = byId('car');
    car.textContent = !plane && rover.racer ? 'Rover' : carLabel;
    car.disabled = !!rover.airtime;
    byId('rover').hidden = !plane;
    byId('race').hidden = !!plane || !localCircuit(rover);
    byId('race').textContent = race ? 'Retry' : 'Race lap';
    byId('board-plane').hidden = !!plane || !terminal(rover);
    if (!dive && !plane && !race) parkedPlane(rover,clock.seconds,sun);
    const driveHeight = !plane ? parkingHeight(flight.motorway) : undefined;
    vehicle.update({...(plane ?? rover),seconds:clock.seconds,drilling:!!dive,sun,driveHeight},camera,lens);
    return vehicle.object.position;
  }

  function planePanel() {
    const {plane} = flight;
    const {assist,takeoff,dock,targets,lift} = plane;
    const goal = assist || (targets.spaceport && dock !== 'spaceport' ? 'spaceport' : 'airport');
    const label = goal === 'airport' ? 'Airport' : 'Spaceport';
    navigationPanel(plane,targets[goal],metres(lift),label+' ');
    byId('phase').textContent = dock ? (dock === 'airport' ? 'Airport' : 'Spaceport')
      : takeoff ? 'Takeoff' : assist ? 'Autopilot' : 'Plane';
    byId('steer').hidden = byId('column').hidden = false;
    byId('column').textContent = dock ? '+ or R to take off' : assist ? 'Auto landing · steer to cancel'
      : 'R/F rise or sink · B hover';
    byId('fly').textContent = assist === 'spaceport' ? 'Cancel' : 'Fly to port';
    byId('return').hidden = dock === 'airport';
    byId('return').textContent = assist === 'airport' ? 'Cancel' : 'Airport';
    byId('brake').hidden = !!dock || !!takeoff;
    byId('tip').textContent = 'W/S  Pitch  ·  A/D  Bank  ·  Q/E  Yaw  ·  +/−  Speed';
  }

  function roadPanel() {
    const {rover,race} = flight;
    const circuit = localCircuit(rover);
    if (!race) {
      if (!rover.airtime && !rover.returning && rover.racer && !rover.world.isLiquid(rover.up)) byId('phase').textContent = carLabel;
      if (circuit?.airport && world.climate.pressureKPa) {
        const {x,z} = circuit.airport;
        const {range} = navigation(rover,circuit.pose(x,z));
        byId('column').hidden = false;
        byId('column').textContent = 'Airport '+metres(range)+' · F to board';
      }
      return;
    }
    const {next,gates,seconds,best,record,assist} = race;
    const finished = next === gates.length;
    if (!finished) navigationPanel(rover,gates[next],seconds.toFixed(2)+' s','Gate '+(next+1)+'/'+gates.length+' ');
    else byId('trip').textContent = seconds.toFixed(2)+' s';
    byId('trip-label').textContent = 'Lap';
    byId('phase').textContent = finished ? (record ? 'New best' : 'Finished') : 'Time trial';
    byId('column').hidden = false;
    byId('column').textContent = (seconds ? '' : 'Hold ↑ · ')+(best ? 'Best '+best.toFixed(2)+' s' : 'Set a best time');
    byId('cruise').textContent = assist ? 'Assist on' : 'Manual';
    byId('cruise').setAttribute('aria-pressed',assist);
    byId('cruise').title = 'Toggle steering assistance (C)';
    byId('warp').hidden = byId('jump').hidden = byId('dive').hidden = true;
    byId('cruise').disabled = finished;
    byId('tip').textContent = 'C  Steering assist  ·  L  Retry';
  }

  function leavePad() {
    for (const model of models.values()) model.object.visible = false;
  }
  return {update,planePanel,roadPanel,leavePad,get vehicle() { return vehicle; }};
}
