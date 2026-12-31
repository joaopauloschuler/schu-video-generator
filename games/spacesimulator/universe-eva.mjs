import * as THREE from 'three';
import { button, el, node } from './yard-ui.mjs';
import { REACH, evaDistance, resolveHatch } from './yard-flight.mjs';
import { spacewalk } from './yard-spacewalk.mjs';
import { shipPicker } from './yard-viewport.mjs';
import { hullOf } from './universe-voyage.mjs';
import { face } from './universe-walk.mjs';
import { approachPath, suitInput, roomLabel, frameSuit } from './universe-response.mjs';
import { lockLink } from './universe-crew-panel.mjs';

function write(tag,text) {
  if (tag.textContent!==text) tag.textContent=text;
  if (tag.tagName==='BUTTON') {
    tag.title=text;
    tag.setAttribute('aria-label',text);
  }
}

function controls(app,actions) {
  const box=node('section');
  box.id='evaHUD';
  const top=node('div','','suitTop');
  const panel=node('div','','suitPanel');
  const select=node('select');
  select.id='evaTarget';
  select.setAttribute('aria-label','Target module');
  select.onchange=() => { actions.select(select.value); select.blur(); };
  const integrity=node('span'), tether=node('span');
  panel.append(select,integrity,tether);
  const zoom=node('div','','suitZoom');
  for (const [key,hint] of [['plus','Zoom in'],['minus','Zoom out'],['frame','Reset view']]) {
    zoom.append(button('',()=>actions.zoom(key),key,hint));
  }
  top.append(panel,zoom);
  const foot=node('div','','suitFoot'), tools=node('div','','suitTools');
  const action=(id,title,run)=>Object.assign(button(title,run),{id});
  const approach=action('approach','Approach',actions.approach);
  const repair=action('evaRepair','Repair',actions.repair);
  const reel=action('reel','Reel in',actions.reel);
  const board=action('board','Board',actions.board);
  const hint=node('span','Tap a module · Drag to orbit · WASD thrust · R / F rise or dive · T reel in','suitHint');
  const pad=node('div','','suitPads');
  for (const [letter,label] of [['A','Left'],['W','Fwd'],['D','Right'],['R','Up'],['S','Back'],['F','Down']]) {
    const key=button(label,null,null,label+' ('+letter+')');
    key.dataset.suit=letter;
    key.onpointerdown=e=>{
      if (e.button || app.blocked) return;
      key.setPointerCapture(e.pointerId);
      app.controls.press(e.pointerId,'Key'+letter);
    };
    key.onpointerup=key.onpointercancel=key.onlostpointercapture=e=>app.controls.release(e.pointerId);
    key.oncontextmenu=e=>e.preventDefault();
    key.onclick=e=>{ if (!e.detail && !app.blocked) app.controls.press(null,'Key'+letter); };
    pad.append(key);
  }
  tools.append(approach,repair,reel,board);
  foot.append(pad,hint,tools);
  box.append(top,foot);
  let hull;
  function update(target,reeling,moving) {
    const v=app.v, f=v.flight, range=evaDistance(f,target), home=evaDistance(f);
    if (hull!==hullOf(v)) {
      hull=hullOf(v);
      select.replaceChildren();
      for (const room of hull.rooms) select.add(new Option(roomLabel(room),room.id));
    }
    if (select.value!==target) select.value=target;
    const damaged=f.health[target]<1, near=range<=REACH;
    write(integrity,(damaged?'Damaged · ':'')+Math.floor(f.health[target]*100)+'% · '+range.toFixed(1)+' m'+
      (near?' · In reach':' · Reach '+REACH+' m'));
    integrity.classList.toggle('danger',damaged);
    write(tether,'Tether '+home.toFixed(1)+' / '+f.eva.tetherM.toFixed(1)+' m');
    board.disabled=home>REACH;
    repair.hidden=!damaged;
    repair.disabled=!near;
    approach.disabled=near && !moving;
    write(approach,moving?'Stop':near?'In reach':'Approach');
    write(reel,reeling?'Stop reel':'Reel in');
    const primary=reeling?reel:damaged?(near?repair:approach):board.disabled?reel:board;
    for (const b of tools.children) b.classList.toggle('primary',b===primary);
  }
  return {box,top,foot,update};
}

export function installEVA(app) {
  const {canvas,scene,ship}=app.view;
  const camera=new THREE.PerspectiveCamera(52,1,.045,4000);
  const pick=shipPicker(canvas,camera,ship);
  const active=()=>app.mode==='eva' && !app.blocked;
  let yaw,pitch,scale,suit,target,drag,cycle,reeling=false,path=[];
  const original=canvas.getAttribute('aria-label');

  function faceHatch() {
    const v=app.v, hatch=hullOf(v).byId.get(v.player.room).hatch;
    if (hatch) face(v.player,hatch.normal);
  }
  function start() {
    const {v}=app, id=v.player.room;
    if (app.mode!=='aboard' || v.transit || v.player.ring || resolveHatch(v.flight,id)?.id!==id) {
      app.notice('Visit a working hatch in orbit.',true);
      return;
    }
    app.close();
    app.pause(false);
    app.aboard.brake();
    v.player.offset.fill(0);
    faceHatch();
    cycle={id,time:0};
  }
  function board() {
    cycle=null;
    app.setMode('aboard');
    faceHatch();
    app.notice('Lock sealed · Back aboard');
  }
  app.on('board',board);
  app.on('step',dt=>{
    if (!cycle) return;
    const {player:p}=app.v;
    if (app.blocked || app.mode!=='aboard' || app.aboard.guiding || p.room!==cycle.id ||
        p.ring || Math.hypot(...p.velocity)>.01) {
      cycle=null;
      return;
    }
    faceHatch();
    cycle.time+=dt;
    if (cycle.time>=1.55) {
      cycle=null;
      if (app.act('eva')) app.setMode('eva');
    }
  });
  function animate(view) {
    const cell=view.cells.get(app.v.player.room);
    if (!cell?.lock) return;
    const t=cycle?.time ?? 0;
    cell.lock.rotation.z=1.57*THREE.MathUtils.smoothstep(t,0,.61);
    cell.lock.position.x=.946*THREE.MathUtils.smoothstep(t,.57,1.17);
    if (cycle) view.camera.translateZ(-1.06*THREE.MathUtils.smoothstep(t,.95,1.63));
  }
  app.eva={cycle:start,faceHatch,animate,get cycling(){return !!cycle;}};
  app.panel('eva','Spacewalk', (body,data)=>{
    if (app.v.transit) {
      body.append(node('p','Hatches unlock on arrival.'));
      return;
    }
    if (app.v.flight.eva) {
      body.append(button('Reel in and board',()=>{ app.close(); app.pause(false); reeling=true; },'undo'));
      return;
    }
    body.append(node('p','Cycle through a working hatch with your suit tethered. Reel in from anywhere, even during a blackout.'));
    lockLink(app,body,data?.id);
  });
  const stop=()=>{ path=[]; reeling=false; };
  function select(id) {
    stop();
    target=id;
    ship.select(id);
  }
  function zoom(key) {
    if (key==='frame') {
      const [x,y,z]=app.v.flight.eva.hatchFace;
      yaw=x?x*1.16:z<0?2.64:.71;
      pitch=y<0?-.41:.39;
      scale=1.09;
    } else scale=THREE.MathUtils.clamp(scale*(key==='plus'?.84:1.19),.48,4.5);
  }
  const ui=controls(app,{
    select,zoom,
    approach() {
      if (!active()) return;
      reeling=false;
      path=path.length?[]:approachPath(app.v,target);
    },
    reel() {
      if (!active()) return;
      path=[];
      reeling=!reeling;
    },
    board() { if (active() && app.act('board')) board(); },
    repair() { if (active() && app.act('repair',{id:target})) stop(); },
  });

  document.addEventListener('keydown',e=>{
    if (!active() || e.defaultPrevented || e.isComposing || e.altKey || e.metaKey || e.ctrlKey ||
        e.target.closest('textarea,select,input,[contenteditable],dialog')) return;
    if (/^Key[WASDRF]$/.test(e.code)) {
      e.preventDefault();
      if (!e.repeat) app.controls.press(e.code,e.code);
    } else if (e.code==='KeyT' || e.code==='Home') {
      e.preventDefault();
      if (!e.repeat) e.code==='Home'?zoom('frame'):el('reel').click();
    }
  });
  canvas.addEventListener('wheel',e=>{
    if (!active()) return;
    e.preventDefault();
    zoom(e.deltaY<0?'plus':'minus');
  },{passive:false});
  canvas.addEventListener('pointerdown',e=>{
    if (!active() || drag || e.button) return;
    canvas.setPointerCapture(e.pointerId);
    drag={e,yaw,pitch};
  });
  canvas.addEventListener('pointermove',e=>{
    if (!active() || drag?.e.pointerId!==e.pointerId) return;
    const gain=3.2/Math.min(canvas.clientWidth,canvas.clientHeight);
    yaw=drag.yaw+(drag.e.clientX-e.clientX)*gain;
    pitch=THREE.MathUtils.clamp(drag.pitch+(e.clientY-drag.e.clientY)*gain,-1.49,1.49);
  });
  canvas.addEventListener('pointerup',e=>{
    if (!active() || drag?.e.pointerId!==e.pointerId) return;
    const tap=Math.hypot(e.clientX-drag.e.clientX,e.clientY-drag.e.clientY)<6;
    drag=null;
    if (tap) {
      const hit=pick(e.clientX,e.clientY);
      if (hit) select(hit.id);
    }
  });
  canvas.addEventListener('lostpointercapture',e=>{ if (drag?.e.pointerId===e.pointerId) drag=null; });

  app.registerMode('eva',{
    enter() {
      const v=app.v, f=v.flight;
      suit=spacewalk();
      scene.add(suit.rig);
      select(v.incident?.id ?? hullOf(v).rooms.find(r=>f.health[r.id]<1)?.id ?? f.eva.hatchId);
      zoom('frame');
      canvas.setAttribute('aria-label','EVA. Tap a module to select it or drag to orbit.');
      el('modeHUD').append(ui.box);
      ui.update(target,false,false);
    },
    clear() { drag=null; stop(); },
    step(input) {
      if (input.right || input.up || input.forward) reeling=false;
      return suitInput({...input,reel:reeling},yaw,app.v.flight.eva.position,path);
    },
    draw(width,height) {
      const f=app.v.flight;
      ship.select(target);
      const mast=el('mast').offsetHeight;
      ui.box.style.top=mast+'px';
      ui.update(target,reeling,!!path.length);
      frameSuit(camera,f,ship.parts.get(target).position.toArray(),yaw,pitch,scale,width,height,
        mast+ui.top.offsetHeight+14,ui.foot.offsetHeight+14);
      suit.update(f,app.input,ship,camera,target);
      app.render(scene,camera);
    },
    exit() {
      ship.select(null);
      ui.box.remove();
      canvas.setAttribute('aria-label',original);
      suit.rig.removeFromParent();
      suit.dispose();
      suit=null;
    },
  });
  if (app.v.flight.eva) app.setMode('eva');
}
