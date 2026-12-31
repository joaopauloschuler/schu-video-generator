import { CATALOG, isSailplane } from './yard-blueprint.mjs';
import { createFlight, inspectFlight, stepFlight, PRIORITIES, stage, impact, startEVA, board, repair } from './yard-flight.mjs';
import { createFlightScene } from './yard-scene.mjs';
import { VIEW_NAMES, groundInRange } from './yard-camera.mjs';
import { bindPilotControls, cameraKeys, canTestGravity, pilotControls } from './yard-controls.mjs';
import { createHud, flightInsets } from './yard-hud.mjs';
import { controlReactor } from './yard-thermal.mjs';
import { launchIonFlight } from './yard-ion-panel.mjs';
import { el } from './yard-ui.mjs';
import { ION_SPEED } from './yard-earth.mjs';
import { earthTrial } from './yard-path-panel.mjs';
import { riseField } from './yard-glide.mjs';
import { siteEnvironment } from './yard-launch.mjs';

const title = word => word[0].toUpperCase()+word.slice(1);
const label = p => CATALOG[p.type].name+' · '+p.id;
const cameraHints = {
  orbit:'Drag or use arrows to orbit · Pinch or scroll to zoom · Home to reset',
  pilot:'Look around with arrows or drag · Home faces forward',
  flyby:'Fixed camera ahead · Home sets up a new pass',
  ground:'Tracking from the launch site · Flyby takes over at 5.5 km',
  map:'Projected coast · White dot is your ship · Blue ring marks 100 km · C returns to Chase',
};

function serviceActions(s) {
  const f=s.flight;
  return {
    Stage() {
      const health = {...f.health}, sweep = f.sweep;
      const removed = stage(f);
      s.view.separate(f,removed,health,sweep);
      s.notice('Stage released · '+removed.length+' blocks');
    },
    Sweep() {
      if (f.sweep!==undefined && !f.eva) f.sweepTarget = f.sweepTarget ? 0 : 1;
    },
    Chute() {
      f.chute=true;
      s.notice('Parachute deployed');
    },
    Drill() {
      const hatch = f.blueprint.parts.find(p => p.type==='airlock')?.id ?? f.blueprint.root;
      const id = s.selected || hatch;
      impact(f,id,6);
      s.select(id);
      s.showSystems(false);
      s.notice('Impact · '+label(f.blueprint.parts.find(p => p.id===id))+' damaged. '+(f.eva ? 'Move in to repair.' : 'Choose EVA to repair.'),true);
    },
    EVA() {
      startEVA(f);
      s.cut();
      s.controls.clear();
      const damaged = f.blueprint.parts.find(p => f.health[p.id]<1);
      if (damaged && !(f.health[s.selected]<1)) s.select(damaged.id);
      s.showSystems(false);
      s.showContext(false);
      s.notice('Use the thrusters to move. Hold Reel in to return.');
    },
    Repair() {
      s.notice(repair(f,s.selected)+' · '+label(f.blueprint.parts.find(p => p.id===s.selected)));
    },
    Board() {
      board(f);
      s.controls.clear();
      s.notice('Back on board');
    },
    Priority() { f.priority=el('flightPriority').value; },
    Gravity() {
      if (!canTestGravity(s) || f.eva) return;
      const value = el('flightGravity').value;
      if (value==='') delete f.gravity;
      else f.gravity = Number(value);
    },
    BypassRecovery() {
      if (f.field!==undefined && !f.eva) f.bypassRecovery = !f.bypassRecovery;
    },
    ThermalHold() {
      if (f.thermalKWh && !f.eva) f.holdHeat = !f.holdHeat;
    },
    ReactorToggle() {
      controlReactor(f,{action:f.thermalReactor.status==='running' ? 'stop' : 'restart'});
    },
    ReactorScram() { controlReactor(f,{action:'scram'}); },
  };
}

function togglePanel(panel,toggle,open) {
  el(panel).hidden=!open;
  el(toggle).setAttribute('aria-expanded',open);
  el(toggle).setAttribute('aria-pressed',open);
}

/** Reuse the workbench renderer for test flights or an existing mutable flight. */
export function installFlight(yard) {
  const deck = new EventTarget();
  const canvasLabel = yard.canvas.getAttribute('aria-label');
  let active = null, timer, animation;
  function emit(type) { deck.dispatchEvent(new CustomEvent(type,{detail:active})); }
  function notice(message,error=false,duration=3600) {
    clearTimeout(timer);
    const item = el('flightMessage');
    item.textContent=message;
    item.className=error ? 'error' : 'ready';
    item.hidden=!message;
    if (duration && message) timer=setTimeout(() => { item.hidden=true; },duration);
  }
  function exit() {
    if (!active) return;
    cancelAnimationFrame(animation);
    const s=active;
    s.controls.clear();
    emit('exit');
    try { s.options.exit?.(s); }
    finally {
      active=null;
      notice('');
      s.view.dispose();
      s.panel.replaceChildren();
      el('flightMap').hidden=true;
      el('flightDeck').hidden=true;
      yard.main.classList.remove('flying');
      yard.canvas.setAttribute('aria-label',canvasLabel);
      yard.setActive(true);
      s.previousFocus?.focus();
    }
  }

  function start(f,options={}) {
    if (active) throw new Error('Exit the current flight first.');
    const previousFocus=document.activeElement;
    const view=(options.createView ?? createFlightScene)(yard.h.renderer,f);
    const controls=pilotControls(f,tick,options.commands);
    const camera=view.controls && cameraKeys(view.controls);
    if (view.views) el('flightView').replaceChildren(...view.views.map(key => new Option(VIEW_NAMES[key],key)));
    const ground=view.views && el('flightView').querySelector('[value="ground"]');
    const s={
      flight:f, view, controls, camera, previousFocus, options, notice, panel:el('flightContext'),
      input:{}, selected:null, paused:!!options.paused,
      get throttle() { return s.trip?.active ? s.trip.throttle : controls.throttle; },
      get locked() { return !!f.result || !!options.locked?.(s); },
      setThrottle:controls.setThrottle,
      cut:controls.cut,
      pause(value=true) {
        if (!value && s.locked) return;
        camera?.clear();
        controls.clear();
        s.paused=value;
        update();
      },
      setView(name) {
        camera?.clear();
        view.setView(name);
        el('flightView').value=name;
        el('flightMap').hidden=name!=='map';
        if (name==='map') s.showContext(false);
        if (cameraHints[name]) notice(cameraHints[name]);
        else if (camera) notice(VIEW_NAMES[name]+' · Arrows or drag to look · Home to reset');
      },
      select(id) {
        s.selected=id || null;
        view.select(s.selected);
        el('flightPart').value=el('flightTarget').value=id ?? '';
        if (id && !f.eva) {
          const part=f.blueprint.parts.find(p => p.id===id);
          notice(label(part)+' · '+Math.floor(100*f.health[id])+'%');
        }
      },
      showSystems(open=true) {
        if (open) s.showContext(false);
        togglePanel('flightSystems','flightSystemsToggle',open);
        update();
      },
      showContext(open=true) {
        if (open) togglePanel('flightSystems','flightSystemsToggle',false);
        togglePanel('flightContext','flightContextToggle',open && !!options.context);
      },
    };

    function tick(input) {
      s.input=input;
      const outside=!!f.eva;
      if (options.step) options.step(s,input);
      else stepFlight(f,input);
      if (active!==s) return;
      if (outside && !f.eva) {
        controls.clear();
        s.notice('Back on board');
        options.action?.(s,'board');
      }
      if (s.locked) s.pause();
    }
    function frame(now) {
      if (active!==s) return;
      if (s.reviewing) {
        animation=requestAnimationFrame(frame);
        return;
      }
      try {
        if (!s.paused && !s.locked) controls.advance(now);
        if (active!==s) return;
        options.frame?.(s);
        if (active!==s) return;
        if (ground) {
          const outside = !groundInRange(f);
          if (ground.disabled!==outside) ground.disabled=outside;
          if (outside && view.view==='ground') {
            s.setView('flyby');
            notice('Beyond ground camera range · Switched to Flyby');
          }
        }
        camera?.advance(now);
        update(now);
        view.draw(options.displayFlight?.(s) ?? f,s.input,options.nearby?.(s) ?? [],flightInsets());
        emit('frame');
      } catch (error) {
        s.pause();
        notice(error.message,true,0);
      }
      if (active===s) animation=requestAnimationFrame(frame);
    }

    active=s;
    yard.setActive(false);
    yard.main.classList.add('flying');
    yard.canvas.setAttribute('aria-label','Flight view. Tap a block to inspect. Drag to look. Pinch or scroll to zoom.');
    el('flightDeck').hidden=false;
    const update=(options.createHud ?? createHud)(s);
    const actions=serviceActions(s);
    s.action=name => {
      if (s.locked || options.liveCourse && (name==='Stage' || name==='EVA')) return;
      try {
        controls.onManual?.();
        actions[name]();
        options.action?.(s,name.toLowerCase());
      } catch (error) { notice(error.message,true); }
      update();
    };
    try {
      s.setThrottle(options.throttle ?? 0);
      s.setView(options.view ?? 'chase');
      s.showSystems(false);
      s.showContext(!!options.context);
      options.start?.(s);
      emit('start');
      el('flightDeck').focus();
      animation=requestAnimationFrame(frame);
      return s;
    } catch (error) {
      exit();
      throw error;
    }
  }

  function trial(bp,options) {
    const flight=createFlight(bp,options);
    const air=flight.environment==='air';
    const sailplane=air && isSailplane(flight.blueprint);
    const siteName = { runway:'Runway 36', pad:'Launchpad' }[flight.site];
    const field=air && flight.field!==undefined;
    if (options.field==='hover' && inspectFlight(flight).contra.relief<.999999) {
      throw new Error('Add heat sources or lift devices to hover at 200 km.');
    }
    const s=start(flight,{
      label:siteName ?? 'Test flight', trial:true,
      ...(flight.site && earthTrial(options.roundTrip)),
      retry() { exit(); trial(bp,options); },
    });
    if (sailplane || s.startRoundTrip) return;
    if (flight.grounded) {
      const report = inspectFlight(flight);
      if (field) s.notice('Raise Field for lift · Hover (G) steadies your altitude');
      else if (!report.thrustN) s.notice('No main thrust · Check engines, fuel and power',true);
      else if (flight.site==='pad') {
        if (-report.thrust[2]<=report.massKg*report.gravity) s.notice('Thrust below weight · Add forward thrust or reduce mass',true);
        else s.notice('Raise throttle (+) until thrust exceeds weight');
      } else if (!report.liftM2) s.notice('No wings · Try the launchpad for vertical thrust',true);
      else s.notice('Raise throttle (+) · Hold level until the wings lift');
    } else if (flight.site==='orbit') s.notice('Flight path · Check your orbit or speed up the coast');
    else if (flight.thermalReactor) s.notice('Systems · Adjust reactor output to limit unused heat');
    else if (flight.sun) s.notice('Systems · Adjust solar thermal panels and sunlight');
    else s.notice('Translate (Z) for thrusters · Open Systems to practice repairs');
  }
  function launchTrial(settings) {
    try { trial(yard.bp,{...yard.options,...settings}); }
    catch (error) { yard.notice(error.message,true,7500); }
  }
  el('spaceTrial').onclick=() => launchTrial({environment:'air',position:[0,200000,0], field:'hover'});
  el('ionTrial').onclick=() => {
    try { launchIonFlight(deck,yard.bp,yard.options); }
    catch (error) { yard.notice(error.message,true,7500); }
  };
  el('roundTripLaunch').onclick=() => {
    yard.configure({environment:'air'});
    launchTrial({site:'runway',roundTrip:true});
  };
  const orbitSpeed = el('orbitSpeed');
  function speedLabel() {
    el('orbitSpeedMS').textContent = Math.round(ION_SPEED*Number(orbitSpeed.value)/100).toLocaleString('en-US')+' m/s';
  }
  orbitSpeed.onchange = speedLabel;
  speedLabel();
  for (const button of el('testSites').querySelectorAll('[data-site]')) {
    const {site} = button.dataset;
    button.onclick = () => {
      yard.configure({environment:siteEnvironment(site)});
      launchTrial({site,orbitSpeed:Number(orbitSpeed.value)});
    };
  }
  for (const key of PRIORITIES) el('flightPriority').add(new Option(title(key),key));
  el('flightView').onchange=e => active.setView(e.target.value);
  // Return pointer users to the flight keys after adjusting a native widget.
  for (const field of el('flightDeck').querySelectorAll('select,input')) {
    let pointer=false;
    field.addEventListener('pointerdown',() => { pointer=true; });
    field.addEventListener('keydown',() => { pointer=false; });
    field.addEventListener('change',() => { if (pointer) field.blur(); });
    field.addEventListener('blur',() => { pointer=false; });
  }
  el('flightContextToggle').onclick=() => active.showContext(active.panel.hidden);
  el('flightSystemsToggle').onclick=() => active.showSystems(el('flightSystems').hidden);
  el('flightSystemsClose').onclick=() => active.showSystems(false);
  el('flightPause').onclick=() => active.pause(!active.paused);
  el('flightRetry').onclick=() => active.options.retry(active);
  el('flightExit').onclick=exit;
  el('flightHelp').onclick=() => { active.pause(); el('pilotGuide').showModal(); };
  el('flightThrottle').oninput=e => active.setThrottle(e.target.valueAsNumber/100);
  function manualFlight() {
    active.controls.onManual?.();
    return active.flight;
  }
  el('flightField').oninput=e => { manualFlight().field=e.target.valueAsNumber/100; };
  el('reactorLevel').oninput=e => controlReactor(manualFlight(),{level:e.target.valueAsNumber/100});
  el('reactorToggle').onclick=() => active.action('ReactorToggle');
  el('reactorScram').onclick=() => active.action('ReactorScram');
  el('thermalHold').onclick=() => active.action('ThermalHold');
  el('bypassRecovery').onclick=() => active.action('BypassRecovery');
  el('solarMode').onchange=e => { manualFlight().sun.mode=e.target.value; };
  el('solarDistance').onchange=e => {
    const sun=manualFlight().sun;
    if (e.target.value && e.target.validity.valid) sun.distanceAU=e.target.valueAsNumber;
    else active.notice('Enter a Sun distance from 0.1 to 100 AU.',true);
    e.target.value=sun.distanceAU;
  };
  el('solarEclipse').onclick=() => { manualFlight().sun.eclipse=!active.flight.sun.eclipse; };
  el('flightRise').onclick=() => {
    const f=manualFlight();
    f.field=riseField(inspectFlight(f));
  };
  el('flightGlide').onclick=() => { manualFlight().field=0; };
  el('flightHover').onclick=() => {
    const f=manualFlight();
    f.field=f.field==='hover' ? el('flightField').valueAsNumber/100 : 'hover';
  };
  el('flightCut').onclick=() => active.cut();
  el('flightAssist').onclick=() => { active.controls.assist=!active.controls.assist; };
  el('flightPrograde').onclick=() => active.controls.toggleVelocityHold('prograde');
  el('flightRetrograde').onclick=() => active.controls.toggleVelocityHold('retrograde');
  el('flightTarget').onchange=el('flightPart').onchange=e => active.select(e.target.value);
  el('flightPriority').onchange=() => active.action('Priority');
  el('flightGravity').onchange=() => active.action('Gravity');
  for (const name of ['Stage','Sweep','Chute','Drill','EVA','Board','Repair']) {
    el('flight'+name).onclick=() => active.action(name);
  }
  bindPilotControls(yard.canvas,() => active);
  Object.defineProperty(deck,'active',{get:() => active});
  return Object.assign(deck,{ start, exit });
}
