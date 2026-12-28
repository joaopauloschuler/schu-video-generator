import { button, el, node } from './yard-ui.mjs';
import { DOCKED, SHUTTERS } from './universe-signal.mjs';
import { aperture, approach, shadow, steer } from './universe-approach.mjs';
import { outerDock } from './universe-berth.mjs';
import { installRadio } from './universe-radio.mjs';

function control(id,label,run,icon) {
  return Object.assign(button(label,run,icon),{id});
}

function hud(app,leave) {
  const pane=node('section');
  pane.id='approachHUD';
  const top=node('div','','ringHeader');
  const title=node('div');
  const status=node('strong');
  status.setAttribute('role','status');
  title.append(node('h3','The Meridian · Ember'),status);
  top.append(title,control('leaveRing','Orbit',leave,'undo'));
  const foot=node('div','','ringConsole'), row=node('div','','ringKeys');
  // The pads are rebuilt at each shutter and on manual takeover. Keep capture
  // on their stable parent so a finger lifted after that still stops steering.
  row.onpointerup=row.onpointercancel=row.onlostpointercapture=e=>app.controls.release(e.pointerId);
  const course=node('div','','ringLane'), target=node('span'),ship=node('i');
  course.append(target,ship);
  const meters=node('div','','ringMeters');
  const thermal=node('b'),heat=node('progress');
  heat.setAttribute('aria-label','Shade sail heat');
  meters.append(thermal,heat);
  const hint=node('span');
  foot.append(hint,meters,course,row);
  pane.append(top,foot);

  let run,signal;
  function show() {
    row.replaceChildren();
    const {gate,reply}=signal;
    const docked=gate===DOCKED;
    function launch(guide) {
      if (app.blocked) return;
      if (guide) app.controls.clear();
      if (run.failure) run=approach(signal);
      run.guided=guide;
      run.running=true;
      show();
    }
    function pad(direction,key) {
      const b=button(direction,null,null,direction+' ('+key.at(-1)+')');
      b.dataset.steer=key;
      b.onpointerdown=e=>{
        if (e.button || app.blocked) return;
        row.setPointerCapture(e.pointerId);
        app.controls.press(e.pointerId,key);
      };
      b.oncontextmenu=e=>e.preventDefault();
      b.onclick=e=>{if (!e.detail && !app.blocked) app.controls.press(null,key);};
      return b;
    }
    const pull=gate===SHUTTERS;
    meters.hidden=course.hidden=pull || docked;
    if (docked) {
      status.textContent='Outer dock · Clamps sealed';
      hint.textContent='Air on the other side. The lights are repeating our reply.';
      if (app.hasPanel('archive')) {
        const enter=control('enterArchive','Enter the ring',()=>app.open('archive'),'up');
        enter.className='primary';
        row.append(enter);
      } else row.append(button('Return to orbit',leave,'undo'));
      return;
    }
    status.textContent=pull ? 'Docking beam' : 'Shutter '+(gate+1)+' / '+SHUTTERS+' · '+
      (reply==='open'?'Wide aperture':'Extra cooling');
    const guide=control('guideApproach',run.guided?'Take over':'Guide me',()=>launch(!run.guided),'focus');
    if (run.running) {
      hint.textContent=pull?'The beam is drawing us into the dock.':run.guided?
        'Guidance active · Steer to take over':'Stay in the blue shadow · A / D or arrows';
      if (!pull) row.append(pad('← Left','KeyA'),guide,pad('Right →','KeyD'));
    } else {
      hint.textContent=pull?'The beam has a hold on the ship.':run.failure?
        run.failure+' · Try again from the last safe rail.':'Steer into the blue shadow to cool the sail and clear the shutters.';
      const begin=control('beginApproach',run.failure?'Retry':gate?'Continue':'Fly approach',()=>launch(false),'up');
      begin.className='primary';
      row.append(begin);
      if (!pull) row.append(guide);
    }
  }
  function step(input) {
    const axis=Math.sign(input.right || input.yaw);
    if (axis && run.running && run.guided) {
      run.guided=false;
      show();
    }
    if (!run.running) return;
    if (steer(signal,run,axis)) {
      app.save();
      show();
    } else if (run.failure) show();
  }
  function update(width,height,view) {
    const goal=shadow(signal.gate,run.progress);
    const span=aperture(signal);
    const aligned=Math.abs(goal-run.x)<=span;
    pane.classList.toggle('stopped',!!run.failure);
    course.classList.toggle('aligned',aligned);
    target.style.left=(50+50*goal)+'%';
    target.style.width=span*100+'%';
    ship.style.left=(50+50*run.x)+'%';
    heat.value=run.heat;
    const heatLabel='Sail heat '+Math.round(run.heat*100)+'%';
    if (thermal.textContent!==heatLabel) thermal.textContent=heatLabel;
    meters.classList.toggle('danger',run.heat>.7);
    const topHeight=el('mast').offsetHeight;
    pane.style.top=topHeight+'px';
    view.draw(run,width,height,topHeight+top.offsetHeight,foot.offsetHeight);
  }
  return {pane,update,step,open(c) {
    signal=c;
    run=approach(c);
    show();
  }};
}

export function installContact(app) {
  installRadio(app);
  const leave=()=>app.setMode(app.v.player.seated?'flight':'aboard');
  const ui=hud(app,leave);
  const canvas=app.view.canvas;
  let view,label;
  app.panel('approach','The Meridian',()=>{
    app.close();
    if (app.mode!=='approach' && app.act('approach')) {
      app.setMode('approach');
      app.pause(false);
    }
  });
  const station=app.action('ring','Ring',()=>app.open('approach'),'turn');
  function refresh() {
    const {v}=app;
    station.hidden=v.here!=='ember' || !!v.transit || !!v.incident || !!v.flight.eva ||
      !['flight','aboard'].includes(app.mode);
  }
  for (const event of ['mode','arrival','action','replace','repaired','board']) app.on(event,refresh);
  refresh();
  app.on('action',()=>{
    if (app.mode==='approach' && (app.v.transit || app.v.incident)) leave();
  });
  document.addEventListener('keydown',e=>{
    if (app.mode!=='approach' || app.blocked || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.code==='Escape') leave();
    if (/^(Key[AD]|Arrow(Left|Right))$/.test(e.code)) {
      e.preventDefault();
      if (!e.repeat) app.controls.press(e.code,e.code);
    }
  });
  app.registerMode('approach',{
    enter() {
      label=canvas.getAttribute('aria-label');
      canvas.setAttribute('aria-label','Fly the broken ring. Match the blue shadow with A and D, or use guidance.');
      el('modeHUD').append(ui.pane);
      ui.open(app.v.contact);
      view=outerDock(app);
    },
    step:ui.step,
    draw(width,height) { ui.update(width,height,view); },
    exit() {
      ui.pane.remove();
      canvas.setAttribute('aria-label',label);
      view.dispose();
      view=null;
    },
  });
}
