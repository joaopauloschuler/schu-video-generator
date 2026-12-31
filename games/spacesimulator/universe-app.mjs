import { el } from './yard-ui.mjs';
import { pilotControls } from './yard-controls.mjs';
import { createVoyage, createVoyageStore, glassLakeVoyage, performVoyage, stepVoyage, STEP, destinationName } from './universe-voyage.mjs';
import { createView } from './universe-view.mjs';
import { installPanels } from './universe-panels.mjs';
import { installPilot } from './universe-pilot.mjs';
import { installCrew } from './universe-crew.mjs';
import { installColonies } from './universe-colonies.mjs';
import { installStellar } from './universe-stellar-panel.mjs';
import { installPorts } from './universe-port-panel.mjs';
import { installCities } from './universe-cities.mjs';
import { installContact } from './universe-contact.mjs';
import { installArchive } from './universe-archive.mjs';
import { installJournal } from './universe-journal-panel.mjs';
import { installTripReplay } from './universe-replay.mjs';
import { installClouds } from './universe-clouds.mjs';
import { installAboard } from './universe-aboard.mjs';

function createBridge() {
  const glassLake=new URLSearchParams(location.search).get('trip')==='glass-lake';
  const root=el('universe'), store=createVoyageStore(undefined,{glassLake});
  const events = new EventTarget(), modes = new Map();
  let v=store.voyage ?? (glassLake ? glassLakeVoyage() : createVoyage());
  const view=createView(el('vista'),v);
  let mode, controls, pilot, input={}, paused=false, lastSave=0, lastHUD=0;
  const emit=(name,detail) => events.dispatchEvent(new CustomEvent(name,{detail}));
  const app = {
    root,store,view,glassLake,
    get v() { return v; },
    get mode() { return mode; },
    get controls() { return controls; },
    get input() { return input; },
    get paused() { return paused; },
    get blocked() { return paused || !!app.panelName || document.hidden; },
    on(name,handler) {
      const call=e => handler(e.detail);
      events.addEventListener(name,call);
      return () => events.removeEventListener(name,call);
    },
    save,replace,act,clear,pause,setMode,
    registerMode(name,hooks) { modes.set(name,hooks); },
    render(scene,camera,options) { view.render(v,scene,camera,options); },
  };
  function save(replace=false) {
    const data=glassLake && !replace && mode==='surface' ? {...v,trip:app.city.pose} : v;
    const ok=store.save(data,{replace});
    const status=el('storage');
    status.hidden=ok;
    status.textContent=store.reason;
    el('voyage').toggleAttribute('data-unsaved',!ok);
    el('voyage').title=ok ? (glassLake?'Restart Glass Lake · Saved separately':'Voyage · Saved locally') : store.reason;
    lastSave=v.flight.elapsed;
    return ok;
  }
  function replace(blueprint) {
    const next=glassLake ? glassLakeVoyage() : createVoyage(blueprint);
    const prior=v;
    v=next;
    const saved=save(true);
    if (!saved && (store.invalid || store.voyage)) {
      v=prior;
      app.notice(store.reason,true);
      return;
    }
    app.close();
    modes.get(mode).exit?.();
    mode=null;
    controls=pilotControls(v.flight,tick);
    pilot.reset();
    setMode(glassLake?'surface':'flight');
    pause(false);
    emit('replace',prior);
    app.notice(glassLake?'Glass Lake · North gate':'New voyage · '+v.flight.blueprint.name);
  }
  function clear() {
    input={};
    controls.clear();
    controls.cut();
    modes.get(mode)?.clear?.();
  }
  function pause(value=true) {
    paused=value;
    clear();
    pilot.refresh();
    if (value) save();
  }
  function setMode(next,data) {
    const target=modes.get(next);
    if (!target) throw new Error('Unknown view '+next);
    app.close();
    clear();
    modes.get(mode)?.exit?.();
    mode=next;
    root.dataset.mode=mode;
    view.enable(mode==='flight');
    target.enter?.(data);
    pilot.refresh();
    emit('mode',next);
  }
  function arrival() {
    clear();
    emit('arrival',v.here);
    app.notice(destinationName(v.here)+' orbit · '+(v.incident ? 'Alarm on board' : 'Autopilot holding'),!!v.incident);
  }
  function act(op,fields={}) {
    let result;
    try { result=performVoyage(v,{...fields,op}); }
    catch (error) { app.notice(error.message,true); return false; }
    if (op==='skip') arrival();
    if (['autopilot','depart','leave','sit','eva','board','drill'].includes(op)) clear();
    emit('action',{op,fields,result});
    pilot.refresh();
    save();
    return true;
  }
  function tick(raw) {
    const leg=v.transit, eva=v.flight.eva, incident=v.incident;
    const hooks=modes.get(mode);
    const allow=mode==='flight' && !v.autopilot && v.player.seated;
    input=app.blocked ? {} : hooks.step?.(raw,STEP) ?? (allow ? raw : {});
    stepVoyage(v,input);
    if (leg && !v.transit) { arrival(); save(); }
    if (eva && !v.flight.eva) { clear(); emit('board'); save(); }
    if (incident && !v.incident) { emit('repaired',incident); save(); }
    emit('step',STEP);
  }
  function frame(now) {
    if (!document.hidden) {
      if (!(paused || app.frozen)) controls.advance(now,mode==='flight');
      if (v.flight.elapsed-lastSave>=5) save();
      if (now-lastHUD>=90) { pilot.refresh(); lastHUD=now; }
      const {width,height}=view.resize();
      if (width && height) {
        view.update(v,input);
        emit('frame',{width,height});
        if (app.panelDraw) app.panelDraw(width,height);
        else modes.get(mode).draw(width,height);
        emit('afterDraw');
        root.dataset.ready='';
        el('loading').hidden=true;
      }
    }
    requestAnimationFrame(frame);
  }
  function start() {
    controls=pilotControls(v.flight,tick);
    installPanels(app);
    pilot=installPilot(app);
    app.registerMode('flight',{draw(width,height) {
      const floor=el('deck').offsetHeight+10+(el('steering').hidden ? 0 : el('steering').offsetHeight);
      view.draw(v,width,height,floor,el('mast').offsetHeight);
    }});
    setMode('flight');
    if (!glassLake) {
      if (store.voyage) app.notice('Resumed · '+v.flight.blueprint.name,false,2400);
      save();
    }
    window.addEventListener('blur',clear);
    window.addEventListener('pagehide',() => { clear(); save(); });
    document.addEventListener('visibilitychange',() => {
      clear();
      if (document.hidden) save();
    });
    if (!glassLake && location.hash==='#voyage') {
      history.replaceState(null,'',location.pathname+location.search);
      // Restoring an unseated player switches modes and closes open panels.
      // Show the Shipyard picker after all mode installers have run.
      queueMicrotask(() => app.open('voyage'));
    }
    requestAnimationFrame(frame);
  }
  start();
  return app;
}

export let app;
try {
  app=createBridge();
  if (!app.glassLake) {
    installAboard(app);
    installCrew(app);
    installColonies(app);
    installPorts(app);
    installStellar(app);
  }
  installCities(app);
  if (app.glassLake) {
    installJournal(app);
    app.setMode('surface');
    installTripReplay(app);
  } else {
    installContact(app);
    installArchive(app);
    installJournal(app);
    installClouds(app);
  }
} catch (error) {
  el('loading').querySelector('span').textContent='Unable to open Universe. Check WebGL 2 and reload.';
  console.error(error);
}
