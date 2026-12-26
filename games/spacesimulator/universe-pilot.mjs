import { button, el, icon, node, number } from './yard-ui.mjs';
import { DESTINATIONS, shipStatus } from './universe-voyage.mjs';
import { calendar, crossing, guidance } from './universe-bearing.mjs';

const holds = [
  ['KeyA','Left'],['KeyW','Fwd'],['KeyR','Up'],
  ['KeyQ','Bank L'],['ArrowUp','Pitch +','↑'],['KeyE','Bank R'],
  ['KeyD','Right'],['KeyS','Back'],['KeyF','Down'],
  ['ArrowLeft','Yaw L','←'],['ArrowDown','Pitch −','↓'],['ArrowRight','Yaw R','→'],
];

function write(id,value) {
  const tag=el(id);
  if (tag.textContent!==value) tag.textContent=value;
}

export function installPilot(app) {
  const {view} = app, lens = el('view');
  for (const element of document.querySelectorAll('[data-icon]')) element.prepend(icon(element.dataset.icon));
  const manual = () => app.mode==='flight' && app.v.player.seated && !app.v.autopilot;
  const live = () => manual() && !app.blocked;
  const codes = new Set(['KeyB','Equal','Minus']);
  for (const [code,text,key=code.at(-1)] of holds) {
    codes.add(code);
    const pad=button(text,null,null,text+' ('+key+')');
    pad.prepend(node('kbd',key));
    pad.dataset.hold=code;
    el('steering').append(pad);
  }
  for (const pad of document.querySelectorAll('[data-hold]')) {
    pad.onpointerdown=e => {
      if (e.button || !live()) return;
      pad.setPointerCapture(e.pointerId);
      app.controls.press(e.pointerId,pad.dataset.hold);
    };
    pad.onpointercancel=pad.onlostpointercapture=pad.onpointerup=e => app.controls.release(e.pointerId);
    pad.oncontextmenu=e => e.preventDefault();
    pad.onclick=e => { if (!e.detail && live()) app.controls.press(null,pad.dataset.hold); };
  }
  function showPads(value) {
    el('steering').hidden=!value;
    el('pads').setAttribute('aria-expanded',String(value));
  }
  function setLens(value) {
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
  el('assist').onclick=() => { app.controls.assist=!app.controls.assist; refresh(); };
  el('autopilot').onclick=() => {
    if (app.act('autopilot')) app.notice(app.v.autopilot ? 'Autopilot · Holding attitude' : 'Manual flight');
  };
  el('skip').onclick=() => { if (app.act('skip')) app.close(); };
  el('objective').onclick=() => {
    const next=guidance(app.v,app.hasPanel,app.suggest);
    app.open(next.panel,next);
  };
  document.addEventListener('keyup',e => app.controls.release(e.code));
  document.addEventListener('keydown',e => {
    if (e.defaultPrevented || e.isComposing || e.altKey || e.metaKey || e.ctrlKey ||
        app.panelName || e.target.closest('textarea,select,input,[contenteditable],dialog')) return;
    const actions = { KeyP:'pause', Slash:'help' };
    if (app.mode==='flight') Object.assign(actions,{Home:'home',KeyX:'cut'});
    if (actions[e.code]) {
      e.preventDefault();
      if (!e.repeat) el(actions[e.code]).click();
    } else if (app.mode==='flight' && e.code==='KeyV') {
      e.preventDefault();
      if (!e.repeat) setLens(lens.options[(lens.selectedIndex+1)%lens.options.length].value);
    } else if (app.mode==='flight' && codes.has(e.code)) {
      e.preventDefault();
      if (e.repeat || app.blocked) return;
      if (manual()) app.controls.press(e.code,e.code);
      else app.notice(app.v.transit ? 'Autopilot is flying this crossing.' : 'Switch off autopilot for manual flight.');
    }
  });
  function refresh() {
    const {v,controls} = app, f=v.flight, ready = live();
    const t = v.transit, pilot = v.autopilot;
    const current = DESTINATIONS[v.here], target = DESTINATIONS[t?.to];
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
    for (const id of ['assist','brake','cut','throttle','pads']) el(id).disabled=!ready;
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
  return { refresh,reset() { setLens('orbit'); view.home(); showPads(false); } };
}
