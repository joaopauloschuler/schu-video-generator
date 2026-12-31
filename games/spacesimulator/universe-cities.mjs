import { aircraftPad } from './universe-pilot.mjs';
import { button,node,el,number } from './yard-ui.mjs';
import { calendar } from './universe-bearing.mjs';
import { DESTINATIONS } from './universe-voyage.mjs';
import { WORKS,TARGETS,mirrorFootprint } from './universe-stellar.mjs';
import { INLET,STOPS } from './universe-surface.mjs';
import { cityPlan, DUSK_LENGTH } from './universe-city-plan.mjs';
import { cityControls, cityView } from './universe-city-view.mjs';
import { CONCOURSE } from './universe-city-life.mjs';
import { cityDoors } from './universe-city-doors.mjs';
import { seaControls } from './universe-sea-controls.mjs';
import { cancelSprint } from './universe-rover.mjs';
import { roverControls } from './universe-rover-controls.mjs';
import { launchPose } from './universe-ascent.mjs';
import { ascentControls } from './universe-ascent-controls.mjs';
import { ascentView } from './universe-ascent-view.mjs';
import { elevatorControls } from './universe-elevator-controls.mjs';
import { elevatorView } from './universe-elevator-view.mjs';
import { ENDINGS } from './universe-council.mjs';
import { resumeTrip } from './universe-trip.mjs';

function cityHUD(app,visit,controls) {
  const hud=node('section'),title=node('div','','cityTitle'),head=node('div','','cityHead');
  hud.id='cityHUD';
  const location=node('div','','overline'),name=node('h1'),facts=node('span'),climate=node('span');
  title.append(location,name,facts,climate);
  const leave=button(app.glassLake?'Missions':'Ship',()=>visit.leave(),'undo',
    app.glassLake?'Return to mission board (Esc)':'Return to the ship (Esc)');
  leave.id='leaveCity';
  const focus=node('select');
  focus.id='cityFocus';
  const placeLabel='Find a place';
  focus.setAttribute('aria-label',placeLabel);
  const tools=node('div','','cityTools'),actions=node('div','','cityActions');
  const frame=button('',()=>setFrame(!hud.hasAttribute('data-frame')),'frame');
  frame.id='cityFrame';
  function setFrame(on) {
    hud.toggleAttribute('data-frame',on);
    frame.title=(on?'Show controls':'Hide controls')+(visit.pose.view==='flight'?'':' (F)');
    frame.setAttribute('aria-label',frame.title);
    frame.setAttribute('aria-pressed',String(on));
  }
  visit.frame=()=>frame.click();
  actions.append(frame,leave);
  tools.append(actions,focus);
  head.append(title,tools);
  const foot=node('div','','cityFoot');
  const modes=node('div','','cityGroup'), lights=node('div','','cityGroup');
  const years=node('div','','cityGroup');
  const pad=node('div','','cityPad');
  const pilot=node('div','','cityPad launchPad');
  const refreshPad=aircraftPad(app,pilot,()=>visit.pose);
  const hint=node('span','','cityHint');
  const doors=cityDoors(app,visit,focus,setView);
  function setView(view,site) {
    if (visit.pose?.view==='flight') app.clear();
    if (visit.pose?.view==='sea') sea.detach();
    if (view==='resume') {
      const {plan,view:scene}=visit;
      visit.pose=resumeTrip(app.v.trip,plan,scene.field,scene.forest.response,app.v.greetings[plan.world]);
      view=visit.pose.view;
      app.save();
    } else if (view==='sea' || view==='shore') {
      app.clear();
      visit.jump(()=>{
        if (view==='sea') cancelSprint(visit.pose);
        visit.pose=view==='sea'?sea.enter():visit.pose.shore;
      });
      app.save();
      view=visit.pose.view;
      focus.value='';
    } else if (view==='elevator') {
      const pose=elevator.pose();
      if (!pose || app.blocked) return;
      app.clear();
      visit.pose=pose;
      visit.setting=false;
      focus.value='';
    } else if (view==='flight') {
      app.clear();
      visit.pose=launchPose(false,site==='descend');
      visit.setting=false;
      focus.value='';
    } else controls.focus(view,site);
    if (view==='rover' && site==='lake') {
      const {x,z,name}=STOPS.lake;
      Object.assign(visit.pose,{x,z,message:name});
    }
    if (view==='street' && !site) Object.assign(visit.pose,{x:-1.38,z:22.97,yaw:.34,pitch:.087});
    const deck=view==='deck';
    hud.dataset.view=view;
    frame.hidden=!deck&&view!=='sea'&&view!=='rover'&&view!=='hike'&&view!=='flight'&&view!=='elevator';
    setFrame(false);
    pad.hidden=view!=='sea'&&view!=='hike'&&view!=='street'&&view!=='rover';
    pilot.hidden=view!=='flight';
    if (!pilot.hidden) refreshPad();
    if (view==='skyline'||deck||view==='rover'||focus.value==='rover'||focus.value.startsWith('works-')) focus.value='';
    for (const b of modes.children) b.setAttribute('aria-pressed',String(b.dataset.cityView===view));
    hint.textContent=deck?'Drag to look · Ship model and street lift behind you':
      pad.hidden?'Drag to orbit · Pinch or scroll to zoom':'WASD to walk · Drag to look · E to interact';
    doors.update();
    trip.update();
    sea.update();
    launch.update();
    elevator.update();
  }
  function setLight(light,play=false) {
    visit.light=light;
    visit.elapsed=0;
    visit.setting=play;
    for (const b of lights.children) b.setAttribute('aria-pressed',String(b.dataset.light===light));
    const sunset=lights.querySelector('[data-light=sunset]');
    sunset.textContent=play?'Hold':'Sunset';
    sunset.title=play?'Hold the sunset':'Watch the sunset';
    sunset.setAttribute('aria-label',sunset.title);
  }
  function target() { return visit.plan.sites.find(s=>String(s.plot)===focus.value); }
  function watchProject(id) {
    const {stellar}=visit.plan.report;
    const key=id.slice(6),job=stellar[key];
    if (key==='focus' || key==='reservoir' && job.online) {
      setView('aerial',key==='focus'?mirrorFootprint(stellar.target):INLET);
      Object.assign(visit.pose,{pitch:-.99,yaw:.15,zoom:.84});
    } else {
      setView('skyline');
      if (key==='swarm') setLight('sunset');
      const [yaw,pitch,zoom]=key==='swarm'?[.24,.15,.55]:
        key==='mirror'?[.5,.14,.48]:
        key==='reservoir'?[.22*job.progress-.14,.17,.5]:
        job.online?[.38,.13,.77]:[.94-.08*job.progress,.2,.51];
      Object.assign(visit.pose,{yaw,pitch,zoom});
    }
    focus.value=id;
  }
  focus.onchange=()=>{
    const place=CONCOURSE.find(d=>d.id===focus.value);
    if (focus.value.startsWith('works-')) watchProject(focus.value);
    else if (focus.value==='lake') setView('rover','lake');
    else if (focus.value==='grove') trip.grove();
    else if (focus.value==='rover') setView('rover');
    else if (focus.value==='elevator') elevator.terminal();
    else if (focus.value==='port') elevator.watchPort();
    else if (place) doors.face(place);
    else setView(visit.pose.view==='street'?'street':'aerial',target());
    focus.blur();
  };
  for (const [view,label] of [['skyline','Skyline'],['aerial','Aerial'],['street','Street'],['deck','Deck'],['rover','Rover'],['flight','Fly']]) {
    const key=button(label,()=>setView(view,target()),view==='deck'?'eye':null,view==='deck'?'Observation deck':label);
    key.dataset.cityView=view;
    modes.append(key);
  }
  for (const [light,label] of [['day','Day'],['sunset','Sunset'],['night','Night']]) {
    const key=button(label,()=>{
      if (app.blocked) return;
      if (light==='sunset') {
        if (visit.setting) {
          visit.setting=false;
          key.textContent='Sunset';
          key.title='Replay the sunset';
          key.setAttribute('aria-label',key.title);
          return;
        }
        if (!visit.pose.stop) setView(visit.pose.view==='deck'?'deck':'skyline');
      }
      setLight(light,light==='sunset');
    });
    key.dataset.light=light;
    lights.append(key);
  }
  for (const n of [1,10,100]) {
    const key=button('+'+n+' yr',()=>{
      if (!app.blocked) app.act('genesis',{command:{op:'advance',months:n*12}});
    },null,'Advance all settlements by '+n+(n===1?' year':' years'));
    key.dataset.years=n;
    years.append(key);
  }
  for (const [code,arrow,label] of [['KeyA','←','Left'],['KeyW','↑','Forward'],['KeyS','↓','Back'],['KeyD','→','Right']]) {
    const key=button(arrow,null,null,label);
    key.dataset.street=code;
    key.onpointerdown=e=>{
      if (e.button || app.blocked) return;
      key.setPointerCapture(e.pointerId);
      app.controls.press(e.pointerId,code);
    };
    key.onpointerup=key.onpointercancel=key.onlostpointercapture=e=>app.controls.release(e.pointerId);
    key.oncontextmenu=e=>e.preventDefault();
    key.onclick=e=>{if (!e.detail && !app.blocked) app.controls.press(null,code);};
    pad.append(key);
  }
  foot.append(modes,lights,years);
  hud.append(head,doors.row,pad,pilot,hint,foot);
  const trip=roverControls(app,visit,hud,tools,foot,hint,setView);
  const sea=seaControls(app,visit,hud,tools,foot,hint,setView);
  const launch=ascentControls(app,visit,hud,tools,foot,hint,setView);
  const elevator=elevatorControls(app,visit,hud,tools,foot,hint,focus,setView,doors);
  function refresh() {
    trip.refresh();
    sea.refresh();
    const {world,sites,report:r,growth}=visit.plan;
    const g=app.v.genesis;
    location.textContent=DESTINATIONS[world]+' · '+calendar(g.month);
    name.textContent=g.colonies[world].name;
    facts.textContent=number(r.population)+' residents · '+r.districts+(r.districts===1?' district':' districts');
    const landmark=world==='proxima' && ENDINGS[g.accord];
    climate.textContent=r.stage+' · '+Math.floor(100*growth)+'%'+(landmark?' · '+landmark.landmark:'');
    climate.title=r.blocked.length?'Climate needs '+r.blocked.join(' and '):'Terraforming progress';
    const selected=focus.value;
    focus.replaceChildren(new Option(placeLabel,''));
    for (const place of CONCOURSE) focus.add(new Option('Street · '+place.title,place.id));
    focus.add(new Option('North gate · Rover','rover'));
    focus.add(new Option('Wildlife · Lantern grove','grove'));
    focus.add(new Option('Dive · Glass Lake','lake'));
    elevator.refresh(r.port);
    for (const job of r.stellar.jobs) {
      const status=job.online?'Watch':Math.floor(100*job.progress)+'%';
      focus.add(new Option(status+' · '+WORKS[job.type].name,'works-'+job.type));
    }
    if (r.stellar.target) focus.add(new Option('Heated · '+TARGETS[r.stellar.target].name,'works-focus'));
    for (const site of sites) focus.add(new Option((site.plot+1)+' · '+site.name,site.plot));
    focus.value=selected;
    if (selected&&!focus.value) setView('skyline');
    if (focus.value.startsWith('works-')) watchProject(focus.value);
    const c=visit.pose,p=visit.plan;
    if (c.view==='street' && (c.x<p.west-3 || c.x>p.east+3 || c.z<p.north-3 || c.z>p.south+3)) {
      setView('street',target());
    }
  }
  return {hud,refresh,setView,setLight,grove:trip.grove,drawSea:sea.draw,
    detach() { trip.detach(); sea.detach(); },
    update() {
      doors.update(); trip.update(); sea.update(); launch.update(); elevator.update();
      if (!pilot.hidden) refreshPad();
    },
  };
}

export function installCities(app) {
  const visit={
    leave:()=>app.glassLake ? location.assign('index.html#missions') : app.setMode(app.v.player.seated?'flight':'aboard'),
    jump(change) {
      if (visit.recorder) visit.recorder.cut(change);
      else change();
    },
    board() { visit.setView('flight'); },
    get view() { return view; },
  };
  app.city=visit;
  const controls=cityControls(app,visit),ui=cityHUD(app,visit,controls);
  visit.setView=ui.setView;
  const {canvas}=app.view;
  let view,dirty,label,flight,vehicle;
  function releaseFlight() {
    flight?.dispose();
    flight=null;
    vehicle=null;
  }
  function rebuild() {
    releaseFlight();
    view?.dispose();
    visit.plan=cityPlan(app.v.genesis,app.v.here);
    view=cityView(visit.plan,app.view.ship,app.v.flight.blueprint);
    ui.refresh();
    dirty=false;
  }
  app.panel('surface','Visit city',(_,{world,descend,elevator,grove,lake}={})=>{
    const {v}=app;
    app.close();
    if (v.here!==world || !v.genesis.colonies[world] || v.incident || v.transit || v.flight.eva) {
      app.notice('Visit a local settlement from a clear orbit.',true);
      return;
    }
    if (app.mode!=='surface') app.setMode('surface');
    if (descend) ui.setView('flight','descend');
    app.pause(false);
    if (grove) ui.grove();
    if (lake) ui.setView('rover','lake');
    if (elevator) {
      if (dirty) rebuild();
      ui.setView('elevator');
    }
  });
  app.on('action',({op})=>{
    if (app.mode!=='surface') return;
    if (app.v.transit || app.v.incident) visit.leave();
    else if (op==='genesis'||op==='refuel') dirty=true;
  });
  app.registerMode('surface',{
    enter() {
      label=canvas.getAttribute('aria-label');
      canvas.setAttribute('aria-label','Settlement. Drag or use arrows to look. WASD to walk or drive. E to interact.');
      el('modeHUD').append(ui.hud);
      const homecoming=app.v.here==='proxima' && app.v.genesis.accord!=='none' && !app.v.archive.visited;
      ui.setView(homecoming?'deck':'skyline');
      ui.setLight(app.glassLake?'day':'sunset');
      rebuild();
      if (app.glassLake) ui.setView('resume');
      if (homecoming) app.act('homecoming');
    },
    clear:controls.clear,
    step(input,dt) {
      controls.step(input,dt);
      if (visit.pose.view==='flight') {
        return {...input,ascent:{pose:visit.pose,plan:visit.plan,field:view.field}};
      }
      if (!visit.setting) return;
      visit.elapsed+=dt;
      if (visit.elapsed>=DUSK_LENGTH) ui.setLight('night');
    },
    draw(width,height) {
      if (dirty) visit.jump(rebuild);
      ui.update();
      const mode=visit.pose.view;
      if (flight && vehicle!==mode) releaseFlight();
      if (mode==='flight' || mode==='elevator') {
        vehicle=mode;
        flight??=mode==='flight'?ascentView(app,view):elevatorView(app,view);
      }
      ui.hud.style.top=el('mast').offsetHeight+'px';
      if (mode==='sea') return ui.drawSea(width/height);
      view.draw(app.view.renderer,visit.pose,width/height,visit.light,visit.elapsed,app.v.flight.elapsed,flight);
    },
    exit() {
      ui.detach();
      ui.hud.remove();
      releaseFlight();
      canvas.setAttribute('aria-label',label);
      view.dispose();
      view=null;
    },
  });
}
