import { flightKeys as k, flightCode, flightAxes, flightHold, cameraArrow, cameraAxes } from './flight-keys.mjs';
import { addSteering, bindHold, showTranslation } from './pilot-deck.mjs';
import { cameraKeys } from './camera-controls.mjs';
import { button, el, icon, number } from './yard-ui.mjs';
import { destinationName, shipStatus } from './universe-voyage.mjs';
import { calendar, crossing, guidance } from './universe-bearing.mjs';

function write(id,value) {
  const tag=el(id);
  if (tag.textContent!==value) tag.textContent=value;
}

function bindPads(app,container,live) {
  const press=(source,code)=>{ if (live()) app.controls.press(source,code); };
  const release=source=>app.controls.release(source);
  for (const pad of container.querySelectorAll('[data-hold]')) bindHold(pad,press,release);
}

/** The local skiff and city launch share the ship's pad, with speed buttons for the skiff. */
export function aircraftPad(app,pad,getPose,withSpeed=false) {
  addSteering(pad);
  const toggle=button('Move',()=>{
    if (app.blocked) return;
    const pose=getPose();
    app.clear();
    pose.translate=!pose.translate;
    refresh();
  },null,'Toggle translation (Z)');
  toggle.dataset.translateMode='';
  if (withSpeed) {
    for (const [code,label] of [[k.decrease,'−'],[k.increase,'+']]) {
      const key=button(label,null,null,code===k.decrease?'Decrease thrust':'Increase thrust');
      key.dataset.hold=code;
      pad.append(key);
    }
  }
  pad.append(toggle);
  bindPads(app,pad,()=>!app.blocked);
  function refresh() {
    showTranslation(toggle,pad,!!getPose().translate);
  }
  return refresh;
}

export function installPilot(app) {
  const {view} = app, lens = el('view');
  for (const element of document.querySelectorAll('[data-icon]')) element.prepend(icon(element.dataset.icon));
  const manual = () => app.mode==='flight' && app.v.player.seated && !app.v.autopilot;
  const live = () => manual() && !app.blocked;
  const camera=cameraKeys(view.orbit);
  addSteering(el('steering'),true);
  bindPads(app,document,live);
  const aircraft=()=>app.mode==='clouds' ? app.clouds.state :
    app.mode==='surface' && app.city.pose.view==='flight' ? app.city.pose : null;
  function readAircraft(held) {
    return {...flightAxes(held,aircraft().translate),...cameraAxes(held)};
  }
  function showPads(value) {
    el('steering').hidden=!value;
    el('pads').setAttribute('aria-expanded',String(value));
  }
  function setLens(value) {
    camera.clear();
    lens.value=value;
    view.setLens(value);
    el('tip').hidden=value!=='orbit';
    el('zoomIn').disabled=el('zoomOut').disabled=value!=='orbit';
  }
  el('zoomIn').onclick=() => view.zoom(1.18);
  el('zoomOut').onclick=() => view.zoom(1/1.18);
  el('home').onclick=() => { view.home(); setLens('orbit'); };
  lens.onchange=() => { setLens(lens.value); lens.blur(); };
  el('pause').onclick=() => app.pause(!app.paused);
  el('resume').onclick=() => app.pause(false);
  el('pads').onclick=() => showPads(el('steering').hidden);
  el('throttle').oninput=e => { if (live()) app.controls.setThrottle(e.target.valueAsNumber/100); };
  el('throttle').onpointerup=e => e.target.blur();
  el('cut').onclick=() => app.controls.cut();
  el('translate').onclick=() => { app.controls.toggleTranslation(); refresh(); };
  el('assist').onclick=() => { app.controls.assist=!app.controls.assist; refresh(); };
  el('autopilot').onclick=() => {
    if (app.act('autopilot')) app.notice(app.v.autopilot ? 'Autopilot · Holding attitude' : 'Manual flight');
  };
  el('skip').onclick=() => { if (app.act('skip')) app.close(); };
  el('objective').onclick=() => {
    const next=guidance(app.v,app.hasPanel,app.suggest);
    app.open(next.panel,next);
  };
  document.addEventListener('keyup',e => {
    camera.release(e.code);
    app.controls.release(e.code);
  });
  document.addEventListener('keydown',e => {
    if (e.defaultPrevented || e.isComposing || e.altKey || e.metaKey || e.ctrlKey ||
        app.panelName || e.target.closest('textarea,select,input,[contenteditable],dialog')) return;
    const code=flightCode(e.code), local=aircraft();
    const actions = {KeyP:'pause',Slash:'help'};
    if (app.mode==='flight') Object.assign(actions,{[k.home]:'home',[k.cut]:'cut',[k.translate]:'translate'});
    if (actions[code]) {
      e.preventDefault();
      if (!e.repeat) el(actions[code]).click();
    } else if (local && (flightHold(code) || cameraArrow(code) || [k.cut,k.home,k.translate].includes(code))) {
      e.preventDefault();
      if (e.repeat || app.blocked) return;
      if (code===k.translate) el('modeHUD').querySelector('[data-translate-mode]').click();
      else if (code===k.home) Object.assign(local,{orbit:0,pitch:0,zoom:1});
      else if (code===k.cut) {
        app.controls.cut();
        if (app.mode==='clouds') {
          local.follow=false;
          local.throttle=0;
        } else {
          const slider=el('launchThrottle');
          slider.value=0;
          slider.dispatchEvent(new Event('input'));
        }
      } else app.controls.press(e.code,code);
    } else if (app.mode==='flight' && cameraArrow(code)) {
      e.preventDefault();
      if (!e.repeat) camera.press(code);
    } else if (app.mode==='flight' && code==='KeyV') {
      e.preventDefault();
      if (!e.repeat) setLens(lens.options[(lens.selectedIndex+1)%lens.options.length].value);
    } else if (app.mode==='flight' && flightHold(code)) {
      e.preventDefault();
      if (e.repeat || app.blocked) return;
      if (manual()) app.controls.press(e.code,code);
      else app.notice(app.v.transit ? 'Autopilot is flying this crossing.' : 'Switch off autopilot for manual flight.');
    }
  });
  function refresh() {
    const {v,controls} = app, f=v.flight, ready = live();
    const t = v.transit, pilot = v.autopilot;
    const current = destinationName(v.here), target = destinationName(t?.to);
    write('flightState',t ? 'From '+current : 'In orbit');
    write('world',t ? target : current);
    write('calendar',calendar(v.genesis.month));
    write('shipName',f.blueprint.name.split(' • ')[0]);
    el('shipName').title=f.blueprint.name;
    const fuel=Object.values(f.fuelKg).reduce((n,q) => n+q,0);
    write('fuel',number(fuel,1)+' kg');
    write('speed',number(Math.hypot(...f.velocity),2)+' m/s');
    write('heat',Math.round(f.heat*100)+'%');
    el('heat').classList.toggle('danger',f.heat>.85);
    for (const id of ['assist','brake','cut','throttle','pads','translate']) el(id).disabled=!ready;
    showTranslation(el('translate'),el('steering'),controls.translate);
    el('autopilot').disabled=!!t || !v.player.seated || !shipStatus(v).helm;
    el('autopilot').setAttribute('aria-pressed',String(pilot));
    el('assist').setAttribute('aria-pressed',String(controls.assist));
    el('objective').hidden=!!t;
    el('journey').hidden=!t;
    if (!manual()) showPads(false);
    if (t) {
      const journey=crossing(v);
      write('destination',target+' · '+journey.remaining+' s');
      el('progress').value=journey.progress;
    } else {
      const next=guidance(v,app.hasPanel,app.suggest);
      write('objectiveText',next.title);
    }
    const amount=Math.round(controls.throttle*100);
    write('percent',amount+'%');
    el('throttle').value=String(amount);
    el('resume').hidden=!app.paused;
    const label=app.paused ? 'Resume' : 'Pause';
    el('pause').setAttribute('aria-label',label);
    el('pause').title=label+' (P)';
    el('pause').querySelector('path').setAttribute('d',app.paused ? 'M6 4L18 12 6 20Z' : 'M8 5v14M16 5v14');
  }
  return { refresh,camera,advance(now) {
    camera.advance(now);
    if (!app.paused && !app.frozen) app.controls.advance(now,app.mode==='flight',aircraft() ? readAircraft : undefined);
  },reset() { setLens('orbit'); view.home(); showPads(false); } };
}
