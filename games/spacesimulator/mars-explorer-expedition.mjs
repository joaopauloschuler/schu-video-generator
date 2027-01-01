import { Vector3 } from 'three';
import { createFlight } from 'vidgen/planet-flight';
import { advance, MARS, onGlobe, latLon } from 'vidgen/planet-surface';
import { conditionsAt, solarSecondsAt } from 'vidgen/planet-environment';
import { deploy, drive, navigation, regulate, stop } from './mars-explorer-rover.mjs';
import {restoreDive, startDive, stepDive, stopDive} from './mars-explorer-dive.mjs';
import { aircraft, flyPlane, restorePlane, terminal } from './mars-explorer-aircraft.mjs';
import { atStop, driveMotorway, motorwayTrip, positionCar, readTrip, reserveKmh, setTraffic, useBattery, vergePose } from './mars-explorer-motorway.mjs';
import { driveJourney, journeyLane, readJourney, routeJourney, saveJourney, setJourneyRate,
  startJourney } from './mars-explorer-journey.mjs';
import { timeTrials } from './mars-explorer-race.mjs';

function readPose(pose) {
  const unit = a => Array.isArray(a) && a.length === 3 && a.every(Number.isFinite)
    && Math.abs(Math.hypot(...a)-1) < 1e-8;
  if (!unit(pose?.up) || !unit(pose.forward)) return null;
  if (Math.abs(new Vector3(...pose.up).dot(new Vector3(...pose.forward))) > 1e-8) return null;
  return advance(pose.up,pose.forward,0);
}

function readSite(world,{id,lat,lon}) {
  const site = world.sites.find(s => s.id === id);
  if (site) return site;
  // A player's development save can be missing even when their expedition survived.
  if ((id === 'pin' || id === 'town-'+lat+','+lon) && Number.isFinite(lat) &&
      Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180)
    return {id:'pin',lat,lon,heading:80,name:'Custom landing'};
}

function load(storage, key, world) {
  try {
    const save = JSON.parse(storage().getItem(key));
    const lander = readPose(save?.lander);
    if (!lander) return null;
    const site = readSite(world,save.site);
    if (!site) return null;
    if (save.rover === null) return {site,lander,clock:save.clock};
    const pose = readPose(save.rover);
    if (!pose) return null;
    const {travel, odometer} = save.rover;
    if (!Number.isFinite(travel) || !Number.isFinite(odometer) || Math.abs(travel) > odometer+.001
      || odometer < 0 || odometer > Number.MAX_SAFE_INTEGER) return null;
    const rover = {...deploy(lander,world), ...pose, travel, odometer, racer:save.rover.racer === true};
    if (typeof save.rover.protected === 'boolean') rover.protected = save.rover.protected;
    if (Number.isFinite(save.rover.stress) && save.rover.stress >= 0 && save.rover.stress <= 1) {
      rover.stress = save.rover.stress;
      rover.limited = rover.stress >= .4 && !!save.rover.limited;
    }
    const dive = save.dive && restoreDive(rover,save.dive,readPose(save.dive));
    const plane = !dive && save.plane && restorePlane(world,save.plane,readPose(save.plane));
    return {site,lander,rover,dive,plane,race:save.race,motorway:save.motorway,roadTime:save.roadTime,
      journey:save.journey,clock:save.clock};
  } catch {
    return null;
  }
}

/** Flight and ground controls share one active expedition. The lander stays at its actual touchdown pose. */
export function createExpedition(storage = () => localStorage, world = MARS, {arrival = false,resume} = {}) {
  const key = `schu.${world.id}-explorer.expedition.v1`;
  const clockKey = `schu.${world.id}-explorer.clock.v1`;
  const road = world.motorway;
  const tripKey = road && `schu.${world.id}-explorer.motorway.${road.id}.v1`;
  const journeyKey = `schu.${world.id}-explorer.journey.v1`;
  let motorway, journey, suspended;
  const onRoad = () => motorway && !motorway.free;
  const guided = () => onRoad() || journey && !journey.free;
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
  function restoreClock(data) {
    if (!data || ![data.seconds,data.solarSeconds,data.rate].every(Number.isFinite) ||
        data.seconds < 0 || ![0,1,(world.climate.solarDaySeconds ?? 86400)/120].includes(data.rate)) return false;
    Object.assign(clock,{seconds:data.seconds,solarSeconds:data.solarSeconds,rate:data.rate});
    return true;
  }
  setHour(9);
  if (save) restoreClock(save.clock);
  else {
    try {
      const data = JSON.parse(storage().getItem(clockKey));
      if (restoreClock(data) && resume === 'orbit' && data.site) flight.site = readSite(world,data.site) ?? flight.site;
    } catch { /* Keep the local morning when no clock is available. */ }
  }

  function checkpoint() {
    if (landing) return persist();
    try {
      storage().setItem(clockKey,JSON.stringify({...clock,site:flight.site}));
      return true;
    } catch { return false; }
  }

  function persist() {
    elapsed = 0;
    if (previousSite) return false;
    try {
      if (!landing) storage().removeItem(key);
      else {
        const {up,forward} = landing;
        const pose = rover ? {up: rover.up, forward: rover.forward, travel: rover.travel, odometer: rover.odometer, racer:rover.racer,
          protected:rover.protected,stress:rover.stress,limited:rover.limited} : null;
        const sub = dive ? {up:dive.up, forward:dive.forward, drilled:dive.drilled, depth:dive.depth} : null;
        const lap = race ? {id:race.town.site.id,next:race.next,seconds:race.seconds,assist:race.assist} : null;
        const craft = plane ? {id:plane.town.site.id,up:plane.up,forward:plane.forward,
          lift:plane.lift,speed:plane.speed,dock:plane.dock,takeoff:plane.takeoff,assist:plane.assist} : null;
        const trip = motorway && {...motorway,speed:onRoad() ? rover.speed : 0,cruise:rover.cruise};
        storage().setItem(journey ? journeyKey : motorway ? tripKey : key,JSON.stringify({site:flight.site,lander:{up,forward},
          journey:journey ? saveJourney(journey,rover) : undefined,clock,
          rover:pose,dive:sub,plane:craft,race:lap,motorway:trip,
          roadTime:motorway ? clock.solarSeconds : undefined}));
      }
      return true;
    } catch {
      return false;
    }
  }

  function savedTrip() {
    if (!road) return;
    const state = load(storage,tripKey,world);
    const trip = readTrip(road,state?.motorway);
    if (trip && state.rover) return {...state,motorway:trip};
  }

  // A road trip gets its own support lander near the departure terminal. Keep the
  // original expedition intact, even when storage is denied or an arrival is pending.
  function startMotorway(s = road?.showcase,direction = 1,resume = false,traffic,restoring = false) {
    if (journey || !road || !['orbit','landed'].includes(flight.mode)) return false;
    const state = resume && savedTrip();
    if (restoring && !state) return false;
    const trip = state ? state.motorway : motorwayTrip(road,s,direction);
    if (!trip) return false;
    if (traffic !== undefined) setTraffic(road,trip,traffic);
    const pad = state?.lander ?? road.sample(direction > 0 ? 120 : road.length-120,direction*38);
    beginDrive(trip,state,pad,road.name);
    motorway = trip;
    if (!trip.free) {
      rover.cruise = trip.cruise ?? true;
      rover.speed = trip.speed ?? (s === road.showcase ? Math.min(trip.cruiseKmh,road.profile(s).limit)/3.6 : 0);
      positionCar(road,trip,rover);
    }
    if (!restoreClock(state?.clock)) {
      if (Number.isFinite(state?.roadTime)) clock.solarSeconds = state.roadTime;
      else setHour(10);
    }
    if (!restoring) persist();
    return true;
  }

  function beginDrive(trip,state,pad,name) {
    if (!suspended && rover && elapsed > 0) persist();
    suspended ??= {flight,landing,rover,dive,plane,race,previousSite,clock:{...clock}};
    previousSite = null;
    const [lat,lon] = latLon(pad.up);
    flight = createFlight({id:'pin',name,lat,lon},world);
    flight.restoreTouchdown(pad);
    landing = flight.sample();
    rover = state?.rover ?? deploy(pad,world);
    dive = trip.free ? state.dive : null;
    plane = trip.free ? state.plane : null;
    race = trip.free && !dive && !plane ? trials.restore(rover,state.race) : null;
    clock.rate = 0;
  }

  function savedJourney() {
    if (!world.network) return;
    const state = load(storage,journeyKey,world);
    if (!state?.rover || !state.clock) return;
    const {seconds,solarSeconds,rate} = state.clock;
    if (![seconds,solarSeconds,rate].every(Number.isFinite) || seconds < 0 ||
        ![0,1,(world.climate.solarDaySeconds ?? 86400)/120].includes(rate)) return;
    const saved = readJourney(world.network,state.journey);
    if (saved) return {...state,journey:saved,clock:{seconds,solarSeconds,rate}};
  }

  function beginJourney(options,resume = false,restoring = false) {
    if (motorway || !world.network || options === null || !['orbit','landed'].includes(flight.mode)) return false;
    const state = resume && savedJourney();
    const j = resume ? state?.journey : startJourney(world.network,options);
    if (!j) return false;
    const start = j.legs[0].hub;
    beginDrive(j,state,state?.lander ?? start.town.pose(0,0),start.node.name);
    journey = j;
    if (!j.free) {
      rover.speed = j.trip.speed ?? 0;
      rover.cruise = j.trip.cruise ?? true;
      positionCar(j.road ?? j.hub,j.trip,rover);
    }
    if (state) Object.assign(clock,state.clock);
    else setHour(10);
    if (!restoring) persist();
    return true;
  }

  function rejoinJourney() {
    if (!journey?.free || plane || dive || rover.airtime) return false;
    race = null;
    journey.free = false;
    positionCar(journey.hub,journey.trip,rover);
    persist();
    return true;
  }

  function charge(trip) {
    setHour(weather().hour+.75*(1-trip.battery));
    trip.battery = 1;
  }

  function serviceBreak(action) {
    if (!onRoad() || !atStop(road,motorway) || motorway.navigation.target !== 'service') return false;
    const nav = motorway.navigation;
    const {stop} = road.junctions.find(j => j.stop.s === nav.station);
    if (action === 'charge' && stop.charge && motorway.battery < 1) {
      // A full charge takes 45 local minutes. Skip the wait in real time.
      charge(motorway);
    } else if (action === 'cafe' && stop.cafe) {
      nav.cafe = !nav.cafe;
      if (nav.cafe) {
        const minutes = Math.round(weather().hour*60);
        setHour(minutes >= 8*60 && minutes < 18.5*60 ? 18.5 : 8);
      }
    } else return false;
    persist();
    return true;
  }

  function leaveDrive() {
    if (!suspended) return;
    persist();
    ({flight,landing,rover,dive,plane,race,previousSite} = suspended);
    Object.assign(clock,suspended.clock);
    motorway = journey = suspended = undefined;
    checkpoint();
  }

  function freeDrive(pose) {
    if (journey?.arrived && !journey.free) {
      journey.free = true;
      persist();
      return;
    }
    if (!onRoad()) return;
    if (motorway.navigation?.metres != null && !atStop(road,motorway)) return;
    if (!pose) {
      if (rover.speed) return;
      pose = vergePose(road,motorway);
      if (!pose) return;
      stop(rover);
    }
    Object.assign(rover,{up:pose.up,forward:pose.forward});
    if (motorway.navigation) delete motorway.navigation.cafe;
    motorway.free = true;
    persist();
  }

  function rejoinMotorway(s = motorway?.s,direction = motorway?.direction) {
    if (!motorway?.free || plane || dive || rover.airtime) return;
    const trip = motorway.navigation && s === motorway.s && direction === motorway.direction ?
      {...motorway,free:false} : motorwayTrip(road,s,direction);
    if (!trip) return;
    race = null;
    trip.cruiseKmh = motorway.cruiseKmh;
    trip.battery = motorway.battery;
    if (!motorway.traffic) trip.traffic = false;
    motorway = trip;
    stop(rover);
    positionCar(road,motorway,rover);
    persist();
  }

  function step(dt, stick) {
    clock.seconds += dt;
    clock.solarSeconds += dt*clock.rate;
    if (journey && !journey.free) {
      if (journey.arrived) return false;
      driveJourney(journey,rover,dt,stick,charge);
      elapsed += dt;
      if (elapsed >= 1 || journey.arrived) persist();
      return true;
    }
    if (onRoad()) {
      const parked = atStop(road,motorway);
      driveMotorway(road,motorway,rover,dt,stick);
      elapsed += dt;
      if (elapsed >= 1 || !parked && atStop(road,motorway)) persist();
      return true;
    }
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
      const start = rover.odometer;
      const drivingCar = rover.racer && (motorway ?? journey?.trip);
      drive(rover,landing,dt,stick,drivingCar && !drivingCar.battery ? reserveKmh/3.6 : Infinity);
      if (drivingCar) useBattery(drivingCar,rover.odometer-start,rover.speed);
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

  if (resume === 'journey') beginJourney(undefined,true,true);
  if (resume === 'motorway') startMotorway(undefined,1,true,undefined,true);
  return {
    clock, setHour, weather, checkpoint,
    get motorway() { return motorway; },
    get savedMotorway() { return savedTrip()?.motorway; },
    startMotorway, leaveMotorway:leaveDrive, freeDrive, rejoinMotorway, serviceBreak,
    get journey() { return journey; },
    get savedJourney() { return savedJourney()?.journey; },
    startJourney:options => beginJourney(options),
    resumeJourney:() => beginJourney(undefined,true),
    leaveJourney:leaveDrive, rejoinJourney,
    routeJourney(to,target,via) {
      if (!routeJourney(journey,rover,to,target,via)) return false;
      persist();
      return true;
    },
    setJourneyRate:rate => setJourneyRate(journey,rover,rate),
    setJourneyTraffic(enabled) {
      if (!journey || typeof enabled !== 'boolean') return false;
      journey.trafficEnabled = enabled;
      if (!journey.arrived) setJourneyRate(journey,rover,journey.rate);
      return true;
    },
    journeyLane:lane => journeyLane(journey,rover,lane),
    get mode() {
      if (journey && !journey.free) return 'journey';
      if (onRoad()) return 'motorway';
      if (dive) return dive.drilled < dive.ice ? 'drill' : 'dive';
      if (plane) return 'plane';
      if (rover?.racer) return 'racer';
      return rover ? 'rover' : flight.mode;
    },
    get plane() { return plane; },
    get race() { return race; },
    startRace() {
      if (dive || plane || guided()) return;
      const trial = trials.start(rover);
      if (!trial) return;
      race = trial;
      persist();
    },
    boardPlane() {
      if (dive || plane || guided() && !(journey?.arrived || atStop(road,motorway))) return;
      const station = terminal(rover);
      if (!station) return;
      if (onRoad()) motorway.free = true;
      if (journey) journey.free = true;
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
      if (guided() || !rover || dive || rover.airtime || plane && !plane.dock) return;
      if (plane) Object.assign(rover,{up:plane.up,forward:plane.forward});
      stop(rover);
      plane = race = null;
      rover.racer = vehicle === 'racer';
      persist();
    },
    get dive() { return dive; },
    submersible(action) {
      if (guided() || !rover || plane || race) return;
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
      if (suspended || dive || plane || !rover || !navigation(rover,landing).canBoard) return;
      race = rover = null;
      persist();
    },
    returnHome() {
      if (guided() || dive || plane || !rover || rover.airtime) return;
      race = null;
      stop(rover);
      rover.returning = true;
    },
    restart() {
      if (suspended) return leaveDrive();
      race = plane = dive = rover = landing = null;
      flight = createFlight(undefined, world);
      clock.rate = 0;
      setHour(9);
      persist();
    },
  };
}
