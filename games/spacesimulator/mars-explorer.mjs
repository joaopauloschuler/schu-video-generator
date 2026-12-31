import * as THREE from 'three';
import { clamp, smoothstep } from 'vidgen/music-time';
import { createMars, surfacePoint } from 'vidgen/planet-engine';
import { MARS_RADIUS, MARS_SITES, latLon, marsHeight, onGlobe } from 'vidgen/planet-surface';
import {
  createFlight, createLander, orbitFrame, orbitSun, pickSite, DESCENT_SECONDS, ASCENT_SECONDS,
} from 'vidgen/planet-flight';
import { controls } from './mars-explorer-controls.mjs';

const byId = id => document.getElementById(id);
const canvas = byId('vista'), targeting = byId('targeting'), pin = byId('pin');
const paused = byId('paused'), coordinates = byId('coordinates');
const renderer = new THREE.WebGLRenderer({canvas, antialias: true, logarithmicDepthBuffer: true});
const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(49, 1, .04, 5e7);
const mars = createMars(renderer), lander = createLander();
scene.add(mars.object, lander.object);

export const flight = createFlight();
const orbit = {lat: flight.site.lat, lon: flight.site.lon, zoom: 1};
const view = {yaw: 0, pitch: 0, zoom: 1};
const layout = {};
let target, dirty = true, pending = true, lastTime, lastMode;

const symbols = {
  rift: 'M1 5h7l3 15h3l3-15h6M1 10h5l1 5M18 11h5',
  olympus: 'M1 20l8-13h6l8 13zM6 12l4 1 3-2 5 3M10 3h4',
  gale: 'M2 13a10 6 0 1 0 20 0 10 6 0 1 0-20 0m5 0a5 2.5 0 1 0 10 0 5 2.5 0 1 0-10 0',
  dunes: 'M2 7q4-3 10 0t10 0M2 12q4-3 10 0t10 0M2 17q4-3 10 0t10 0',
  hellas: 'M1 5l6 13h10l6-13M7 6l3 7h4l3-7',
  ice: 'M12 2v20M3 7l18 10M3 17 21 7M9 4l3 3 3-3M9 20l3-3 3 3M4 11l3-2V6m10 0v3l3 2M4 13l3 2v3m10 0v-3l3-2',
};
const sitePicker = byId('site');
const sites = MARS_SITES.map(site => {
  const button = document.createElement('button');
  button.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+symbols[site.id]+'"/></svg>';
  button.append(site.name);
  button.onclick = () => choose(site);
  byId('sites').append(button);
  sitePicker.add(new Option(site.name,site.id));
  return button;
});
const custom = new Option('Custom landing','pin');
custom.disabled = true;
sitePicker.add(custom);
sitePicker.onchange = () => choose(MARS_SITES[sitePicker.selectedIndex]);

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
  sites.forEach((button,i) => button.setAttribute('aria-pressed', site === MARS_SITES[i]));
  sitePicker.value = site.id;
  byId('coords').textContent = locationText(lat,lon);
  const elevation = Math.round(marsHeight(onGlobe(lat,lon)));
  byId('elevation').textContent = 'Elevation  '+elevation.toLocaleString('en-US')+' m';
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
  return MARS_RADIUS * Math.hypot(1, layout.focal/(layout.radius*orbit.zoom));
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
  } else if (flight.mode === 'landed') flight.launch(orbitRadius());
  canvas.focus();
}
byId('descend').onclick = byId('launch').onclick = action;
function pause() {
  input.release();
  if (paused.open) {
    paused.close();
    lastTime = null;
    canvas.focus();
  } else paused.showModal();
}
document.addEventListener('visibilitychange', () => {
  if (document.hidden && !paused.open && !coordinates.open && flight.mode !== 'orbit') pause();
});
const input = controls(canvas, {
  action, pause, home: centerView,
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
    } else {
      view.yaw -= .007*dx;
      view.pitch = clamp(view.pitch+.005*dy,-.48,1.26);
    }
    dirty = true;
  },
  pin(x,y) {
    if (flight.mode !== 'orbit') return;
    const site = pickSite(camera, {x: x*2/innerWidth-1, y: 1-y*2/innerHeight});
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
  const point = surfacePoint(at), front = camera.position.dot(point) > point.lengthSq();
  const screen = point.project(camera);
  const x = (1+screen.x)*innerWidth/2, y = (1-screen.y)*innerHeight/2;
  pin.hidden = !front || Math.abs(screen.x) > 1 || Math.abs(screen.y) > 1;
  pin.classList.toggle('compact', x > innerWidth-220);
  pin.style.left = x+'px';
  pin.style.top = y+'px';
  lander.object.visible = false;
  return orbitSun(camera.quaternion);
}
function modeChanged() {
  const orbiting = flight.mode === 'orbit';
  const landed = flight.mode === 'landed';
  document.body.dataset.mode = flight.mode;
  targeting.hidden = !orbiting;
  byId('telemetry').hidden = orbiting;
  byId('touchdown').hidden = !landed;
  pin.hidden = true;
  if (orbiting) {
    byId('phase').textContent = 'In orbit';
    resize();
  }
  lastMode = flight.mode;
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
  document.querySelector('progress').value = 1-remaining/(frame.ascending ? ASCENT_SECONDS : DESCENT_SECONDS);
  document.querySelector('time').textContent = landed ? 'Landed' : Math.ceil(remaining)+' s';
  byId('tip').textContent = steering ? 'WASD to steer  ·  Drag to look' : 'Drag to look  ·  Scroll to zoom';
}

/** Advance the simulation and render its current pose. Settle when seeking between distant views. */
export function draw(dt = 0, settle = false) {
  if (paused.open || coordinates.open) return;
  const stick = input.stick(dt);
  flight.step(dt, stick);
  if (lastMode !== flight.mode) modeChanged();
  const orbiting = flight.mode === 'orbit';
  if (!dirty && !pending && !settle && ((orbiting && !target) || flight.mode === 'landed')) return;
  const frame = orbiting ? null : flight.sample();
  const shift = orbiting ? 1 : smoothstep(4.4, 0, frame.t);
  camera.setViewOffset(innerWidth,innerHeight,-layout.dx*shift,-layout.dy*shift,innerWidth,innerHeight);
  let sun;
  if (orbiting) {
    byId('steer').hidden = true;
    byId('tip').textContent = innerWidth < 760 ? 'Drag to rotate · Tap to pin' : 'Drag to rotate  ·  Click to place a pin';
    sun = drawOrbit(dt);
  } else {
    lander.update(frame,camera,view);
    instruments(frame);
    sun = frame.sun;
  }
  pending = mars.update(camera,{sun, settle, budget: 8}).pending > 0;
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
draw(0,true);
byId('loading').hidden = true;
requestAnimationFrame(animate);
