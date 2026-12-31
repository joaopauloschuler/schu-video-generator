import { aircraftPad } from './universe-pilot.mjs';
import { button, el, kW, node, reading } from './yard-ui.mjs';
import { discovery, evolution } from './universe-journal.mjs';
import { cloudFlight, followGrazer, grazerRange, LINEAGE, plumeBearing, OBSERVE_SECONDS, steerClouds, stepClouds } from './universe-cloud-flight.mjs';
import { cloudView } from './universe-cloud-view.mjs';

const controls={KeyG:'cloudFollow',KeyN:'cloudNext',KeyJ:'cloudJets',KeyV:'cloudLook',Escape:'cloudOrbit'};

function cloudHUD(app,visit) {
  const hud=node('section');
  hud.id='cloudHUD';
  const head=node('div','','cloudHead'),mission=node('div','','cloudMission');
  const goal=node('strong'),target=node('b');
  const title=node('div','','overline'),current=node('b','','cloudCurrent');
  mission.append(title,goal,target);
  const foot=node('div','','cloudFoot'),actions=node('div','','cloudActions');
  const pad=node('div','','cloudPads');
  const gauges=node('div','','cloudGauges'),field=node('b'),air=node('span');
  const drive=node('span','','overline');
  function key(id,label,action,glyph,title) {
    const item=button(label,()=>{if (!app.blocked) action(visit.state);},glyph,title);
    item.id='cloud'+id;
    return item;
  }
  const orbit=key('Orbit','Orbit',visit.leave,'undo','Return to orbit (Esc)');
  const follow=key('Follow','Follow',s=>{
    if (s.follow) s.follow=false;
    else followGrazer(s);
  },'focus','Follow selected grazer (G)');
  const next=key('Next','Next',s=>{
    followGrazer(s,(s.target+1)%s.herd.length);
  },'turn','Follow the next grazer (N)');
  const jets=key('Jets','Jets',s=>s.jets=!s.jets,'pulse','Toggle noisy jets or silent lift (J)');
  const look=key('Look','Close view',s=>s.close=!s.close,'eye','Toggle view from skiff (V)');
  const hint=node('span','W/S pitch · A/D bank · Q/E yaw · +/− thrust · Z move','cloudHint');
  const refreshPad=aircraftPad(app,pad,()=>visit.state,true);
  const tools=node('div','','cloudTools');
  gauges.append(drive,field,air,current);
  tools.append(orbit);
  head.append(mission,tools);
  actions.append(follow,next,jets,look);
  foot.append(pad,gauges,hint,actions);
  hud.append(head,foot);

  function refresh() {
    refreshPad();
    const s=visit.state,g=s.herd[s.target], {range,lookTurn}=grazerRange(s);
    const entry=discovery(app.v,LINEAGE);
    title.textContent='Saturn  /  '+(entry?.name??'Sky grazers');
    current.hidden=!entry?.studied;
    if (!current.hidden) {
      const bearing=plumeBearing(s);
      const arrow=Math.abs(bearing.turn)<.23?'↑':bearing.turn<0?'←':'→';
      current.textContent='Spore plume '+arrow+' '+Math.round(bearing.range)+' m';
    }
    const adult=s.observed.adult<OBSERVE_SECONDS,calf=s.observed.calf<OBSERVE_SECONDS;
    const selection=g.young?'calf':'adult';
    const wanted=s.observed[selection]<OBSERVE_SECONDS?selection:adult?'adult':'calf';
    const elapsed=Math.floor(s.observed[wanted]);
    goal.textContent=s.jets?'Jets scare the herd · Tap Jets to quiet':
      s.edge?'Storm wall · Follow to turn back':
      !adult&&!calf?'Adult and calf feeding observed':
      selection!==wanted?'Next · Watch '+(wanted==='calf'?'a calf':'an adult')+' feed':
      range>43 && !s.follow?'Follow to watch feeding':
      'Watch '+(wanted==='calf'?'a calf':'an adult')+' feed · '+elapsed+'/'+OBSERVE_SECONDS+' s';
    const arrow=Math.abs(lookTurn)<.24?'':lookTurn<0?'← ':'→ ';
    target.textContent=arrow+(g.young?'Calf':'Adult')+' · '+g.behavior+' · '+Math.round(range)+' m';
    const c=s.flight.readings.contra;
    drive.textContent=s.jets?'Cirrus  /  Methalox':'Cirrus  /  Contraentropic';
    field.textContent=s.jets?'Jets · '+Math.ceil(s.flight.fuelKg[s.tank])+' kg left':
      'Silent · '+kW(c.outputKW,0)+' · '+reading(100*c.relief)+'% lift';
    const band=s.air.heat>.44?'Updraft':s.air.temperatureK<267?'Cool hollow':'Cloud belt';
    air.textContent=band+' · '+Math.round(s.air.temperatureK)+' K · '+Math.round(Math.hypot(s.vx,s.vy,s.vz))+' m/s · '+Math.round(s.throttle*100)+'%';
    for (const [key,value] of [[follow,s.follow],[jets,s.jets],[look,s.close]]) {
      key.setAttribute('aria-pressed',String(value));
    }
    follow.classList.toggle('primary',!s.follow);
    jets.disabled=s.flight.fuelKg[s.tank]<.001;
  }
  return {hud,refresh,tools};
}

function bindSkiff(app,visit) {
  const {canvas}=app.view;
  const active=()=>app.mode==='clouds' && !app.blocked;
  let drag,tap;
  document.addEventListener('keydown',e=>{
    if (!active() || e.defaultPrevented || e.altKey || e.metaKey || e.ctrlKey || e.isComposing ||
        e.target.closest('dialog,select,input,textarea,[contenteditable]')) return;
    if (!controls[e.code]) return;
    e.preventDefault();
    if (e.repeat) return;
    el(controls[e.code]).click();
  });
  canvas.addEventListener('pointerdown',e=>{
    if (!active() || e.button || drag) return;
    drag=tap=e;
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener('pointermove',e=>{
    if (!active() || e.pointerId!==drag?.pointerId) return;
    if (tap && Math.hypot(e.clientX-tap.clientX,e.clientY-tap.clientY)<6) return;
    tap=null;
    const rate=2.42/Math.min(canvas.clientWidth,canvas.clientHeight);
    steerClouds(visit.state,(e.clientX-drag.clientX)*rate,(drag.clientY-e.clientY)*rate);
    drag=e;
  });
  canvas.addEventListener('pointerup',e=>{
    if (!active() || e.pointerId!==tap?.pointerId) return;
    const {width,height,left,top}=canvas.getBoundingClientRect();
    let best=.1*Math.min(width,height);
    visit.view.subjects.forEach(({projected:p},i)=>{
      const gap=Math.hypot((p.x+1)*width*.5+left-e.clientX,(1-p.y)*height*.5+top-e.clientY);
      if (p.z>1 || p.z< -1 || gap>=best) return;
      followGrazer(visit.state,i);
      best=gap;
    });
  });
  const clear=()=>{tap=drag=null;};
  canvas.addEventListener('lostpointercapture',e=>{if (e.pointerId===drag?.pointerId) clear();});
  return clear;
}

/** A sortie never moves the orbital player. Departure and alarms recall the tender. */
export function installClouds(app) {
  const {canvas}=app.view;
  const visit=app.clouds={leave:()=>app.setMode(app.v.player.seated?'flight':'aboard')};
  const ui=cloudHUD(app,visit);
  const clear=bindSkiff(app,visit);
  let original,last,unmount,month;
  const local=()=>app.v.here==='saturn' && !app.v.transit && !app.v.incident && !app.v.flight.eva;
  const station=app.action('clouds','Expedition',()=>{
    if (!local() || !['flight','aboard'].includes(app.mode)) return;
    app.setMode('clouds');
    app.pause(false);
  },'focus');
  station.title='Fly a Cirrus skiff among Saturn’s sky grazers';
  el('stations').querySelector('[data-station=navigation]').after(station);
  function refresh() {
    if (app.mode==='clouds' && !local()) visit.leave();
    station.hidden=!local() || !['flight','aboard'].includes(app.mode);
  }
  for (const event of ['mode','arrival','action','replace','repaired','board']) app.on(event,refresh);
  refresh();
  app.registerMode('clouds',{
    enter() {
      original=canvas.getAttribute('aria-label');
      canvas.setAttribute('aria-label','Cloud skiff. Tap an animal to follow or drag to steer. G follows, J switches jets.');
      visit.state=cloudFlight();
      visit.view=cloudView(visit.state);
      month=null;
      unmount=app.survey.mount({
        host:ui.tools,leave:visit.leave,
        frame:()=>({
          camera:visit.view.camera,subjects:visit.view.subjects,
          target:visit.view.subjects[visit.state.target],obstacles:[visit.view.skiff.object],
          location:'Saturn · Storm belt',guide:'Follow to aim',hint:'Use Follow and Close view to frame the grazer.',
        }),
      });
      el('modeHUD').append(ui.hud);
      app.notice('');
      last=-1;
    },
    clear,
    step(input,dt) {stepClouds(visit.state,input,dt);},
    draw(width,height) {
      if (month!==app.v.genesis.month) {
        month=app.v.genesis.month;
        visit.view.evolve(evolution(LINEAGE,month));
      }
      visit.view.draw(app.view.renderer,width/height);
      ui.hud.style.top=el('mast').offsetHeight+'px';
      if (visit.state.elapsed-last>.095) {
        ui.refresh();
        last=visit.state.elapsed;
      }
    },
    exit() {
      unmount();
      ui.hud.remove();
      canvas.setAttribute('aria-label',original);
      visit.view.dispose();
      visit.state=visit.view=null;
    },
  });
}
