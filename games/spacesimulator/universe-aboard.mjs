import { el,node,button } from './yard-ui.mjs';
import { hullOf,crossDoor,destinationName } from './universe-voyage.mjs';
import { bearings } from './universe-bearing.mjs';
import { cabinView } from './universe-cabins.mjs';
import { installDirectory } from './universe-directory.mjs';
import { look,face,grab,drift,guide,follow,gravity,boardRing,walkRing,ridingLift } from './universe-walk.mjs';

function throughWindow(app,room) {
  const p=app.v.player;
  const normal=room.windows[0]?.normal ?? room.doors[0]?.normal ?? room.forward;
  face(p,normal);
  if (normal[2]===-1 && room.windows.length) {
    const canvas=app.view.canvas;
    const aspect=canvas.clientWidth/canvas.clientHeight || 1;
    const {planet}=bearings(aspect);
    const yaw=Math.atan2(-planet.x,-planet.z);
    p.yaw=yaw*(aspect<1 ? 1:.65);
    p.pitch=Math.asin(planet.y)-.05;
    p.offset=[.14,.103,0];
  }
}

function hud(app,actions) {
  const box=node('section');
  box.id='aboardHUD';
  function control(id,text,run,icon,title) {
    return Object.assign(button(text,run,icon,title),{id});
  }
  const location=control('module','',() => app.open('module'),'pulse','Inspect module (I)');
  const name=node('strong'), info=node('span');
  const label=node('span');
  label.append(info,name);
  location.append(label);
  const journey=control('passage','',() => app.open('navigation'),null,'Crossing details and skip');
  const head=node('div','','compass');
  head.append(location,journey);
  const hint=node('span','Drag or arrows to look · WASD move · R / F rise or dive · B brake','walkHint');
  const pad=node('div','','walkPads');
  for (const [code,symbol,text] of [
    ['KeyA','←','Left'],['KeyW','↑','Forward'],['KeyD','→','Right'],
    ['KeyS','↓','Back'],['KeyR','Up','Rise'],['KeyF','Down','Descend'],
  ]) {
    const key=button(symbol,null,null,text+' ('+code.at(-1)+')');
    key.dataset.walk=code;
    key.onpointerdown=e => {
      if (e.button || app.blocked) return;
      key.setPointerCapture(e.pointerId);
      app.controls.press(e.pointerId,code);
    };
    key.onpointerup=key.onlostpointercapture=key.onpointercancel=e => app.controls.release(e.pointerId);
    key.oncontextmenu=e => e.preventDefault();
    key.onclick=e => { if (!e.detail && !app.blocked) app.controls.press(null,code); };
    pad.append(key);
  }
  const tools=node('div','','walkTools');
  const rooms=control('rooms','Rooms',() => app.open('rooms'),'box','Choose a room (M)');
  rooms.className='primary';
  const grip=control('grip','',actions.grip,null,'Push off or grab a handrail (G)');
  const brake=control('stopWalk','Brake',actions.brake,null,'Stop (B)');
  const spin=control('spin','',actions.spin,null,'Ride the gravity lift');
  const helm=control('returnHelm','Helm',actions.helm,'undo','Return to helm (H)');
  const pads=control('walkKeys','Move',() => {
    box.classList.toggle('toggleKeys');
    pads.setAttribute('aria-expanded',String(pad.offsetWidth>0));
  },'move','Show or hide movement buttons');
  const progress=control('guided','',actions.brake,null,'Stop following route');
  const system=node('div','','walkSystem');
  const controls=node('div','','walkControls');
  system.append(spin,progress);
  tools.append(pads,grip,brake,rooms,helm);
  controls.append(system,pad,hint,tools);
  box.append(head,controls);
  function write(tag,value) {
    if (tag.textContent!==value) tag.textContent=value;
  }
  function update(hull,trip,ascending) {
    const {player:p,transit}=app.v, room=hull.byId.get(p.room);
    const speed=Math.hypot(...p.velocity);
    box.classList.toggle('spin',p.ring);
    const mode=p.ring?(gravity(p)/9.81).toFixed(2)+' g':'Zero G';
    write(name,p.ring?'Gravity deck':room.name);
    write(info,'Deck '+room.deck+' · '+mode+' · '+speed.toFixed(1)+' m/s');
    journey.hidden=!transit;
    if (transit) write(journey,destinationName(transit.to)+' · Skip →');
    grip.title=p.ring?'Jump (G)':'Grab a rail or push off (G)';
    write(grip,p.ring?'Jump':speed>.001?'Grab':'Push');
    spin.hidden=room.type!=='ring' || ascending || !!trip;
    write(spin,p.ring?'Return to hub':'Ride to gravity deck');
    progress.hidden=!trip && !ascending;
    if (!progress.hidden) write(progress,(trip ? hull.byId.get(trip.to).name:'Lift to hub')+' · Stop');
    write(hint,p.ring ? 'Drag to look · WASD walk · G jump':'Drag or arrows to look · WASD move · R / F rise or dive · B brake');
  }
  return {box,update};
}

export function installAboard(app) {
  let view,hull,trip,ascending=false,drag;
  const active=() => app.mode==='aboard' && !app.blocked;
  function cancel() {
    trip=null;
    ascending=false;
  }
  function brake() {
    if (!active()) return;
    cancel();
    const p=app.v.player;
    if (p.ring) p.velocity[0]=p.velocity[2]=0;
    else p.velocity.fill(0);
  }
  function spin() {
    if (!active()) return;
    const p=app.v.player;
    if (hull.byId.get(p.room).type!=='ring') return;
    cancel();
    if (p.ring) ascending=true;
    else boardRing(p);
    app.save();
  }
  function grip() {
    if (!active()) return;
    cancel();
    grab(app.v.player);
  }
  function sit() {
    if (app.act('sit')) app.setMode('flight');
  }
  function enter() {
    if (app.mode==='aboard') return true;
    if (app.mode!=='flight' || app.v.flight.eva) return false;
    if (app.v.player.seated) {
      if (!app.act('leave')) return false;
      const ship=hullOf(app.v);
      throughWindow(app,ship.byId.get(ship.root));
      app.save();
    }
    app.setMode('aboard');
    return true;
  }
  function go(to,seat=false,arrived) {
    if (!enter()) return false;
    app.close();
    app.pause(false);
    const {player:p,closed}=app.v;
    const path=guide(hull,p,to,closed);
    if (!path) {
      app.notice('Bulkheads sealed. Reopen them from the crew station.',true);
      return false;
    }
    if (seat && p.room===hull.root && !p.ring) {
      sit();
      return true;
    }
    path.seat=seat;
    path.arrived=arrived;
    trip=path;
    ascending=p.ring;
    if (!p.ring) p.velocity.fill(0);
    return true;
  }
  const helm=() => go(hull.root,true);
  const ui=hud(app,{grip,brake,spin,helm});
  installDirectory(app);
  app.aboard={enter,go,brake,get guiding(){return !!trip;},get view(){return view;}};
  const station=app.action('aboard','Aboard',() => {
    if (app.mode==='aboard') app.open('rooms');
    else if (enter()) app.pause(false);
  },'eye');
  app.on('mode',mode => {
    station.hidden=!['flight','aboard'].includes(mode);
    station.setAttribute('aria-pressed',String(mode==='aboard'));
  });
  const canvas=app.view.canvas, original=canvas.getAttribute('aria-label');
  canvas.addEventListener('pointerdown',e => {
    if (!active() || e.button || drag) return;
    drag=e;
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener('pointermove',e => {
    if (!active() || e.pointerId!==drag?.pointerId) return;
    const gain=3.25/Math.min(canvas.clientWidth,canvas.clientHeight);
    look(app.v.player,(drag.clientX-e.clientX)*gain,(drag.clientY-e.clientY)*gain);
    drag=e;
  });
  for (const type of ['pointerup','pointercancel','lostpointercapture']) canvas.addEventListener(type,e => {
    if (e.pointerId===drag?.pointerId) drag=null;
  });
  const actions={KeyH:helm,KeyG:grip,KeyI:() => app.open('module'),KeyM:() => app.open('rooms')};
  document.addEventListener('keydown',e => {
    if (!active() || e.defaultPrevented || e.isComposing || e.altKey || e.metaKey || e.ctrlKey ||
        e.target.closest('textarea,select,input,[contenteditable],dialog')) return;
    if (actions[e.code]) {
      e.preventDefault();
      if (!e.repeat) actions[e.code]();
    } else if (/^(Key[WASDRFB]|Arrow(Up|Down|Left|Right))$/.test(e.code)) {
      e.preventDefault();
      if (!e.repeat) app.controls.press(e.code,e.code);
    }
  });
  function step(input,dt) {
    const {v}=app, p=v.player;
    if (input.right || input.up || input.forward || input.brake) cancel();
    look(p,-input.yaw*dt*2.6,input.pitch*dt*2.6);
    if (p.ring) {
      if (!walkRing(p,input,dt,ascending)) return;
      ascending=false;
      app.save();
    }
    if (trip) {
      const move=follow(hull,p,trip,v.closed,dt);
      if (move.blocked) {
        cancel();
        app.notice('Route sealed.',true);
      } else if (move.arrived) {
        const {seat,arrived}=trip;
        cancel();
        if (seat) sit();
        else {
          if (p.room===hull.root) throughWindow(app,hull.byId.get(p.room));
          arrived?.();
          app.save();
        }
      } else if (move.to) crossDoor(v,move.to,p.offset);
    } else {
      const to=drift(p,hull.byId.get(p.room),v.closed,input,dt);
      if (to) crossDoor(v,to,p.offset);
    }
  }
  app.registerMode('aboard',{
    enter() {
      hull=hullOf(app.v);
      ascending=ridingLift(app.v.player);
      view=cabinView(hull);
      canvas.setAttribute('aria-label','First person. Drag or use arrow keys to look. M opens the deck guide.');
      el('modeHUD').append(ui.box);
      ui.update(hull,trip,ascending);
    },
    clear() { drag=null; },
    step,
    draw(width,height) {
      ui.box.style.top=el('mast').offsetHeight+'px';
      ui.update(hull,trip,ascending);
      view.update(app.v,width,height);
      app.aboard.decorate?.(view);
      app.render(view.scene,view.camera,{local:true});
    },
    exit() {
      cancel();
      canvas.setAttribute('aria-label',original);
      ui.box.remove();
      view.dispose();
      view=null;
    },
  });
  if (!app.v.player.seated && !app.v.flight.eva) app.setMode('aboard');
}
