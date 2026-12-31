import { Vector3 } from 'three';
import { createFlight } from 'vidgen/planet-flight';
import { advance, MARS, onGlobe } from 'vidgen/planet-surface';
import { conditionsAt, solarSecondsAt } from 'vidgen/planet-environment';
import { deploy, drive, navigation, regulate, stop } from './mars-explorer-rover.mjs';
import {restoreDive, startDive, stepDive, stopDive} from './mars-explorer-dive.mjs';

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
    const rover = {...deploy(lander,world), ...pose, travel, odometer};
    const dive = save.dive && restoreDive(rover,save.dive,readPose(save.dive));
    return {site,lander,rover,dive};
  } catch {
    return null;
  }
}

/** Flight and ground controls share one active expedition. The lander stays at its actual touchdown pose. */
export function createExpedition(storage = () => localStorage, world = MARS) {
  const key = `schu.${world.id}-explorer.expedition.v1`;
  const save = load(storage, key, world);
  let flight = createFlight(save?.site, world), rover = save?.rover, landing, elapsed = 0;
  let dive = save?.dive;
  if (save) {
    flight.restoreTouchdown(save.lander);
    landing = flight.sample();
  }
  const clock = {seconds: 0, solarSeconds: 0, rate: 0};
  const location = () => dive?.up ?? rover?.up ?? landing?.up ?? onGlobe(flight.site.lat,flight.site.lon);
  function setHour(hour) {
    clock.solarSeconds = solarSecondsAt(world,location(),hour);
  }
  const weather = () => conditionsAt(world,location(),clock.seconds,clock.solarSeconds);
  setHour(9);

  function persist() {
    elapsed = 0;
    try {
      if (!landing) storage().removeItem(key);
      else {
        const {up,forward} = landing;
        const pose = rover ? {up: rover.up, forward: rover.forward, travel: rover.travel, odometer: rover.odometer} : null;
        const sub = dive ? {up:dive.up, forward:dive.forward, drilled:dive.drilled, depth:dive.depth} : null;
        storage().setItem(key,JSON.stringify({site: flight.site, lander: {up,forward}, rover: pose, dive:sub}));
      }
      return true;
    } catch {
      return false;
    }
  }

  function step(dt, stick) {
    clock.seconds += dt;
    clock.solarSeconds += dt*clock.rate;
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
      const moving = rover.speed || rover.steer || rover.cruise || rover.returning || rover.airtime;
      if (!moving && !stick?.forward && !stick?.right) return stress !== rover.stress;
      drive(rover,landing,dt,stick);
      elapsed += dt;
      if (elapsed >= 1 || !rover.airtime && !rover.speed && !rover.steer) persist();
      return true;
    }
    flight.step(dt,stick);
    if (!landing && flight.mode === 'landed') {
      landing = flight.sample();
      persist();
    }
    return false;
  }

  return {
    clock, setHour, weather,
    get mode() {
      if (dive) return dive.drilled < dive.ice ? 'drill' : 'dive';
      return rover ? 'rover' : flight.mode;
    },
    get dive() { return dive; },
    submersible(action) {
      if (!rover) return;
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
    descend: (...args) => flight.descend(...args),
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
      if (dive || !rover || !navigation(rover,landing).canBoard) return;
      rover = null;
      persist();
    },
    returnHome() {
      if (dive || !rover || rover.airtime) return;
      stop(rover);
      rover.returning = true;
    },
    restart() {
      dive = rover = landing = null;
      flight = createFlight(undefined, world);
      clock.rate = 0;
      setHour(9);
      persist();
    },
  };
}
