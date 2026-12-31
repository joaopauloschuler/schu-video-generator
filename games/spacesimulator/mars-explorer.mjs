import * as THREE from 'three';
import { clamp, smoothstep } from 'vidgen/music-time';
import { createPlanet, surfacePoint } from 'vidgen/planet-engine';
import { latLon, onGlobe } from 'vidgen/planet-surface';
import {
  createLander, orbitFrame, pickSite, DESCENT_SECONDS, ASCENT_SECONDS,
} from 'vidgen/planet-flight';
import { createOcean } from 'vidgen/planet-ocean';
import { MIN_WATER, waterColumn } from './mars-explorer-dive.mjs';
import { transport } from './mars-explorer-transport.mjs';
import { WORLDS, worldById } from 'vidgen/planet-worlds';
import { createExpedition } from './mars-explorer-expedition.mjs';
import { headingDegrees, jump, navigation, RATES, stop } from './mars-explorer-rover.mjs';
import { solarState } from 'vidgen/planet-environment';
import { environmentPanel } from './mars-explorer-environment.mjs';
import { createSettlements } from './mars-explorer-settlements.mjs';
import { cityView, townPanel } from './mars-explorer-towns.mjs';
import { controls } from './mars-explorer-controls.mjs';

const byId = id => document.getElementById(id);
const canvas = byId('vista'), targeting = byId('targeting'), pin = byId('pin');
const paused = byId('paused'), coordinates = byId('coordinates');
const url = new URL(location.href);
const base = worldById(url.searchParams.get('world'));
export const settlements = createSettlements(base);
export const world = settlements.world;
const picker = byId('world');
for (const {id, name} of WORLDS) picker.add(new Option(name,id));
picker.value = world.id;
picker.onchange = () => {
  if (picker.value === world.id) return;
  url.searchParams.set('world', picker.value);
  location.replace(url);
};
document.body.dataset.world = world.id;
document.title = world.name + ' · Planet Explorer';
canvas.setAttribute('aria-label', world.name + '. ' + canvas.getAttribute('aria-label'));

const renderer = new THREE.WebGLRenderer({canvas, antialias: true, logarithmicDepthBuffer: true});
const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(49, 1, .04, 32*world.radius);
const planet = createPlanet(renderer, world), lander = createLander(world);
scene.add(planet.object, lander.object);
const cities = cityView(scene,world);

export const flight = createExpedition(undefined, world);
const fleet = transport(scene,world,flight,{navigationPanel,metres,roverKey});
let ocean, rate = 1, restarting = false;
const orbit = {lat: flight.site.lat, lon: flight.site.lon, zoom: 1};
const view = {yaw: 0, pitch: 0, zoom: 1};
const layout = {};
let lastRace, target, dirty = true, pending = true, regraded = false, lastTime, lastMode;

const environment = environmentPanel(world,flight,focus => {
  dirty = true;
  if (focus) canvas.focus();
}, () => {
  if (!flight.rover && flight.mode !== 'landed') return;
  const heading = THREE.MathUtils.degToRad(headingDegrees(flight.plane ?? flight.rover ?? flight.sample()));
  const dawn = world.climate.rotationSeconds < 0 ? -Math.PI/2 : Math.PI/2;
  view.yaw = heading - dawn + (flight.rover ? 0 : .12);
  view.pitch = -.08;
});

const symbols = {
  city: "M2 21h20M3 21V9h6v12m0 0V3h7v18m0-9h5v9M12 7h1m-1 4h1m-1 4h1M6 13v2",
  forest: "M7 4 2 12h3l-4 6h12l-4-6h3zM7 18v4M14 9l3-6 5 9h-3l4 6h-8m2 0v4",
  sea: "M2 9q3-4 6 0t6 0 7 0M2 14q3-4 6 0t6 0 7 0M2 19q3-4 6 0t6 0 7 0",
  rays: 'M12 2v4M12 18v4M2 12h4M18 12h4M5 5l3 3m8 8 3 3M5 19l3-3m8-8 3-3M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
  rift: 'M1 5h7l3 15h3l3-15h6M1 10h5l1 5M18 11h5',
  olympus: 'M1 20l8-13h6l8 13zM6 12l4 1 3-2 5 3M10 3h4',
  gale: 'M2 13a10 6 0 1 0 20 0 10 6 0 1 0-20 0m5 0a5 2.5 0 1 0 10 0 5 2.5 0 1 0-10 0',
  dunes: 'M2 7q4-3 10 0t10 0M2 12q4-3 10 0t10 0M2 17q4-3 10 0t10 0',
  hellas: 'M1 5l6 13h10l6-13M7 6l3 7h4l3-7',
  ice: 'M12 2v20M3 7l18 10M3 17 21 7M9 4l3 3 3-3M9 20l3-3 3 3M4 11l3-2V6m10 0v3l3 2M4 13l3 2v3m10 0v-3l3-2',
};
const sitePicker = byId('site');
const sites = base.sites.map(site => {
  const button = document.createElement('button');
  const starter = settlements.starter === site;
  const path = starter ? symbols.city : symbols[site.icon ?? site.id] ?? symbols.gale;
  const label = site.name + (starter ? (world.id === 'earth' ? ' · City' : ' · Base') : '');
  button.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+path+'"/></svg>';
  button.append(label);
  button.onclick = () => choose(site);
  byId('sites').append(button);
  sitePicker.add(new Option(label,site.id));
  return button;
});
const custom = new Option('Custom landing','pin');
custom.disabled = true;
sitePicker.add(custom);
sitePicker.onchange = () => choose(base.sites[sitePicker.selectedIndex]);
const townOption = new Option('Settlement','town');
townOption.disabled = true;
sitePicker.add(townOption);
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

function locationText(lat, lon) {
  return Math.abs(lat).toFixed(4)+'°'+(lat < 0 ? 'S' : 'N')+'  '+Math.abs(lon).toFixed(4)+'°'+(lon < 0 ? 'W' : 'E');
}
function metres(value) {
  return value >= 10000 ? Math.round(value/1000)+' km' : value >= 1000 ?
    (value/1000).toFixed(2)+' km' : value.toFixed(value < 100 ? 1 : 0)+' m';
}
function choose(site) {
  flight.site = site;
  target = site;
  const {lat, lon, name} = site;
  sites.forEach((button,i) => button.setAttribute('aria-pressed', site === base.sites[i]));
  townOption.text = name;
  townOption.hidden = !site.id.startsWith('town-');
  sitePicker.value = townOption.hidden ? site.id : 'town';
  byId('coords').textContent = locationText(lat,lon);
  const elevation = Math.round(world.height(onGlobe(lat,lon)));
  byId('elevation').textContent = 'Elevation  '+elevation.toLocaleString('en-US')+' m · '+world.gravity.toFixed(2)+' m/s²';
  byId('destination').textContent = pin.querySelector('b').textContent = name;
  dirty = true;
  canvas.focus();
}
byId('edit').onclick = () => {
  byId('lat').value = flight.site.lat;
  byId('lon').value = flight.site.lon;
  coordinates.showModal();
  input.release();
};
byId('cancel').onclick = () => coordinates.close();
coordinates.querySelector('form').onsubmit = e => {
  e.preventDefault();
  coordinates.close();
  choose({id: 'pin', name: 'Custom landing', lat: byId('lat').valueAsNumber, lon: byId('lon').valueAsNumber, heading: 80});
};

function resize() {
  const w = innerWidth, h = innerHeight;
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.6, 1750/Math.max(w,h)));
  renderer.setSize(w,h,false);
  const hidden = targeting.hidden;
  targeting.hidden = false;
  const side = targeting.getBoundingClientRect();
  targeting.hidden = hidden;
  const portrait = matchMedia('(max-width:759px) and (orientation:portrait)').matches;
  const width = portrait ? w : w-side.right;
  const height = portrait ? side.top-130 : h-115;
  const radius = Math.max(70, Math.min(width*.46, height*.48));
  layout.dx = portrait ? 0 : side.right/2;
  layout.dy = portrait ? (height-h)/2+85 : 0;
  layout.radius = radius;
  layout.focal = .5*h / Math.tan(THREE.MathUtils.degToRad(camera.fov/2));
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
function action() {
  if (flight.mode === 'orbit') {
    flight.descend(orbitFrame(orbit.lat, orbit.lon), orbitRadius());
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
byId('descend').onclick = byId('launch').onclick = action;
function roverKey(code) {
  const rover = flight.rover;
  if (flight.dive) {
    if (code === 'KeyF' && flight.mode === 'dive') flight.submersible('floor');
    else if (code === 'KeyV' || code === 'KeyR') flight.submersible('recover');
    else return;
  } else if (flight.plane) {
    if (code === 'KeyF') flight.flyTo('spaceport');
    else if (code === 'KeyR') flight.flyTo('airport');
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
    if (!rover) flight.deploy();
    else if (navigation(rover,flight.sample()).canBoard) flight.board();
    else if (rover.returning) stop(rover);
    else flight.returnHome();
  } else if (code === 'KeyC' && rover) {
    if (rover.cruise || rover.returning) stop(rover);
    else rover.cruise = true;
  } else if (code === 'KeyT' && rover && !rover.returning && !rover.airtime) {
    rover.rate = RATES[(RATES.indexOf(rover.rate)+1)%RATES.length];
  } else return;
  if (!['KeyT','KeyJ'].includes(code) && !(flight.race && code === 'KeyC')) input.release();
  dirty = true;
  canvas.focus();
}
byId('floor').onclick = () => roverKey('KeyF');
byId('dive').onclick = () => roverKey('KeyV');
byId('brake').onclick = action;
byId('jump').onclick = () => roverKey('KeyJ');
byId('deploy').onclick = byId('return').onclick = () => roverKey('KeyR');
byId('cruise').onclick = () => roverKey('KeyC');
byId('warp').onclick = () => roverKey('KeyT');

function pause() {
  input.release();
  if (paused.open) {
    paused.close();
    lastTime = null;
    canvas.focus();
  } else {
    const surface = flight.rover || flight.mode === 'landed';
    byId('restart').hidden = byId('save-status').hidden = !surface;
    if (surface) {
      restarting = false;
      byId('restart').textContent = 'Start fresh in orbit';
      byId('save-status').textContent = flight.persist() ?
        'Expedition saved on this device.' : 'Local storage unavailable. Keep this tab open to continue.';
    }
    paused.showModal();
  }
}
byId('restart').onclick = () => {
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
window.addEventListener('pagehide', () => { if (flight.rover) flight.persist(); });
document.addEventListener('visibilitychange', () => {
  if (document.hidden && !paused.open && !coordinates.open && !byId('towns').open && flight.mode !== 'orbit') pause();
});
const input = controls(canvas, {
  action, pause, roverKey, home: centerView,
  zoom(amount) {
    if (flight.mode === 'orbit') orbit.zoom = clamp(orbit.zoom*amount,.72,3.7);
    else view.zoom = clamp(view.zoom*amount,.48,1.72);
    dirty = true;
  },
  rotate(dx,dy) {
    if (flight.mode === 'orbit') {
      target = null;
      const scale = 53/(layout.radius*orbit.zoom);
      orbit.lat = clamp(orbit.lat+dy*scale, -90,90);
      orbit.lon -= dx*scale;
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
  const point = surfacePoint(at, 0, world), front = camera.position.dot(point) > point.lengthSq();
  const screen = point.project(camera);
  const x = (1+screen.x)*innerWidth/2, y = (1-screen.y)*innerHeight/2;
  pin.hidden = !front || Math.abs(screen.x) > 1 || Math.abs(screen.y) > 1;
  pin.classList.toggle('compact', x > innerWidth-220);
  pin.style.left = x+'px';
  pin.style.top = y+'px';
  lander.object.visible = false;
}
function modeChanged() {
  const orbiting = flight.mode === 'orbit';
  const landed = flight.mode === 'landed';
  const diving = flight.mode === 'dive', drilling = flight.mode === 'drill';
  const plane = !!flight.plane;
  document.body.dataset.mode = flight.rover ? 'rover' : flight.mode;
  document.body.dataset.water = flight.mode;
  targeting.hidden = !orbiting;
  picker.disabled = !orbiting && !landed && !flight.rover;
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
  byId('return').title = plane ? 'Fly to the airport (R)' : flight.dive ?
    'Recover or cancel (R)' : 'Return to the lander or reboard (R)';
  byId('brake').textContent = plane ? 'Hover' : 'Stop';
  byId('brake').title = byId('brake').textContent+' (Space)';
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
  if (!ocean) ocean = createOcean(world);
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
  byId('return').textContent = canBoard ? 'Reboard' : rover.returning ? 'Stop' : 'Return';
  towns.update();
  byId('tip').textContent = floating ? 'V to dive  ·  Space to stop'
    : world.oceanDepth ? 'V to drill  ·  Space to stop' : 'WASD to drive  ·  Space to stop';
  fleet.roadPanel();
}

/** Advance the simulation and render its current pose. Settle when seeking between distant views. */
export function draw(dt = 0, settle = false) {
  if (paused.open || coordinates.open || byId('towns').open) return;
  const stick = input.stick(dt);
  if (flight.step(dt, stick)) dirty = true;
  const nextRate = flight.rover?.rate ?? 1;
  if (nextRate !== rate || flight.rover && lastMode !== flight.mode) settle = true;
  rate = nextRate;
  if (lastMode !== flight.mode || lastRace !== flight.race) modeChanged();
  const orbiting = flight.mode === 'orbit';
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
    drawDive(weather);
    renderer.render(ocean.scene,camera);
    return;
  }
  if (frame) frame.sun.fromArray(solarState(world,solarSeconds).sun);
  if (orbiting) {
    byId('steer').hidden = true;
    byId('tip').textContent = innerWidth < 760 ? 'Drag to rotate · Tap to pin' : 'Drag to rotate  ·  Click to place a pin';
    drawOrbit(dt);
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
  cities(camera);
  pending = planet.update(camera,{seconds,solarSeconds,weather,settle, budget: flight.rover ? 16 : 8}).pending > 0;
  renderer.render(scene,camera);
  dirty = false;
}
function animate(now) {
  const dt = lastTime == null ? 0 : clamp((now-lastTime)/1000,0,.16);
  lastTime = now;
  draw(dt);
  requestAnimationFrame(animate);
}
window.addEventListener('resize', resize);
choose(flight.site);
if (flight.mode !== 'orbit') resize();
draw(0,true);
byId('loading').hidden = true;
requestAnimationFrame(animate);
