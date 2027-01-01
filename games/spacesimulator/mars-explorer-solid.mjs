import * as THREE from 'three';
import { createPlanetMotion } from 'vidgen/planet-motion';
import { motionSetting } from './motion-setting.mjs';
import { clamp, smoothstep } from 'vidgen/music-time';
import { surfacePoint } from 'vidgen/planet-engine';
import { latLon, onGlobe } from 'vidgen/planet-surface';
import {
  createLander, orbitFrame, pickSite, DESCENT_SECONDS, ASCENT_SECONDS,
} from 'vidgen/planet-flight';
import { createPlanetView } from 'vidgen/planet-network-view';
import { motorwayPanel } from './mars-explorer-motorway-view.mjs';
import { createOcean } from 'vidgen/planet-ocean';
import { MIN_WATER, waterColumn } from './mars-explorer-dive.mjs';
import { transport } from './mars-explorer-transport.mjs';
import { visit } from './mars-explorer-entry.mjs';
import { locationText, metres, orbitLayout, placePin, targetPanel } from './mars-explorer-targeting.mjs';
import { createExpedition } from './mars-explorer-expedition.mjs';
import { headingDegrees, jump, navigation, RATES, stop } from './mars-explorer-rover.mjs';
import { solarState } from 'vidgen/planet-environment';
import { environmentPanel } from './mars-explorer-environment.mjs';
import { createSettlements } from './mars-explorer-settlements.mjs';
import { townPanel } from './mars-explorer-towns.mjs';
import { transfers } from './mars-explorer-transfer.mjs';
import { controls } from './mars-explorer-controls.mjs';

const byId = id => document.getElementById(id);
const canvas = byId('vista'), targeting = byId('targeting'), pin = byId('pin');
const paused = byId('paused'), coordinates = byId('coordinates');
const url = new URL(location.href);
const {base,storage,arrival,shared,orbit:inOrbit,road:routeId,resume} = visit;
export const settlements = createSettlements(base,storage);
export const world = settlements.world;
const road = world.motorway;
const picker = byId('world');

const renderer = new THREE.WebGLRenderer({canvas, antialias: true, logarithmicDepthBuffer: true});
const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(49, 1, .04, 32*world.radius);
const motion = createPlanetMotion(renderer), blur = motionSetting();
const planet = createPlanetView(renderer, world), lander = createLander(world);
scene.add(planet.object, lander.object);

export const flight = createExpedition(storage,world,{arrival:inOrbit,resume});
const quickDrive = road && routeId === road.id;
const worldRoads = world.network && (routeId === 'world' || routeId === 'shipyard' && world.shipyard);
if (!quickDrive && !worldRoads && url.searchParams.has('motorway')) {
  url.searchParams.delete('motorway');
  history.replaceState(null,'',url);
}
if (shared) flight.site = shared;
const fleet = transport(scene,world,flight,{navigationPanel,metres,roverKey});
let ocean, rate = 1, restarting = false;
const orbit = {lat: flight.site.lat, lon: flight.site.lon, zoom: 1};
const view = {yaw: 0, pitch: 0, zoom: 1};
const layout = {};
let blurred, lastRace, target, dirty = true, pending = true, regraded = false, lastTime, lastMode;

const guided = () => flight.mode === 'motorway' || flight.mode === 'journey';
const dashboard = (road || world.network) && motorwayPanel(road,flight,{
  world,storage,
  release:() => input.release(),
  boardShip:() => travel.boardShip(),
  focus() {
    lastTime = null;
    canvas.focus();
  },
  refresh() {
    lastMode = null;
    dirty = true;
    input.release();
    centerView();
    canvas.focus();
  },
});

const environment = environmentPanel(world,flight,focus => {
  dirty = true;
  if (focus) canvas.focus();
}, sunset => {
  if (!flight.rover && flight.mode !== 'landed') return;
  const heading = THREE.MathUtils.degToRad(headingDegrees(flight.plane ?? flight.rover ?? flight.sample()));
  const dawn = world.climate.rotationSeconds < 0 ? -Math.PI/2 : Math.PI/2;
  view.yaw = heading - (sunset ? -dawn : dawn) + (flight.rover ? 0 : .12);
  view.pitch = sunset ? -.2 : -.08;
});

const choose = targetPanel(base,flight,{
  starter: settlements.starter,
  release() { input.release(); },
  change(site) {
    target = site;
    const elevation = Math.round(world.height(onGlobe(site.lat,site.lon)));
    byId('elevation').textContent = 'Elevation  '+elevation.toLocaleString('en-US')+' m · '+world.gravity.toFixed(2)+' m/s²';
    dirty = true;
  },
});
const towns = townPanel(settlements,flight,{
  choose,locationText,
  open() { input.release(); },
  close() {
    lastTime = null;
    dirty = true;
    canvas.focus();
  },
  rebuild() {
    regraded = true;
    flight.persist();
    dirty = true;
  },
});

function resize() {
  Object.assign(layout, orbitLayout(renderer,camera));
  if (world.rings) layout.radius = Math.min(layout.width*.435/world.rings.outer,layout.height*.37);
  dirty = true;
}
function orbitRadius() {
  return world.radius * Math.hypot(1, layout.focal/(layout.radius*orbit.zoom));
}
function centerView() {
  Object.assign(view, {yaw: 0, pitch: 0, zoom: 1});
  if (flight.mode === 'orbit') {
    target = flight.site;
    orbit.zoom = 1;
  }
  dirty = true;
}
const replace = byId('replace-save');
byId('keep-save').onclick = () => replace.close();
byId('new-landing').onclick = () => {
  replace.close();
  action(true);
};
function action(confirmed = false) {
  if (flight.mode === 'orbit') {
    if (flight.previousSite && confirmed !== true) {
      input.release();
      byId('prior-site').textContent = flight.previousSite.name;
      replace.showModal();
      return;
    }
    flight.descend(orbitFrame(orbit.lat, orbit.lon), orbitRadius(),confirmed);
    centerView();
  } else if (flight.rover) {
    if (flight.plane) {
      flight.plane.assist = null;
      if (!flight.plane.takeoff) flight.plane.speed = 0;
    } else if (flight.dive) flight.submersible('stop');
    else stop(flight.rover);
    input.release();
    flight.persist();
    dirty = true;
  } else if (flight.mode === 'landed') flight.launch(orbitRadius());
  canvas.focus();
}
byId('descend').onclick = byId('launch').onclick = () => action();
function roverKey(code) {
  const rover = flight.rover;
  if (guided()) {
    dashboard.press(code);
    return;
  }
  if (flight.dive) {
    if (code === 'KeyF' && flight.mode === 'dive') flight.submersible('floor');
    else if (code === 'KeyV' || code === 'KeyR') flight.submersible('recover');
    else return;
  } else if (flight.plane) {
    if (code === 'KeyO') flight.flyTo('spaceport');
    else if (code === 'KeyL') flight.flyTo('airport');
    else if (code === 'KeyG' || code === 'KeyV') flight.drive(code === 'KeyG' ? 'racer' : 'rover');
    else return;
  } else if (code === 'KeyG' && rover) {
    flight.drive(rover.racer ? 'rover' : 'racer');
  } else if (code === 'KeyL' && rover) {
    flight.startRace();
  } else if (code === 'KeyF' && rover) {
    flight.boardPlane();
  } else if (flight.race && code === 'KeyC') {
    flight.race.assist = !flight.race.assist;
    flight.persist();
  } else if (flight.race && code !== 'KeyR') return;
  else if (code === 'KeyV' && rover) {
    flight.submersible('deploy');
  } else if (code === 'KeyJ' && rover) {
    jump(rover);
  } else if (code === 'KeyR' && !rover?.airtime && (rover || flight.mode === 'landed')) {
    if (flight.journey?.free) flight.rejoinJourney();
    else if (flight.motorway?.free) flight.rejoinMotorway();
    else if (!rover) flight.deploy();
    else if (navigation(rover,flight.sample()).canBoard) flight.board();
    else if (rover.returning) stop(rover);
    else flight.returnHome();
  } else if (code === 'KeyC' && rover) {
    input.releasePedals();
    if (rover.cruise || rover.returning) stop(rover);
    else rover.cruise = true;
  } else if (code === 'KeyT' && rover && !rover.returning && !rover.airtime) {
    rover.rate = RATES[(RATES.indexOf(rover.rate)+1)%RATES.length];
  } else return;
  if (!['KeyT','KeyJ','KeyC'].includes(code)) input.release();
  dirty = true;
  canvas.focus();
}
byId('floor').onclick = () => roverKey('KeyF');
byId('dive').onclick = () => roverKey('KeyV');
byId('brake').onclick = action;
byId('jump').onclick = () => roverKey('KeyJ');
byId('deploy').onclick = byId('return').onclick = () => roverKey(flight.plane ? 'KeyL' : 'KeyR');
byId('cruise').onclick = () => roverKey('KeyC');
byId('warp').onclick = () => roverKey('KeyT');

function pause() {
  input.release();
  if (guided()) return dashboard.open();
  if (paused.open) {
    paused.close();
    lastTime = null;
    canvas.focus();
  } else {
    const surface = flight.rover || flight.mode === 'landed';
    byId('restart').hidden = byId('save-status').hidden = !surface;
    if (surface) {
      restarting = false;
      byId('restart').textContent = flight.motorway || flight.journey ? 'Return to Planet Explorer' : 'Start fresh in orbit';
      byId('save-status').textContent = flight.persist() ?
        'Expedition saved on this device.' : 'Local storage unavailable. Keep this tab open to continue.';
    }
    paused.showModal();
  }
}
byId('restart').onclick = () => {
  if (flight.motorway || flight.journey) {
    dashboard.leave();
    paused.close();
    lastTime = null;
    return;
  }
  if (!restarting) {
    restarting = true;
    byId('restart').textContent = 'Discard expedition and restart';
    return;
  }
  flight.restart();
  choose(flight.site);
  Object.assign(orbit,{lat: flight.site.lat, lon: flight.site.lon, zoom: 1});
  centerView();
  pause();
};
document.addEventListener('visibilitychange', () => {
  if (document.hidden && !visit.stopped && !dashboard?.paused && !travel.busy && !paused.open && !coordinates.open && !byId('towns').open && flight.mode !== 'orbit') pause();
});
const input = controls(canvas, {
  boardShip: () => travel.boardShip(),
  roadKey(code) {
    if (!guided()) return false;
    dashboard.press(code);
    return true;
  },
  flight, action, pause, roverKey, home: centerView,
  zoom(amount) {
    if (flight.mode === 'orbit') orbit.zoom = clamp(orbit.zoom*amount,.72,3.7);
    else if (guided()) view.zoom = clamp(view.zoom*amount,.82,1.17);
    else view.zoom = clamp(view.zoom*amount,.48,1.72);
    dirty = true;
  },
  rotate(dx,dy) {
    if (flight.mode === 'orbit') {
      target = null;
      const scale = 53/(layout.radius*orbit.zoom);
      orbit.lat = clamp(orbit.lat+dy*scale, -90,90);
      orbit.lon -= dx*scale;
    } else if (guided()) {
      view.yaw = clamp(view.yaw-.002*dx,-.4,.4);
      view.pitch = clamp(view.pitch+.003*dy,-.29,.4);
    } else if (flight.rover && flight.rover.rate > 1) {
      return;
    } else {
      view.yaw -= .007*dx;
      view.pitch = clamp(view.pitch+.005*dy,-.48,1.26);
    }
    dirty = true;
  },
  pin(x,y) {
    if (flight.mode !== 'orbit') return;
    const site = pickSite(camera, {x: x*2/innerWidth-1, y: 1-y*2/innerHeight}, world);
    if (site) choose(site);
  },
});

export const travel = transfers(world,flight,visit,{
  renderer, release:input.release, canSave:() => settlements.saved,
  drawGlobe(lens,time,settle) {
    lander.object.visible = false;
    fleet.leavePad();
    const {seconds,solarSeconds} = flight.clock;
    planet.update(lens,{seconds:seconds+time,solarSeconds,settle});
    renderer.render(scene,lens);
    return scene;
  },
  finish() { dirty = true; lastTime = null; },
});

function drawOrbit(dt) {
  if (target) {
    const dLat = target.lat-orbit.lat;
    const dLon = THREE.MathUtils.euclideanModulo(target.lon-orbit.lon+180,360)-180;
    const move = 1-Math.exp(-6*dt);
    orbit.lat += move*dLat;
    orbit.lon += move*dLon;
    if (Math.hypot(dLat,dLon) < .01) {
      Object.assign(orbit,{lat: target.lat, lon: target.lon});
      target = null;
    }
  }
  camera.quaternion.copy(orbitFrame(orbit.lat, orbit.lon));
  camera.position.set(0,0,orbitRadius()).applyQuaternion(camera.quaternion);
  camera.updateMatrixWorld();
  const at = onGlobe(flight.site.lat, flight.site.lon);
  placePin(camera,surfacePoint(at, 0, world));
  lander.object.visible = false;
}
function modeChanged() {
  const orbiting = flight.mode === 'orbit';
  const landed = flight.mode === 'landed';
  const diving = flight.mode === 'dive', drilling = flight.mode === 'drill';
  const plane = !!flight.plane;
  dashboard?.modeChanged();
  document.body.dataset.mode = guided() ? 'motorway' : flight.rover ? 'rover' : flight.mode;
  document.body.dataset.water = flight.mode;
  targeting.hidden = !orbiting;
  byId('discover').disabled = picker.disabled = !orbiting && !landed && !flight.rover;
  byId('telemetry').hidden = orbiting;
  const driving = Boolean(flight.rover);
  towns.update();
  if (!driving) towns.reset();
  byId('touchdown').hidden = !landed;
  byId('flight-readout').hidden = driving;
  byId('jump').hidden = !driving || !!flight.dive || plane;
  byId('dive').hidden = byId('column').hidden = true;
  byId('drive').hidden = !driving;
  byId('rover-readout').hidden = !driving || drilling;
  byId('drill-readout').hidden = !drilling;
  byId('rise').hidden = byId('sink').hidden = !diving && !plane;
  byId('return').hidden = byId('return').disabled = false;
  byId('return').title = plane ? 'Fly to the airport (L)' : flight.dive ?
    'Recover or cancel (R)' : 'Return to the lander or reboard (R)';
  byId('brake').textContent = plane ? 'Hover' : 'Stop';
  byId('brake').title = plane ? 'Hover (B or Space)' : 'Stop (Space)';
  byId('cruise').title = 'Cruise or stop (C)';
  byId('floor').hidden = byId('brake').hidden = !diving;
  byId('cruise').hidden = byId('warp').hidden = !!flight.dive || plane;
  byId('trip-label').textContent = plane ? 'Altitude' : diving ? 'Depth' : 'Trip';
  byId('locator').setAttribute('hidden','');
  if (driving) {
    centerView();
    const nearby = settlements.nearest(flight.rover.up).range < 400;
    view.yaw = diving ? -.32 : plane || nearby || flight.rover.racer ? 0 : innerWidth < innerHeight ? -.68 : -.46;
    if (drilling) view.pitch = .12;
  } else if (['rover','dive','drill','racer','plane'].includes(lastMode)) centerView();
  if (!driving || diving) fleet.update();
  pin.hidden = true;
  if (orbiting) {
    byId('phase').textContent = 'In orbit';
    resize();
  }
  lastMode = flight.mode;
  lastRace = flight.race;
  dirty = true;
}
function instruments(frame) {
  const {altitude, remaining, phase, t} = frame;
  const landed = flight.mode === 'landed';
  const steering = flight.mode === 'descent' && t > 3 && altitude > 0;
  byId('phase').textContent = phase;
  byId('altitude').textContent = metres(altitude);
  byId('offset').textContent = metres(frame.offset);
  byId('position').textContent = locationText(...latLon(frame.up));
  byId('steer').hidden = !steering;
  document.querySelector('#flight-readout progress').value = 1-remaining/(frame.ascending ? ASCENT_SECONDS : DESCENT_SECONDS);
  document.querySelector('time').textContent = landed ? 'Landed' : Math.ceil(remaining)+' s';
  byId('tip').textContent = steering ? 'WASD to steer  ·  Drag to look' : 'Drag to look  ·  Scroll to zoom';
}

function navigationPanel(rover,target,value,label = 'Lander ') {
  const radius = world.radius - (rover.ice ? world.iceThickness : 0) - (rover.depth ?? 0);
  const {heading, turn, range, canBoard} = navigation(rover,target,radius);
  byId('speed').textContent = rover.speed.toFixed(1)+' m/s';
  byId('heading').textContent = String(Math.round(heading)%360).padStart(3,'0')+'°';
  byId('trip').textContent = value;
  byId('position').textContent = locationText(...latLon(rover.up));
  document.querySelector('#beacon svg').style.transform = 'rotate('+turn+'rad)';
  const angle = Math.round(Math.abs(turn)*180/Math.PI);
  byId('bearing').textContent = range < .05 ? label+'· aligned'
    : label+metres(range)+' · '+(angle < 2 ? 'ahead' : angle+'° '+(turn < 0 ? 'L' : 'R'));
  return canBoard;
}

function drawDive(weather) {
  const {rover,dive} = flight;
  if (!ocean) ocean = createOcean(world,renderer);
  ocean.update(dive,rover.up,camera,view,{seconds:flight.clock.seconds, focal:layout.focal, day:clamp(weather.sunlight)});
  navigationPanel(dive,dive.ice ? rover : flight.sample(),metres(dive.depth),dive.ice ? 'Bore ' : 'Lander ');
  const home = dive.ice ? 'Recover' : 'Surface';
  byId('return').textContent = home;
  byId('steer').hidden = byId('column').hidden = false;
  const clearance = waterColumn(dive)-dive.depth;
  byId('column').textContent = 'Floor '+metres(clearance)+' below';
  byId('floor').disabled = clearance <= MIN_WATER/2+.01;
  byId('phase').textContent = dive.assist === 'recover' ? (dive.ice ? 'Recovering' : 'Ascending')
    : dive.assist ? 'Descending' : dive.ice ? 'Ice ROV' : 'Survey ROV';
  byId('floor').setAttribute('aria-pressed', dive.assist === 'floor');
  byId('tip').textContent = 'Q / E  Rise / sink  ·  F  Floor  ·  R  '+home;
}

function drawRover(frame) {
  const {rover} = flight;
  const depth = world.depth(rover.up);
  const floating = depth > 0 && !rover.airtime;
  const fast = rover.rate > 1;
  const lens = fast ? {yaw: 0, pitch: 1.1, zoom: view.zoom/(18*rover.rate)} : view;
  lander.update(frame,camera);
  const position = fleet.update(camera,lens,frame.sun);
  lander.parkedView(camera,position);
  if (flight.plane) return fleet.planePanel();
  if (flight.mode === 'drill') {
    const {ice,drilled} = flight.dive;
    byId('phase').textContent = 'Ice drill';
    byId('cut').textContent = Math.floor(drilled*100/ice)+'%';
    byId('bore').value = drilled/ice;
    byId('ice-distance').textContent = (drilled/1000).toFixed(2)+' of '+(ice/1000).toFixed(2)+' km';
    byId('position').textContent = locationText(...latLon(rover.up));
    byId('steer').hidden = true;
    byId('return').textContent = 'Cancel';
    byId('tip').textContent = 'Space to cancel drilling';
    return;
  }
  byId('phase').textContent = rover.airtime ? 'Jump · '+metres(rover.lift) : rover.returning ? 'Returning'
    : rover.limited ? 'Thermal limit' : rover.cruise ? 'Cruise' : floating ? 'Boat' : 'Rover';
  const beacon = !rover.returning && towns.beacon;
  const nearby = navigationPanel(rover,beacon || frame,metres(rover.odometer),beacon?.label);
  const canBoard = beacon ? navigation(rover,frame).canBoard : nearby;
  byId('column').hidden = !floating;
  if (floating) byId('column').textContent = (world.liquidName ?? 'Water')+' · '+metres(depth)+' deep';
  byId('dive').hidden = !world.oceanDepth && !floating;
  byId('dive').textContent = world.oceanDepth ? 'Drill' : depth < MIN_WATER ? '< 3 m' : 'Dive';
  byId('dive').disabled = fast || rover.returning || !!rover.airtime || (!world.oceanDepth && depth < MIN_WATER);
  byId('jump').hidden = floating;
  byId('steer').hidden = false;
  byId('locator').toggleAttribute('hidden',!fast);
  byId('cruise').textContent = rover.cruise ? 'Stop' : 'Cruise';
  byId('cruise').setAttribute('aria-pressed',rover.cruise);
  byId('cruise').disabled = rover.returning;
  byId('warp').disabled = rover.returning || Boolean(rover.airtime);
  byId('return').disabled = Boolean(rover.airtime);
  byId('jump').disabled = fast || byId('warp').disabled;
  byId('warp').textContent = rover.rate+'×';
  byId('return').textContent = flight.journey ? 'Rejoin route' : flight.motorway ? 'Rejoin '+road.number :
    canBoard ? 'Reboard' : rover.returning ? 'Stop' : 'Return';
  if (flight.motorway || flight.journey) {
    if (flight.motorway?.navigation?.metres != null) byId('return').textContent = 'Restore stop';
    byId('return').title = byId('return').textContent+' (R)';
  }
  towns.update();
  byId('tip').textContent = floating ? 'V to dive  ·  Space to stop'
    : world.oceanDepth ? 'V to drill  ·  Space to stop' : 'WASD to drive  ·  Space to stop';
  fleet.roadPanel();
}

/** Advance the simulation and render its current pose. Settle when seeking between distant views. */
export function draw(dt = 0, settle = false) {
  if (dashboard?.paused || paused.open || coordinates.open || byId('towns').open) {
    if (blurred) blurred = motion.render(scene,camera);
    return;
  }
  if (travel.draw(dt,settle)) {
    motion.dispose();
    blurred = false;
    return;
  }
  const stick = input.stick(dt);
  if (flight.step(dt, stick)) dirty = true;
  const nextRate = flight.rover?.rate ?? 1;
  if (nextRate !== rate || lastMode === null || flight.rover && lastMode !== flight.mode) settle = true;
  rate = nextRate;
  if (lastMode !== flight.mode || lastRace !== flight.race) modeChanged();
  const orbiting = flight.mode === 'orbit', driving = guided();
  const {seconds,solarSeconds} = flight.clock;
  const weather = flight.weather();
  environment(weather);
  const animated = flight.clock.rate || world.vents || (!orbiting && weather.windMps);
  if (!animated && !dirty && !pending && !settle && ((orbiting && !target) || flight.mode === 'landed' || flight.rover)) return;
  const frame = orbiting ? null : flight.sample();
  const shift = orbiting ? 1 : smoothstep(4.4, 0, frame.t);
  const compact = flight.rover && rate === 1 && innerWidth < innerHeight && innerHeight < 640;
  camera.setViewOffset(innerWidth,innerHeight,-layout.dx*shift,compact ? 15 : -layout.dy*shift,innerWidth,innerHeight);
  if (flight.mode === 'dive') {
    motion.dispose();
    blurred = false;
    drawDive(weather);
    renderer.render(ocean.scene,camera);
    return;
  }
  if (frame) frame.sun.fromArray(solarState(world,solarSeconds).sun);
  if (orbiting) {
    byId('steer').hidden = true;
    byId('tip').textContent = innerWidth < 760 ? 'Drag to rotate · Tap to pin' : 'Drag to rotate  ·  Click to place a pin';
    drawOrbit(dt);
  } else if (driving) {
    lander.object.visible = false;
    fleet.update(camera,view,frame.sun);
    dashboard.update();
  } else if (flight.rover) {
    drawRover(frame);
  } else {
    lander.update(frame,camera,view);
    instruments(frame);
  }
  if (regraded) {
    planet.refreshGround();
    settle = true;
    regraded = false;
  }
  pending = planet.update(camera,{seconds,solarSeconds,weather,settle,vehicle:fleet.vehicle,budget:flight.rover ? 16 : 8,
    driving,traffic:driving && (flight.journey ?? flight.motorway).traffic,
    trafficRoad:flight.journey ? flight.journey.road : road}).pending > 0;
  const active = blur() && fleet.vehicle && !flight.dive && rate===1 && !(flight.journey?.rate>1);
  blurred = motion.render(scene,camera,active ? {
    vehicle:fleet.vehicle, speed:(flight.plane ?? flight.rover).speed, seconds, cut:settle || !dt,
    direction:(flight.journey?.trip ?? flight.motorway)?.direction,
  } : null);
  dirty = false;
}
function animate(now) {
  const dt = lastTime == null ? 0 : clamp((now-lastTime)/1000,0,.16);
  lastTime = now;
  draw(dt);
  requestAnimationFrame(animate);
}
window.addEventListener('resize', () => { resize(); if (travel.busy) travel.draw(0,true); });
choose(flight.site);
if (quickDrive && !flight.motorway) dashboard.quickStart(!!flight.savedMotorway);
if (flight.mode !== 'orbit' || arrival) resize();
draw(0,true);
if (worldRoads && !flight.journey) dashboard.world.open(routeId === 'shipyard');
byId('loading').hidden = true;
requestAnimationFrame(animate);
