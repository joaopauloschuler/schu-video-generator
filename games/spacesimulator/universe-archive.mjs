import { button, el, node } from './yard-ui.mjs';
import { GLYPHS } from './universe-signal.mjs';
import { mark } from './universe-radio.mjs';
import { look } from './universe-walk.mjs';
import { MACHINES, followGallery, galleryRoute, hintFor, nearby, targetMachine, walkGallery } from './universe-vault.mjs';
import { galleryView } from './universe-gallery.mjs';
import { installCouncil } from './universe-council.mjs';
import { installPulse } from './universe-mirror.mjs';

function named(id,text,action,icon) {
  return Object.assign(button(text,action,icon),{id});
}

function label(b,text) {
  if (b.textContent===text) return;
  b.textContent=b.title=text;
  b.setAttribute('aria-label',text);
}

function write(el,value) {
  if (el.textContent!==value) el.textContent=value;
}

function map() {
  const plan=node('div','','vaultMap'),arrow=node('i');
  plan.setAttribute('aria-hidden','true');
  function position(obj,x,z) {
    obj.style.left=50+x*3+'%';
    obj.style.top=50+z*3+'%';
  }
  const pins=MACHINES.map(({x,z},i)=>{
    const glyph=mark(i+1);
    position(glyph,x,z);
    plan.append(glyph);
    return glyph;
  });
  plan.append(arrow);
  return {plan,draw(a) {
    position(arrow,a.x,a.z);
    arrow.style.rotate=-a.yaw+'rad';
    pins.forEach((p,i)=>p.style.color=i===Math.min(a.stage,2)?'var(--amber)':i<a.stage?'var(--cyan)':'var(--muted)');
  }};
}

function controls(app) {
  const pad=node('div','','vaultPad');
  const toggle=named('vaultMove','Move',()=>{
    pad.classList.toggle('invert');
    toggle.setAttribute('aria-expanded',String(!!pad.offsetWidth));
  },'move');
  for (const [key,arrow,title] of [['A','←','Left'],['W','↑','Forward'],['S','↓','Back'],['D','→','Right']]) {
    const b=button(arrow,null,null,title+' ('+key+')');
    const code='Key'+key;
    b.dataset.gallery=code;
    b.onpointerdown=e=>{
      if (e.button || app.blocked) return;
      b.setPointerCapture(e.pointerId);
      app.controls.press(e.pointerId,code);
    };
    b.onpointercancel=b.onlostpointercapture=b.onpointerup=e=>app.controls.release(e.pointerId);
    b.oncontextmenu=e=>e.preventDefault();
    b.onclick=e=>{ if (!e.detail && !app.blocked) app.controls.press(null,code); };
    pad.append(b);
  }
  return {pad,toggle};
}

function hud(app,leave,guide) {
  const pane=node('section'),top=node('div','','ringHeader'),title=node('div');
  pane.id='archiveHUD';
  const name=node('h3'),goal=node('strong');
  const compass=map();
  const {pad,toggle}=controls(app);
  const tools=node('div','','vaultTools');
  tools.append(toggle,named('leaveArchive','Ship',leave,'undo'));
  title.append(name,goal,compass.plan);
  top.append(title,tools);
  const foot=node('div','','vaultFoot'),row=node('div','','vaultRow');
  const text=node('span'),result=node('b');
  text.setAttribute('role','status');
  const keys=node('div','','vaultKeys');
  for (const n of [1,2,3]) {
    const b=button(GLYPHS[n],()=>{
      if (!app.blocked) app.act('strike',{glyph:n});
    },null,GLYPHS[n]+' ('+n+')');
    b.dataset.rune=n;
    b.prepend(mark(n));
    keys.append(b);
  }
  const hint=named('archiveHint','Hint',()=>{if (!app.blocked) app.act('archiveHint');});
  const walk=named('archiveGuide','Walk',guide);
  const council=named('council','Answer the council',()=>{if (!app.blocked) app.open('council');});
  council.className='primary';
  row.append(walk,result,hint,council);
  foot.append(text,keys,row);
  pane.append(top,pad,foot);
  let wrong=false;
  app.on('action',({op,result})=>{
    if (op==='strike' || op==='archiveHint' || op==='archive') wrong=op==='strike' && !result;
  });
  function draw(travel) {
    const a=app.v.archive,here=nearby(a),target=targetMachine(a);
    const ready=here===target && !travel;
    const solved=a.stage===MACHINES.length;
    const signed=app.v.genesis.accord!=='none';
    const playing=ready && !solved;
    const distance=Math.round(Math.hypot(target.x-a.x,target.z-a.z));
    const status=here?.name ?? 'Meridian';
    write(name,status+' · '+a.stage+' / '+MACHINES.length);
    write(goal,ready?(solved?'Garden council':target.name+' machine'):
      target.side+' · '+target.name+' · '+distance+' m');
    keys.hidden=result.hidden=!playing;
    hint.hidden=!playing || a.hints===2;
    council.hidden=!ready || !solved;
    walk.classList.toggle('primary',!ready);
    label(walk,travel?'Stop':ready?'Face machine':'Walk to '+target.name);
    label(hint,a.hints?'Solution':'Hint');
    label(council,signed?'Review agreement':'Answer the council');
    let message;
    if (playing) {
      write(result,target.order.map((i,k)=>k<a.stroke?target.faces[i]:'·').join(' '));
      message=(wrong?'No match. ':'')+hintFor(a);
    } else if (ready && solved && signed) {
      message='The council’s answer is stored in the radio log.';
    } else if (here && here!==target && MACHINES.indexOf(here)>a.stage) {
      message=here.name+' is dark. Restore power at '+target.name+'.';
    } else if (a.stage && !travel) message=MACHINES[a.stage-1].discovery;
    else message=travel?'Following the light strips · Steer to take over':'WASD or Move to walk · Drag or arrows to look';
    write(text,message);
    text.classList.toggle('danger',wrong && playing);
    compass.draw(a);
    const mast=el('mast').offsetHeight;
    pane.style.top=mast+'px';
    pane.style.setProperty('--controls',foot.offsetHeight+'px');
    return {top:mast+tools.offsetHeight+20,bottom:foot.offsetHeight+12};
  }
  return {pane,draw};
}

export function installArchive(app) {
  installCouncil(app);
  installPulse(app);
  const {canvas}=app.view;
  let view,drag,route,original;
  const active=()=>app.mode==='archive' && !app.blocked;
  function leave() {
    app.setMode(app.v.player.seated?'flight':'aboard');
    app.save();
  }
  function guide() {
    if (active()) route=route?null:galleryRoute(app.v.archive);
  }
  const ui=hud(app,leave,guide);
  app.panel('archive','Meridian archive',()=>{
    app.close();
    if (app.mode!=='archive' && app.act('archive')) {
      app.setMode('archive');
      app.pause(false);
    }
  });
  app.on('action',()=>{
    if (app.mode==='archive' && (app.v.transit || app.v.incident)) leave();
  });
  canvas.addEventListener('pointerdown',e=>{
    if (!active() || e.button || drag) return;
    canvas.setPointerCapture(e.pointerId);
    drag=e;
  });
  canvas.addEventListener('pointermove',e=>{
    if (!active() || e.pointerId!==drag?.pointerId) return;
    const gain=2.9/Math.min(canvas.clientWidth,canvas.clientHeight);
    route=null;
    look(app.v.archive,(drag.clientX-e.clientX)*gain,(drag.clientY-e.clientY)*gain);
    drag=e;
  });
  for (const type of ['pointerup','pointercancel','lostpointercapture']) canvas.addEventListener(type,e=>{
    if (e.pointerId===drag?.pointerId) drag=null;
  });
  document.addEventListener('keydown',e=>{
    if (!active() || e.defaultPrevented || e.isComposing || e.altKey || e.metaKey || e.ctrlKey ||
        e.target.closest('textarea,select,input,[contenteditable],dialog')) return;
    if (/^(Key[WASD]|Arrow(Left|Right|Up|Down))$/.test(e.code)) {
      e.preventDefault();
      if (!e.repeat) app.controls.press(e.code,e.code);
    } else if (!e.repeat) {
      const a=app.v.archive;
      if (e.code==='Escape') leave();
      if (/^Digit[123]$/.test(e.code) && !route && MACHINES[a.stage] && nearby(a)===MACHINES[a.stage]) {
        app.act('strike',{glyph:Number(e.code.at(-1))});
      }
    }
  });
  app.registerMode('archive',{
    enter() {
      original=canvas.getAttribute('aria-label');
      canvas.setAttribute('aria-label','Meridian archive. Follow the light strips with WASD. Turn with arrows or drag.');
      el('modeHUD').append(ui.pane);
      view=galleryView(app);
      ui.draw(false);
    },
    clear() { drag=null; },
    step(input,dt) {
      const a=app.v.archive;
      if (input.right || input.forward || input.yaw || input.pitch) route=null;
      if (!route) walkGallery(a,input,dt);
      else if (followGallery(a,route,dt)) {
        route=null;
        app.save();
      }
    },
    draw(width,height) {
      const {top,bottom}=ui.draw(!!route);
      view.draw(width,height,top,bottom);
    },
    exit() {
      route=null;
      canvas.setAttribute('aria-label',original);
      ui.pane.remove();
      view.dispose();
      view=null;
    },
  });
}
