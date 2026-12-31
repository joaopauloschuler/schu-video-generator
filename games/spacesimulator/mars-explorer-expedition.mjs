import { Vector3 } from 'three';
import { createFlight } from 'vidgen/planet-flight';
import { advance, MARS, onGlobe } from 'vidgen/planet-surface';
import { conditionsAt, solarSecondsAt } from 'vidgen/planet-environment';
import { deploy, drive, navigation, regulate, stop } from './mars-explorer-rover.mjs';
import {restoreDive, startDive, stepDive, stopDive} from './mars-explorer-dive.mjs';
import { aircraft, flyPlane, restorePlane, terminal } from './mars-explorer-aircraft.mjs';
import { timeTrials } from './mars-explorer-race.mjs';

function readPose(pose) {
  const unit = a => Array.isArray(a) && a.length === 3 && a.every(Number.isFinite)
    && Math.abs(Math.hypot(...a)-1) < 1e-8;
  if (!unit(pose?.up) || !unit(pose.forward)) return null;
  if (Math.abs(new Vector3(...pose.up).dot(new Vector3(...pose.forward))) > 1e-8) return null;
  return advance(pose.up,pose.forward,0);
}

function load(storage, key, world) {
  try {
    const save = JSON.parse(storage().getItem(key));
    const lander = readPose(save?.lander);
    if (!lander) return null;
    const {id, lat, lon} = save.site;
    let site = world.sites.find(s => s.id === id);
    // A player's development save can be missing even when their expedition survived.
    if (!site && (id === 'pin' || id === 'town-'+lat+','+lon) && Number.isFinite(lat) &&
      Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180)
      site = {id:'pin', lat, lon, heading:80, name:'Custom landing'};
    if (!site) return null;
    if (save.rover === null) return {site,lander};
    const pose = readPose(save.rover);
    if (!pose) return null;
    const {travel, odometer} = save.rover;
    if (!Number.isFinite(travel) || !Number.isFinite(odometer) || Math.abs(travel) > odometer+.001
      || odometer < 0 || odometer > Number.MAX_SAFE_INTEGER) return null;
    const rover = {...deploy(lander,world), ...pose, travel, odometer, racer:save.rover.racer === true};
    const dive = save.dive && restoreDive(rover,save.dive,readPose(save.dive));
    const plane = !dive && save.plane && restorePlane(world,save.plane,readPose(save.plane));
    return {site,lander,rover,dive,plane,race:save.race};
  } catch {
    return null;
  }
}

/** Flight and ground controls share one active expedition. The lander stays at its actual touchdown pose. */
export function createExpedition(storage = () => localStorage, world = MARS, {arrival = false} = {}) {
  const key = `schu.${world.id}-explorer.expedition.v1`;
  const stored = load(storage, key, world);
  const save = arrival ? null : stored;
  let previousSite = arrival && stored?.site;
  let flight = createFlight(save?.site, world), rover = save?.rover, landing, elapsed = 0;
  const trials = timeTrials(storage,world);
  let dive = save?.dive, plane = save?.plane;
  let race = dive || plane ? null : trials.restore(rover,save?.race);
  if (save) {
    flight.restoreTouchdown(save.lander);
    landing = flight.sample();
  }
  const clock = {seconds: 0, solarSeconds: 0, rate: 0};
  const location = () => dive?.up ?? plane?.up ?? rover?.up ?? landing?.up ?? onGlobe(flight.site.lat,flight.site.lon);
  function setHour(hour) {
    clock.solarSeconds = solarSecondsAt(world,location(),hour);
  }
  const weather = () => conditionsAt(world,location(),clock.seconds,clock.solarSeconds);
  setHour(9);

  function persist() {
    elapsed = 0;
    if (previousSite) return false;
    try {
      if (!landing) storage().removeItem(key);
      else {
        const {up,forward} = landing;
        const pose = rover ? {up: rover.up, forward: rover.forward, travel: rover.travel, odometer: rover.odometer, racer:rover.racer} : null;
        const sub = dive ? {up:dive.up, forward:dive.forward, drilled:dive.drilled, depth:dive.depth} : null;
        const lap = race ? {id:race.town.site.id,next:race.next,seconds:race.seconds,assist:race.assist} : null;
        const craft = plane ? {id:plane.town.site.id,up:plane.up,forward:plane.forward,
          lift:plane.lift,speed:plane.speed,dock:plane.dock,takeoff:plane.takeoff,assist:plane.assist} : null;
        storage().setItem(key,JSON.stringify({site: flight.site, lander: {up,forward}, rover: pose, dive:sub,
          plane:craft,race:lap}));
      }
      return true;
    } catch {
      return false;
    }
  }

  function step(dt, stick) {
    clock.seconds += dt;
    clock.solarSeconds += dt*clock.rate;
    if (plane) {
      const dock = plane.dock;
      flyPlane(plane,dt,stick);
      elapsed += dt;
      if (dock !== plane.dock || elapsed >= 1 && !plane.dock) persist();
      return dock !== plane.dock || !plane.dock;
    }
    if (dive) {
      const drilling = dive.drilled < dive.ice;
      if (stepDive(dive,rover,landing,dt,stick)) dive = null;
      elapsed += dt;
      if (!dive || elapsed >= 1 || drilling && dive.drilled === dive.ice) persist();
      return true;
    }
    if (rover) {
      const stress = rover.stress;
      if (world.climate.thermal) regulate(rover, weather(), dt);
      if (race && race.next < race.gates.length) {
        trials.step(race,rover,landing,dt,stick);
        elapsed += dt;
        if (elapsed >= 1 || race.next === race.gates.length) persist();
        return true;
      }
      const moving = rover.speed || rover.steer || rover.cruise || rover.returning || rover.airtime;
      if (!moving && !stick?.forward && !stick?.right) return stress !== rover.stress;
      drive(rover,landing,dt,stick);
      if (race && navigation(rover,race.gates.at(-1)).range > 50) race = null;
      elapsed += dt;
      if (elapsed >= 1 || !rover.airtime && !rover.speed && !rover.steer) persist();
      return true;
    }
    flight.step(dt,stick);
    if (!landing && flight.mode === 'landed') {
      landing = flight.sample();
      previousSite = null;
      persist();
    }
    return false;
  }

  return {
    clock, setHour, weather,
    get mode() {
      if (dive) return dive.drilled < dive.ice ? 'drill' : 'dive';
      if (plane) return 'plane';
      if (rover?.racer) return 'racer';
      return rover ? 'rover' : flight.mode;
    },
    get plane() { return plane; },
    get race() { return race; },
    startRace() {
      if (dive || plane) return;
      const trial = trials.start(rover);
      if (!trial) return;
      race = trial;
      persist();
    },
    boardPlane() {
      if (dive || plane) return;
      const station = terminal(rover);
      if (!station) return;
      stop(rover);
      race = null;
      plane = aircraft(world,station.town,station.dock);
      persist();
    },
    flyTo(dock) {
      if (!plane || !['airport','spaceport'].includes(dock) || !plane.targets[dock] || plane.dock === dock) return;
      plane.assist = plane.assist === dock ? null : dock;
      persist();
    },
    drive(vehicle) {
      if (!rover || dive || rover.airtime || plane && !plane.dock) return;
      if (plane) Object.assign(rover,{up:plane.up,forward:plane.forward});
      stop(rover);
      plane = race = null;
      rover.racer = vehicle === 'racer';
      persist();
    },
    get dive() { return dive; },
    submersible(action) {
      if (!rover || plane || race) return;
      if (!dive) {
        if (action !== 'deploy') return;
        dive = startDive(rover);
        if (!dive) return;
        stop(rover);
      } else if (dive.drilled < dive.ice) {
        dive = null;
      } else {
        stopDive(dive);
        if (action === 'recover' || action === 'floor') dive.assist = action;
      }
      persist();
    },
    get site() { return flight.site; },
    set site(site) {
      const hour = weather().hour;
      flight.site = site;
      if (!clock.rate) setHour(hour);
    },
    get elapsed() { return flight.elapsed; },
    get rover() { return rover; },
    sample: seconds => landing ?? flight.sample(seconds),
    get previousSite() { return previousSite; },
    descend(rotation, radius, replace = false) {
      if (!previousSite || replace) flight.descend(rotation,radius);
    },
    launch(radius) {
      if (!landing || rover) return;
      flight.launch(radius);
      landing = null;
      persist();
    },
    step, persist,
    deploy() {
      if (!landing || rover) return;
      rover = deploy(landing,world);
      persist();
    },
    board() {
      if (dive || plane || !rover || !navigation(rover,landing).canBoard) return;
      race = rover = null;
      persist();
    },
    returnHome() {
      if (dive || plane || !rover || rover.airtime) return;
      race = null;
      stop(rover);
      rover.returning = true;
    },
    restart() {
      race = plane = dive = rover = landing = null;
      flight = createFlight(undefined, world);
      clock.rate = 0;
      setHour(9);
      persist();
    },
  };
}
