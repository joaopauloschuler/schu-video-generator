import { button, node, el, number } from './yard-ui.mjs';
import { createLibrary } from './yard-library.mjs';
import { starter } from './yard-blueprint.mjs';
import { inspectFlight } from './yard-flight.mjs';
import { COURSES } from './yard-course.mjs';
import { destination } from '../../src/vidgen/data/web/modules/planet-worlds.js';
import { discoveries } from './mars-explorer-atlas.mjs';
import { destinationName, DESTINATIONS, explorerURL, helmIssue, STEP, voyagePlace } from './universe-voyage.mjs';
import { calendar } from './universe-bearing.mjs';
import { travelPlan } from './universe-travel.mjs';
import { continuation } from './voyage-board.mjs';

const drives = {main:'Main engines',tender:'Tender tow',sail:'Beam sail',mirror:'Mirror drive'};

function option(label,detail,action) {
  const control = button(label,action);
  control.className='option';
  control.append(node('small',detail));
  control.setAttribute('aria-label',label+' · '+detail);
  return control;
}

function localFlights(app,body) {
  const {v}=app, world=destination(v.here);
  const active=continuation(v);
  const earth=v.here==='earth';
  const summary='Single missions · Expedition · Campaigns' +
    (earth ? ' · Kestrel '+Object.keys(v.kestrel ?? {}).length+'/'+COURSES.length : '');
  function navigate(href) {
    if (app.v!==v) return;
    if (app.save()) location.assign(href);
    else app.notice(app.store.reason,true);
  }
  const flights=option('Mission board',active && !active.href ? 'Continue · '+active.title : summary,
    ()=>navigate('index.html#missions'));
  flights.id=earth ? 'kestrelBoard' : 'missionBoard';
  body.append(flights);
  if (active?.href) body.append(option('Continue · '+active.title,voyagePlace(v),()=>navigate(active.href)));
  if (v.transit) return;
  const issue=helmIssue(v,v.here);
  function link(id,label,detail,url) {
    const control=option(label,issue ?? detail,()=>{
      if (!helmIssue(v,v.here)) navigate(url);
    });
    control.id=id;
    control.disabled=!!issue;
    body.append(control);
  }
  link('visitLake',v.trip?'Resume Glass Lake':'Glass Lake',
    v.here==='mars' && v.genesis.colonies.mars ? 'Drive, hike and dive on Mars' : 'Plan your trip to Mars',
    'universe.html?trip=glass-lake');
  if (!world) return;
  link('exploreWorld','Explore '+world.name,'Planet Explorer · Choose a site or board this ship',explorerURL(world));
  if (world.id==='earth') {
    link('pilotEarth','Pilot over Earth in Shipyard',v.earthPose ?
      'Resume the saved Earth flight' : 'Take the helm in a 200 km orbit','shipyard.html#pilot');
  }
}

function routes(app,body,request) {
  const { v } = app;
  if (v.transit) {
    const {to,drive,start,months} = v.transit;
    body.append(node('strong',destinationName(v.here)+' → '+destinationName(to)),
      node('p',drives[drive]+' · Arrival '+calendar(start+months)));
    const skip = button('Skip crossing',() => el('skip').click());
    skip.className='primary';
    body.append(skip);
    return;
  }
  const report = inspectFlight(v.flight);
  const quote = number(report.fuelKg,1)+' kg of fuel · '+number(report.deltaV)+' m/s estimated Δv';
  body.append(node('strong',destinationName(v.here)+' orbit'),node('p',quote));
  localFlights(app,body);
  body.append(node('h3','Choose a destination'));
  const chart = discoveries(app.session.storage), recent=chart.entries.slice(0,16);
  const names = new Map(recent.map(world=>[world.id,chart.name(world)+' · '+world.systemSeed]));
  const ports = new Set(['saturn','mars','earth','proxima','ember',...Object.keys(DESTINATIONS),...names.keys()]);
  const keys = [...ports].filter(to => to!==v.here && (to!=='ember' || v.upgrades.ember));
  const first = keys.includes(request?.to) ? request.to : keys.find(to => travelPlan(v,to).ok);
  for (const to of keys) {
    const name = names.get(to) ?? destinationName(to);
    const leg = travelPlan(v,to);
    if (!leg.ok) {
      const locked = node('div','','locked');
      locked.append(node('strong',name),node('p',leg.reason));
      body.append(locked);
      continue;
    }
    const {months,burnKg,ticks,navigator,drive} = leg;
    const pilot = v.crew.find(person => person.id===navigator);
    const detail = [drives[drive],months+' months',burnKg ? number(burnKg,2)+' kg burn' : 'No fuel cost',
      ticks*STEP+' s',pilot ? pilot.name : ''].filter(Boolean).join(' · ');
    const depart = option('Depart for '+name,detail,() => {
      if (app.act('depart',{to})) {
        app.close();
        app.pause(false);
      }
    });
    depart.dataset.depart=to;
    if (to===first) depart.classList.add('primary');
    body.append(depart);
  }
  if (v.here==='saturn' || v.genesis.colonies[v.here]) {
    const refuel = button('Refuel · 1 month',() => {
      if (app.act('refuel')) {
        app.open('navigation',request);
        app.notice('Tanks replenished. One month elapsed.');
      }
    });
    refuel.id='refuel';
    body.append(refuel);
  }
  body.append(node('p','Departing engages autopilot. The calendar advances during the crossing, even when you skip it.'));
}

function voyage(app,body) {
  const {v,store} = app, bp = v.flight.blueprint;
  const link = (title,href) => Object.assign(node('a',title,'link'),{href});
  const resume = option('Continue · '+bp.name,voyagePlace(v)+' · '+calendar(v.genesis.month),() => {
    app.close();
    app.pause(false);
  });
  resume.id='continue';
  body.append(resume,node('p',store.saved ? 'Autosaved on this device.' : store.reason || 'Your voyage saves as you fly.'),
    node('p','Keep your ship and colonies with Continue. You can borrow Cirrus on a Saturn expedition or at a city launch pad.'));
  localFlights(app,body);
  const links = node('div','','row');
  links.append(link('Shipyard','shipyard.html'));
  body.append(links);
  newVoyage(body,v,app.replace,()=>app.open('voyage'));
}

export function newVoyage(body,v,replaceVoyage,cancel) {
  body.append(node('h3','New voyage'),node('p','Choose a ship to start at Earth. Your Shipyard designs stay in the library.'));
  function choose(bp,key,source) {
    const control = option(bp.name,source+' · '+bp.parts.length+' modules',() => {
      const replace = button('Replace voyage',() => replaceVoyage(bp));
      const back = button('Cancel',cancel);
      replace.id='replace';
      replace.className='primary';
      const description = !v ? 'the unreadable save' : 'the current voyage of '+v.flight.blueprint.name;
      body.replaceChildren(node('h3','Start a new voyage?'),node('strong',bp.name),
        node('p','This permanently replaces '+description+', including its crew, colonies, fleet, missions, road trips, Glass Lake, field journal and travel history.'),
        back,replace);
      back.focus();
    });
    control.dataset.design=key;
    body.append(control);
  }
  const library = createLibrary();
  if (library.draft) choose(library.draft,'draft','Shipyard draft');
  choose(starter('flagship'),'flagship','Flagship');
  choose(starter('cirrus'),'cirrus','Twin Contraentropic Devices');
  for (const saved of library.list) choose(saved,saved.id,'Library');
}

function help(app,body) {
  const keys = node('dl');
  for (const [action,key] of [
    ['Thrust · Cut · Brake','+ − · X · B'],['Nose down · Up','W S'],['Bank left · Right','A D'],
    ['Yaw left · Right','Q E'],['Translate','Z'],['Thrust up · Down','R F'],
    ['Change view · Reset','V · Home'],['Pause · Close','P · Esc'],
  ]) keys.append(node('dt',action),node('dd',key));
  body.append(node('h3','Getting started'),
    node('p','Follow the amber objective or use Navigation to change orbits. Try Expedition at Saturn or Genesis → Visit city above a settlement. Clear any crew alarms first. Scroll the top bar for more stations.'),
    node('h3','Piloting'),
    node('p','Drag or use the arrow keys to orbit the ship. Pinch or scroll to zoom. Select Steer for touch controls. Tap to make small turns or hold to turn faster. Toggle Translate (Z) for thrusters. W/S move forward or back and A/D move left or right. Hold Brake to spend thruster fuel slowing down.'),
    keys,node('p','Assist damps rotation when you release the controls. Autopilot cuts the engines, steadies the ship and takes over for crossings.'),
    node('h3','Saturn expedition'),
    node('p','Choose Expedition in Saturn orbit to borrow a Cirrus skiff. Watch an adult and a calf feed within 43 m of you. Their combs open in the rising spore streams.'),
    node('p','Tap a grazer or use Follow (G) and Next (N). V switches to the skiff view. Use the flight keys above. Drag to steer. Arrows turn the camera. Move (Z) switches WASD to thrusters. Esc returns to orbit.'),
    node('p','The fictional Contraentropic Devices turn heat from the air into electricity and silent lift. Cold air weakens the field. Jets (J) burn fuel and scatter nearby grazers.'),
    node('h3','Field journal'),
    node('p','Use Photo (C) when the brackets turn turquoise. Name the species and download the full image before another shot or reload. Photograph two life stages or behaviors, then analyze the pair in Journal at the bridge or a lab.'),
    node('p','In safe orbit use Journal to advance centuries and revisit descendants. All calendar jumps affect every settlement and freight route.'),
    node('h3','Life aboard'),
    node('p','Aboard engages autopilot. Drag to look and use Move or WASD to drift. Rise with R or descend with F. G pushes off or grabs a rail. B brakes.'),
    node('p','Rooms (M) guides you to any connected module. Select its name (I) to inspect it. At a gravity ring, ride the lift to walk and use G to jump. Helm (H) guides you back to your seat.'),
    node('h3','Crew and EVA'),
    node('p','Use Crew to locate an officer, change duties or run a drill. Seal a leak to restore pressure elsewhere. Send Ana, reopen the doors and go to the fault yourself, or use a tethered suit.'),
    node('p','Walk to a hatch from Crew and cycle out. Select a module on the hull or in the list. Approach follows a route under suit power. WASD steers relative to the camera, R and F change height. Move within 2.4 m to repair. Reel in (T) returns you to the hatch.'),
    node('h3','Genesis and first contact'),
    node('p','Scan Cinder and mine Iron spine. Fly to Mars, found a settlement and build an orbital factory. Advance one year and embark settlers for Proxima b. Build a radio observatory there and listen in Radio.'),
    node('h3','Visit city'),
    node('p','On Deck, drag to look, pinch or scroll to zoom and tap the frame icon (F) to hide controls. Sunset replays the evening. Take Lift to street (E). Walk with WASD or the arrow pad. Use Find a place to reach the lab, café or hangar. Press E to enter and again to interact.'),
    node('p','Choose Rover, select a trail and tap Guide. E lets you hike. Use +1 mo to follow the seasons. At Lantern grove use Wildlife (N) to frame a photo. Stop at Glass Lake to Dive (B). Ship or Esc returns to orbit.'),
    node('p','Choose Fly or board in the hangar. On the pad choose Try Cirrus → Hot vent. The throttle controls vertical thrust. Use Move (Z) and WASD to fly across the city. Adjust Field with [ and ] to change lift. Use Hover (G), Orbit (O) or Land (L) for assisted flight.'),
    node('h3','Planetary engineering'),
    node('p','In Genesis → Station & elevator, complete the Spin ring to unlock spokes and a space elevator. Watch construction from Deck as you advance years. Ride the elevator from the city when it opens.'),
    node('p','In Comets, mirrors & swarm, steer a comet into a reservoir or ice ring. Aim mirrors at Glass Lake to warm it or route Dyson swarm power to your settlement.'),
    node('h3','Meridian archive'),
    node('p','Follow the lit strips with WASD or Move, or use Walk to follow a route. Drag or use arrows to look. Choose the glyphs on the drums with 1, 2 or 3. Face machine lines up your view. Ship or Esc returns to orbit.'),
    node('p','Once you have the mirror drive, every crossing is faster and fuel free. Switch off autopilot and tap Mirror or press M for a forward pulse of 60 m/s.'),
    node('h3','Fuel and saves'),
    node('p','Refuel at Saturn or a settled world. With no working engine, a tender can tow you. Your voyage saves on this device. Time stops when you leave.'));
}

/** One modal surface. A live panel can keep the world running but never
 * leaks key presses or previously held flight controls to the simulation. */
export function installPanels(app) {
  const dialog = el('console'), body = el('content'), registry = new Map();
  let current, timer;
  function notice(text,error=false,duration=3400) {
    clearTimeout(timer);
    const message = current ? el('response') : el('notice');
    message.classList.toggle('danger',error);
    message.textContent=text;
    message.hidden=!text;
    if (text && duration) timer=setTimeout(() => message.hidden=true,duration);
  }
  function close() {
    if (!current) return;
    const prior = current;
    current=null;
    prior.cleanup?.();
    dialog.close();
    body.replaceChildren();
    dialog.className='';
    el('response').hidden=true;
    app.clear();
  }
  function open(name,data) {
    if (app.stopped) return false;
    const panel = registry.get(name);
    if (!panel) return false;
    close();
    app.clear();
    el('notice').hidden=true;
    current={ ...panel,name };
    el('consoleTitle').textContent=panel.title;
    dialog.dataset.panelName=name;
    dialog.classList.toggle('wide',!!panel.wide);
    dialog.showModal();
    const cleanup=panel.build(body,data);
    if (typeof cleanup==='function' && current?.name===name) current.cleanup=cleanup;
    dialog.scrollTop=0;
    return true;
  }
  function action(id,title,run,glyph) {
    const b = button(title,run,glyph);
    b.dataset.station=id;
    el('stations').append(b);
    return b;
  }
  function panel(name,title,build,{wide=false,freeze=true,nav=false,icon}={}) {
    registry.set(name,{title,build,wide,freeze});
    if (nav) {
      const b = action(name,nav===true ? title : nav,() => open(name),icon);
      b.dataset.panel=name;
      b.setAttribute('aria-haspopup','dialog');
      return b;
    }
  }
  Object.assign(app,{ open,close,notice,action,panel,hasPanel:name => registry.has(name) });
  Object.defineProperties(app,{
    panelName:{get:() => current?.name ?? null}, frozen:{get:() => !!current?.freeze},
  });
  dialog.oncancel = e => { e.preventDefault(); close(); };
  dialog.onclick = e => {
    if (e.target!==dialog) return;
    const rect=dialog.getBoundingClientRect();
    if (e.clientX<rect.left || e.clientX>rect.right || e.clientY<rect.top || e.clientY>rect.bottom) close();
  };
  el('close').onclick=close;
  el('voyage').onclick=() => open('voyage');
  el('help').onclick=() => open('help');
  if (app.glassLake) {
    document.title='Glass Lake · Universe';
    el('stations').setAttribute('aria-label','Current trip');
    el('voyage').textContent='Restart trip';
    el('voyage').title='Restart Glass Lake';
    el('resume').textContent='Resume trip';
    panel('voyage','Restart Glass Lake?',body=>{
      body.append(node('p','Return to the north gate in the rover and clear the current sprint and replay. Keep your best time, journal, greeting, ship and settlements.'),
        button('Cancel',close),button('Restart trip',app.restartTrip));
    });
    panel('help','Glass Lake · Mars',body=>{
      body.append(node('p','Choose Race car while stopped at the north gate. Hold W (↑) to start. Steer with A/D. At the brake cue, release W and hold S (↓) to park between the flags. Retry keeps your best time.'),
        node('p','Drive either vehicle or tap Guide for an untimed trip. At the lake, choose Dive (B) or Get out (E) and walk to the shore.'),
        node('p','Follow the lights or steer with WASD and drag to dive. Match the lit pearls and send a greeting. Shore (B) brings you back. On foot, Board (E) within 5 m of your vehicle.'),
        node('p','Replay records the last two minutes automatically. Download trip.json before you leave or reload. Your voyage saves the trip position. Missions (Esc) returns to the board.'),
        Object.assign(node('a','Universe helm','link'),{href:'universe.html'}));
    });
    return;
  }
  panel('voyage','Voyage',body => voyage(app,body));
  panel('help','Flight guide',body => help(app,body));
  const nav=panel('navigation','Navigation',(body,request) => routes(app,body,request),{nav:true});
  const glyph = document.createElementNS('http://www.w3.org/2000/svg','svg');
  glyph.setAttribute('viewBox','0 0 24 24');
  glyph.setAttribute('aria-hidden','true');
  const path = document.createElementNS(glyph.namespaceURI,'path');
  path.setAttribute('d','M20 3L14 21 10 13 2 9Z M10 13 20 3');
  glyph.append(path);
  nav.prepend(glyph);
}
