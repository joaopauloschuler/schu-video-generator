import * as THREE from 'three';
import { clamp, smoothstep } from 'vidgen/music-time';
import { latLon, onGlobe } from 'vidgen/planet-surface';
import { orbitFrame } from 'vidgen/planet-flight';
import { giantGlobe } from 'vidgen/planet-giants';
import { stormLayers } from 'vidgen/planet-storms';
import { sailplaneView } from 'vidgen/planet-aerostat';
import { transfers } from './mars-explorer-transfer.mjs';
import { controls } from './mars-explorer-controls.mjs';
import { locationText, metres, orbitLayout, placePin, targetPanel } from './mars-explorer-targeting.mjs';
import { giantFlight, SAMPLE_BAR, SAMPLE_WH } from './mars-explorer-glide.mjs';
import { navigation } from './mars-explorer-rover.mjs';

const byId = id => document.getElementById(id);

function flightPanel(world) {
  document.body.dataset.giant = '';
  byId('environment').hidden = byId('settlements').hidden = true;
  byId('vista').setAttribute('aria-label',world.name+'. Drag to turn the globe, tap to choose an entry point.');
  byId('targeting').setAttribute('aria-label','Choose a descent site');
  byId('targeting').querySelector('h2').textContent = 'Descent site';
  byId('site').setAttribute('aria-label','Descent site');
  byId('coordinates').querySelector('h2').textContent = 'Set entry coordinates';
  byId('elevation').textContent = (world.type === 'gas' ? 'Gas' : 'Ice')+' giant · '+world.gravity+' m/s²';
  byId('pause').title = 'Controls and pause (P)';
  const pause = byId('paused');
  pause.querySelectorAll('p').forEach(p => p.remove());
  pause.querySelector('h2').textContent = 'Atmospheric flight';
  byId('resume').insertAdjacentHTML('beforebegin',`
    <p>Press <b>B</b> in orbit to board a ship and fly to another world.</p>
    <p>Pick an entry point. <b>Space</b> begins the guided dive. The sailplane takes over at one bar. There is no ground.</p>
    <p>Pitch down or up with <b>W/S</b>, bank with <b>A/D</b> and yaw with <b>Q/E</b>. Use <b>R/F</b> to rise or sink, <b>+/−</b> to trim airspeed and <b>B</b> to slow down. Warm, dense air provides more heat for lift and electricity.</p>
    <p>Sink past <b>${SAMPLE_BAR} bar</b>, then release F. Power the sampler with ${SAMPLE_WH} Wh and bring it to the lab. A safety climb starts at 2.72 bar.</p>
    <p><b>L</b> guides you to the drifting lab or releases the clamps. Steer to cancel. <b>T</b> speeds up horizontal travel. <b>O</b> calls the orbital tug.</p>
    <p>Drag or use arrow keys to look around. Pinch or scroll to zoom. <b>Home</b> resets the view.</p>`);
  byId('telemetry').innerHTML = `
    <div class="row"><b id="bar"></b><span id="depth"></span></div>
    <div id="airspeed"></div><div id="jet"></div>
    <div id="heat"></div><div id="field"></div>
    <span id="position"></span>
    <div id="lab"></div><div id="survey"></div>`;
  byId('telemetry').insertAdjacentHTML('afterend',`
    <section id="soar" hidden>
      <button id="dock" title="Guide to research lab (L)">Dock</button>
      <button id="rate" title="Speed up horizontal travel (T)"></button>
      <button id="orbit" title="Return to orbit (O)">Orbit ↑</button>
    </section>`);
  return s => {
    const orbiting = s.mode === 'orbit', active = s.mode === 'glide', docked = s.mode === 'docked';
    document.body.dataset.mode = s.mode;
    byId('targeting').hidden = byId('discover').disabled = byId('world').disabled = !orbiting;
    byId('telemetry').hidden = orbiting;
    byId('soar').hidden = !active && !docked;
    byId('steer').hidden = !active;
    byId('rise').hidden = byId('sink').hidden = false;
    byId('phase').textContent = orbiting ? 'In orbit' : s.mode === 'descent' ? 'Cloud entry' :
      s.mode === 'ascent' ? 'Orbital tow' : docked ? 'Docked' : s.recovering ? 'Safety climb' :
      s.assist ? 'Approach' : 'Sailplane';
    byId('tip').textContent = orbiting ? 'Drag to rotate · Tap to pin' :
      active ? 'W/S  Pitch  ·  A/D  Bank  ·  R/F  Lift  ·  L  Dock  ·  O  Orbit' : 'Drag to look · Scroll to zoom';
    if (orbiting) return;
    byId('pin').hidden = true;
    const {bar,altitude,temperatureK,windMS} = s.air;
    const {heading,range,turn} = navigation(s,s.platform);
    const data = byId('telemetry');
    data.classList.toggle('warning',bar>2.3 || s.recovering);
    byId('bar').textContent = bar.toFixed(2)+' bar';
    byId('depth').textContent = (altitude>=0 ? '+' : '−')+(Math.abs(altitude)/1000).toFixed(2)+' km';
    byId('jet').textContent = Math.round(temperatureK)+' K · Wind '+Math.abs(Math.round(windMS))+' m/s '+(windMS<0 ? 'W' : 'E');
    byId('position').textContent = locationText(...latLon(s.up));
    for (const id of ['airspeed','heat','field','lab','survey']) byId(id).hidden = !active && !docked;
    if (!active && !docked) return;
    byId('rate').hidden = docked || s.assist;
    byId('rate').textContent = s.rate+'×';
    byId('dock').textContent = docked ? 'Undock' : s.assist ? 'Cancel' : 'Dock';
    byId('airspeed').textContent = 'Air '+Math.round(s.speed)+' m/s · '+Math.round(heading)%360+'°';
    byId('heat').textContent = 'Heat '+s.contra.heatDrawKW.toFixed(1)+' / '+s.contra.availableKW.toFixed(1)+' kW';
    byId('field').textContent = s.contra.outputKW.toFixed(1)+' kW ⚡ · Lift '+(s.contra.liftN/1000).toFixed(1)+' kN';
    const angle = Math.round(Math.abs(turn)*180/Math.PI);
    byId('lab').textContent = docked ? 'Research lab' : 'Lab '+metres(range)+' · '+(angle<2 ? 'Ahead' : angle+'° '+(turn<0?'L':'R'));
    byId('survey').textContent = s.recovering ? 'Pressure limit · Rising' :
      s.sampleWh === SAMPLE_WH ? docked ? 'Survey delivered' : 'Sample ready · Dock' :
      bar < SAMPLE_BAR ? 'Sample at '+SAMPLE_BAR+' bar ↓' : 'Sampler '+Math.floor(100*s.sampleWh/SAMPLE_WH)+'%';
  };
}

/** Pilot an atmospheric sortie from the same picker and input devices as the surface expeditions. */
export function giantExplorer(world,visit) {
  const canvas = byId('vista'), pauseMenu = byId('paused'), coordinates = byId('coordinates');
  const flight = giantFlight(world,visit.storage,{arrival:visit.orbit}), panel = flightPanel(world);
  const renderer = new THREE.WebGLRenderer({canvas,antialias:true});
  const camera = new THREE.PerspectiveCamera(49,1,.003,64);
  const chase = new THREE.PerspectiveCamera(58,1,.11,4900);
  const globe = giantGlobe(renderer,world);
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const orbit = {lat:flight.site.lat,lon:flight.site.lon,zoom:1};
  const lens = {yaw:0,pitch:0,zoom:1};
  let lastTime,layout,sky,plane,dirty = true;
  function home() {
    Object.assign(orbit,{lat:flight.site.lat,lon:flight.site.lon,zoom:1});
    Object.assign(lens,{yaw:0,pitch:0,zoom:1});
    dirty = true;
  }
  const choose = targetPanel(world,flight,{giant:true,change:home,release:()=>input.release()});
  function resize() {
    layout = orbitLayout(renderer,camera);
    chase.aspect = innerWidth/innerHeight;
    chase.updateProjectionMatrix();
    dirty = true;
  }
  function pause() {
    input.release();
    if (pauseMenu.open) {
      pauseMenu.close();
      canvas.focus();
      lastTime = null;
    } else {
      flight.checkpoint();
      pauseMenu.showModal();
    }
  }
  function command(code) {
    if (code === 'KeyO') flight.launch();
    else if (code === 'KeyL') flight.dock();
    else if (code === 'KeyT') flight.warp();
    else return;
    input.release();
    canvas.focus();
  }
  const replace = byId('replace-save');
  byId('keep-save').onclick = () => replace.close();
  byId('new-landing').onclick = () => {
    replace.close();
    action(true);
  };
  function action(confirmed = false) {
    if (flight.mode !== 'orbit') return;
    if (flight.previousSite && confirmed !== true) {
      input.release();
      replace.querySelector('p').textContent = 'Descending replaces your atmospheric flight at '+flight.previousSite.name+'.';
      byId('new-landing').textContent = 'Descend and replace save';
      replace.showModal();
      return;
    }
    Object.assign(lens,{yaw:0,pitch:0,zoom:1});
    flight.descend();
    canvas.focus();
    panel(flight);
  }
  const input = controls(canvas,{
    boardShip: () => travel.boardShip(),
    flight,pause,action,home,roverKey:command,
    zoom(factor) {
      if (flight.mode === 'orbit') orbit.zoom = clamp(orbit.zoom*factor,.7,3.2);
      else lens.zoom = clamp(lens.zoom*factor,.52,1.8);
      dirty = true;
    },
    rotate(dx,dy) {
      if (flight.mode === 'orbit') {
        const rate = 52/(layout.radius*orbit.zoom);
        orbit.lon -= dx*rate;
        orbit.lat = clamp(orbit.lat+dy*rate,-90,90);
      } else {
        lens.yaw -= dx*.008;
        lens.pitch = clamp(lens.pitch+dy*.006,-.79,1.24);
      }
      dirty = true;
    },
    pin(x,y) {
      if (flight.mode !== 'orbit') return;
      const site = globe.pick(camera,2*x/innerWidth-1,1-2*y/innerHeight);
      if (site) choose(site);
    },
  });
  byId('descend').onclick = action;
  byId('orbit').onclick = () => command('KeyO');
  byId('dock').onclick = () => command('KeyL');
  byId('rate').onclick = () => command('KeyT');
  document.addEventListener('visibilitychange',()=>{
    if (document.hidden && !visit.stopped && !travel.busy && !pauseMenu.open && !coordinates.open && flight.mode!=='orbit') pause();
  });
  function orbitView() {
    const {progress,site} = flight;
    const {dx,dy,width,height,focal,radius} = layout;
    const saturn = world.id === 'saturn', uranus = world.id === 'uranus';
    const r = saturn ? Math.min(width*.195,height*.42) :
      uranus ? Math.min(width*.35,height*.257) : radius;
    const shift = 1-smoothstep(0,.27,progress);
    const zoom = flight.mode === 'ascent' ? 1 : orbit.zoom;
    const heightR = Math.hypot(1,focal/(r*zoom))-1;
    const heightNow = heightR*Math.pow(.034/heightR,smoothstep(.06,.59,progress));
    camera.setViewOffset(innerWidth,innerHeight,-dx*shift,-dy*shift,innerWidth,innerHeight);
    camera.quaternion.copy(orbitFrame(orbit.lat,orbit.lon))
      .slerp(orbitFrame(site.lat,site.lon),1-shift);
    if (flight.mode === 'ascent') camera.quaternion.copy(orbitFrame(...latLon(flight.up)));
    camera.rotateZ(shift*(saturn ? .24 : uranus ? 1.22 : .12));
    camera.position.set(0,0,1+heightNow).applyQuaternion(camera.quaternion);
    globe.draw(camera);
    if (flight.mode === 'orbit') placePin(camera,new THREE.Vector3(...onGlobe(site.lat,site.lon)));
  }
  const travel = transfers(world,flight,visit,{
    renderer, drawGlobe:globe.draw, release:input.release,
    finish() { dirty = true; lastTime = null; },
  });
  function draw(dt = 0) {
    if (pauseMenu.open || coordinates.open) return;
    if (travel.draw(dt)) return;
    const stick = input.stick(dt);
    const before = flight.mode;
    flight.step(dt,stick);
    if (before === 'ascent' && flight.mode === 'orbit') {
      const [lat,lon] = latLon(flight.up);
      choose({lat,lon,id:'pin',name:'Departure point'});
    }
    if (!dirty && before === 'orbit' && flight.mode === 'orbit') return;
    panel(flight);
    const opacity = smoothstep(.36,.55,flight.progress);
    if (opacity < 1) orbitView();
    if (opacity > 0) {
      sky ??= stormLayers(renderer,world,globe.rings);
      plane ??= sailplaneView(world);
      plane.update(flight,chase,lens,reduced);
      renderer.autoClear = false;
      const flash = sky.update(flight,chase,opacity,reduced);
      if (opacity === 1) plane.draw(renderer,chase,flash,flight.depth);
      renderer.autoClear = true;
    }
    dirty = false;
  }
  function animate(now) {
    const dt = lastTime == null ? 0 : clamp((now-lastTime)/1000,0,.16);
    lastTime = now;
    draw(dt);
    requestAnimationFrame(animate);
  }
  window.addEventListener('resize',() => { resize(); if (travel.busy) travel.draw(0,true); });
  choose(flight.site);
  resize();
  draw();
  byId('loading').hidden = true;
  requestAnimationFrame(animate);
  return {flight,world,draw,travel};
}
