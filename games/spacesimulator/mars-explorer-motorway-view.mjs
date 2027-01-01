import { adjustCruise, atStop, continueDrive, driveDeck, fullRangeKm, guidedLane, plannedRoute,
  remaining, requestLane, reserveKmh, selectExit, setTraffic, upcomingTurns, vergePose } from './mars-explorer-motorway.mjs';
import { worldRoads } from './mars-explorer-world-roads.mjs';
import { stop } from './mars-explorer-rover.mjs';
import { Vector3 } from 'three';
import { clamp } from 'vidgen/music-time';

/** Keep the chase camera within its own bore even at full zoom-out and steering lock. */
export function chaseMotorway(camera,road,trip,{yaw=0,pitch=0,zoom=1} = {}) {
  const deck = driveDeck(road,trip);
  const up = new Vector3(...deck.up), nose = new Vector3(...deck.forward);
  const right = new Vector3(...deck.right);
  const center = up.clone().multiplyScalar(road.radius+deck.height);
  const portrait = clamp((1-camera.aspect)*2);
  if (trip.navigation?.target === 'service' && atStop(road,trip)) {
    const cafe = trip.navigation.cafe;
    const here = (along,out,h) => center.clone().addScaledVector(nose,along)
      .addScaledVector(right,out-5.5).addScaledVector(up,h);
    const depth = cafe ? (road.enclosedCafe ? 6 : 7.1)/zoom : (21+8*portrait)/zoom;
    camera.position.copy(here(cafe ? 0 : -4.4+2*portrait,(cafe ? 21 : 16)-depth,cafe ? 1.75 : 3.45+portrait));
    camera.up.copy(up);
    camera.lookAt(here((cafe ? 0 : .4)+5*yaw,cafe ? 21 : 16,2+pitch*3));
    camera.updateMatrixWorld();
    return deck;
  }
  const range = (10.2+4*portrait)/clamp(zoom,.82,1.17);
  const height = clamp(3.58+portrait*.52+pitch*3.5,2.55,5);
  const side = clamp(yaw*5-trip.direction*trip.lateral*7,-2,2);
  let bend = .5*deck.curve*16**2;
  const along = trip.navigation?.metres;
  if (along != null) {
    // Limit anticipation through the tight bends in town. Use the road ahead,
    // since curvature can change abruptly between short pavement segments.
    const path = plannedRoute(road,trip);
    const ahead = new Vector3(...path.sample(along+16).up).sub(up);
    bend = clamp(ahead.dot(right)*road.radius,-2.4,2.4);
  }
  camera.position.copy(center).addScaledVector(nose,-range).addScaledVector(right,side)
    .addScaledVector(up,height-deck.grade*range);
  const down = (height-.75)/range-.15+portrait*.068;
  const aim = center.addScaledVector(nose,16).addScaledVector(right,bend)
    .addScaledVector(up,height+16*deck.grade-down*(range+16));
  camera.up.copy(up);
  camera.lookAt(aim);
  camera.updateMatrixWorld();
  return deck;
}

/** Wheel contact follows the local tangent plane of the slip, including above the main road. */
export function deckHeight(road,trip) {
  if (trip.navigation?.metres == null) return up => road.project(up,trip.s).height;
  const deck = driveDeck(road,trip);
  const center = new Vector3(...deck.up), forward = new Vector3(...deck.forward);
  const point = new Vector3();
  return up => deck.height+point.fromArray(up).sub(center).dot(forward)*(road.radius+deck.height)*deck.grade;
}

const byId = id => document.getElementById(id);
const km = metres => (metres/1000).toFixed(1)+' km';
const labels = {city:'Town centre',airport:'Airport',spaceport:'Spaceport',service:'Services'};
const branch = stop => stop.number ? 'Exit '+stop.number : 'Services';
const distanceText = metres => metres >= 1000 ? km(metres) : Math.round(metres)+' m';

/** Route picker and live dashboard. Starting another trip leaves the lander save alone. */
export function motorwayPanel(road,flight,{release,refresh,focus,boardShip,world,storage}) {
  const button = byId('motorway'), menu = byId('drive-plan');
  const resume = byId('continue-drive'), free = byId('free-drive');
  const assist = byId('road-cruise'), tip = byId('road-tip');
  const picker = byId('drive-destination'), traffic = byId('road-traffic');
  const nextExit = byId('next-exit'), nextService = byId('next-service'), cancel = byId('cancel-exit');
  const junctionFor = nav => road.junctions.find(j => j.stop.s === nav?.station);
  const destination = direction => road.stops.at(direction > 0 ? -1 : 0);

  const planner = world?.network && worldRoads(world,flight,{release,focus,change,leave,storage});
  function leave() {
    change(flight.journey ? flight.leaveJourney : flight.leaveMotorway);
  }
  function change(callback) {
    callback?.();
    const url = new URL(location.href);
    const motorway = flight.journey ? 'world' : flight.motorway ? road.id : null;
    if (motorway) url.searchParams.set('motorway',motorway);
    else url.searchParams.delete('motorway');
    history.replaceState({motorway},'',url);
    menu.close();
    planner?.menu.close();
    refresh();
  }
  function launch(s,direction,resume = false) {
    change(() => flight.startMotorway(s,direction,resume,traffic.checked));
  }
  traffic.onchange = () => {
    if (!flight.motorway) return;
    setTraffic(road,flight.motorway,traffic.checked);
    flight.persist();
  };
  const starts = byId('drive-starts');
  function option(title,detail,s,direction) {
    const item = document.createElement('button'), note = document.createElement('span');
    note.textContent = detail;
    item.append(title,note);
    item.onclick = () => launch(s,direction);
    starts.append(item);
  }
  if (road) {
    byId('road-number').textContent = road.number;
    byId('traffic-label').textContent = 'Traffic on '+road.number;
    byId('drive-title').textContent = road.name;
    button.textContent = 'Drive '+road.number;
    option(road.showcaseName ?? 'Viaduct & tunnel','Quick drive · '+km(road.showcase),road.showcase,1);
    for (const direction of [1,-1]) {
      const from = destination(-direction);
      option(from.name+' → '+destination(direction).name,'Full route · '+road.length/1000+' km',from.s,direction);
    }
  }

  function guide(station,target) {
    if (!selectExit(road,flight.motorway,flight.rover,station,target)) return;
    flight.persist();
    menu.close();
    focus();
  }
  function chooseDestination(trip) {
    const nav = trip?.navigation;
    const choices = trip && nav?.metres == null ? upcomingTurns(road,trip) : [];
    byId('drive-navigation').hidden = !choices.length;
    if (!choices.length) return;
    picker.textContent = '';
    const add = (text,value) => {
      const option = document.createElement('option');
      option.textContent = text;
      option.value = value;
      picker.append(option);
    };
    for (const {junction:{stop,targets},distance} of choices) {
      for (const target of targets) {
        const title = (stop.number ? stop.number+' · ' : '')+stop.name+' · '+labels[target];
        add(title+' · '+distanceText(distance),stop.s+'/'+target);
      }
    }
    if (nav) {
      add('Stay on '+road.number,'');
      picker.value = nav.station+'/'+nav.target;
    }
    byId('drive-guide').onclick = () => {
      if (!picker.value) return guide(null);
      const [station,target] = picker.value.split('/');
      guide(+station,target);
    };
  }

  function open() {
    if (flight.journey || !road) return planner.open();
    release();
    const active = flight.mode === 'motorway';
    const trip = active ? flight.motorway : flight.savedMotorway;
    byId('drive-status').textContent = road.number+' · '+(active ? 'Paused' : road.length/1000+' km');
    byId('drive-save').textContent = active ? (flight.persist() ?
      'Drive saved separately on this device.' : 'Storage unavailable. Keep this tab open to continue.') :
      'Starting a drive replaces your last road trip. Your expedition stays saved separately.';
    traffic.checked = trip?.traffic !== false;
    resume.hidden = !trip;
    byId('new-drive').open = !active;
    chooseDestination(active && trip);
    if (trip) {
      const {navigation:nav} = trip;
      const travelled = road.length-Math.abs(destination(trip.direction).s-trip.s);
      const label = nav ? junctionFor(nav).stop.name+' · '+labels[nav.target] :
        destination(trip.direction).name+' · '+km(travelled);
      resume.textContent = 'Resume '+label;
    }
    resume.onclick = () => active ? menu.close() : launch(undefined,1,true);
    free.hidden = byId('leave-drive').hidden = !active;
    if (active) {
      free.disabled = !vergePose(road,trip);
      free.textContent = atStop(road,trip) ? 'Drive freely here' : free.disabled ?
        'Free drive at a stop or on open road' : 'Park on verge & drive freely';
    }
    menu.showModal();
  }
  function onward(reverse = false) {
    const trip = flight.motorway;
    if (!continueDrive(road,trip,flight.rover,reverse ? -trip.direction : trip.direction)) return;
    release();
    flight.persist();
    focus();
  }
  function quickTurn(kind) {
    const turn = upcomingTurns(road,flight.motorway).find(t => t.junction.stop.kind === kind);
    if (turn) guide(turn.junction.stop.s,turn.junction.targets[0]);
  }
  function press(code) {
    const {journey:j,rover} = flight, trip = j?.trip ?? flight.motorway;
    if (!j && !remaining(road,trip)) return;
    if (j ? j.arrived : atStop(road,trip)) {
      if (code === 'KeyR') j ? open() : onward();
      if (code === 'KeyG') free.onclick();
      if (!j && (code === 'KeyC' || code === 'KeyT')) {
        if (flight.serviceBreak(code === 'KeyC' ? 'charge' : 'cafe')) focus();
      }
      if (code === 'KeyF' && !byId('road-plane').hidden) change(flight.boardPlane);
      return;
    }
    if (j && code === 'KeyT') return planner.cycle();
    if (code === 'KeyX' || code === 'KeyN') return j ? open() : quickTurn(code === 'KeyX' ? 'exit' : 'service');
    if (code === 'KeyA' || code === 'KeyD') {
      if (j) flight.journeyLane(code === 'KeyA' ? 0 : 1);
      else if (!guidedLane(road,trip)) requestLane(road,trip,rover,code === 'KeyA' ? 0 : road.lanes.count-1);
    } else if (code === 'KeyC') rover.cruise = !rover.cruise;
    else if (code === 'Equal' || code === 'Minus') adjustCruise(trip,rover,code === 'Equal' ? 10 : -10);
    else return;
    byId('vista').focus();
  }
  button.onclick = open;
  free.onclick = () => change(() => {
    stop(flight.rover);
    flight.freeDrive();
  });
  nextExit.onclick = () => press('KeyX');
  nextService.onclick = () => press('KeyN');
  cancel.onclick = () => guide(null);
  byId('continue-road').onclick = () => press('KeyR');
  byId('reverse-road').onclick = () => onward(true);
  byId('explore-stop').onclick = free.onclick;
  byId('charge-car').onclick = () => press('KeyC');
  byId('visit-cafe').onclick = () => press('KeyT');
  byId('road-plane').onclick = () => press('KeyF');
  byId('road-ship').onclick = boardShip;
  byId('leave-drive').onclick = leave;
  byId('road-menu').onclick = open;
  byId('drive-close').onclick = () => menu.close();
  for (const panel of planner ? [menu,planner.menu] : [menu]) {
    panel.onclose = focus;
    panel.onkeydown = e => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.target.tagName === 'SELECT') return;
      if (e.code === 'KeyP' && !e.repeat) {
        e.stopPropagation();
        panel.close();
      }
    };
  }
  assist.onclick = () => press('KeyC');
  byId('slower').onclick = () => press('Minus');
  byId('faster').onclick = () => press('Equal');

  function modeChanged() {
    const {mode,motorway:trip} = flight;
    const journey = mode === 'journey';
    byId('motorway-hud').hidden = !journey && mode !== 'motorway';
    const target = mode === 'orbit' ? 'orbit-actions' : mode === 'landed' ? 'touchdown' : 'garage';
    const hidden = !!trip || !!flight.journey || !['orbit','landed','racer','rover'].includes(mode) || !!flight.race;
    button.hidden = !road || hidden;
    byId(target).append(button);
    if (planner) {
      byId('world-roads').hidden = hidden;
      byId(target).append(byId('world-roads'));
    }
    if (!journey) {
      byId('world-speed').hidden = byId('world-exit').hidden = byId('world-shipyard').hidden = true;
      if (road) byId('road-number').textContent = road.number;
    }
  }

  function roadMessage(message,trip,locked,stopped) {
    if (stopped) return message;
    if (trip.blocked > 0) return locked ? 'Auto steering · Waiting for a gap' : 'Lane busy · Hold A/D for a gap';
    return locked ? 'Auto steering · '+message : message;
  }
  function guidance(trip,parked,locked) {
    const {s,direction,navigation:nav} = trip;
    const path = plannedRoute(road,trip);
    const goal = destination(nav?.returnDirection ?? direction);
    const onAccess = nav?.metres != null;
    const travelled = road.length-Math.abs(destination(direction).s-s);
    const junction = junctionFor(nav);
    let name = goal.name, distance = km(travelled), progress = travelled/road.length, message;
    if (onAccess) {
      if (nav.returning) {
        message = 'Rejoin '+road.number+' · '+junction.stop.name;
        distance = distanceText(path.length-nav.metres);
        progress = (nav.metres-path.arrival)/(path.length-path.arrival);
      } else {
        name = junction.stop.name;
        distance = parked ? 'Parked' : distanceText(path.arrival-nav.metres);
        message = (parked ? 'Arrived · ' : 'Following road · ')+labels[nav.target];
        progress = nav.metres/path.arrival;
      }
    } else if (nav) {
      name = junction.stop.name;
      distance = 'Split · '+distanceText((path.exitS-s)*direction);
      message = branch(junction.stop)+' · '+(nav.target === 'service' ? 'Parking' : labels[nav.target]);
    } else {
      const next = upcomingTurns(road,trip,0)[0];
      message = !remaining(road,trip) ? 'Arrived · '+goal.name :
        next ? next.junction.stop.name+' · '+distanceText(next.distance) :
        'Terminus · '+distanceText(remaining(road,trip));
    }
    const service = parked && nav.target === 'service';
    if (service) {
      distance = byId('local-time').textContent;
      message = nav.cafe ? 'Café · Rested' : 'Parked · Services';
    }
    byId('road-goal').textContent = (parked ? '' : '→ ')+name;
    byId('road-distance').textContent = distance;
    byId('road-progress').value = progress;
    byId('road-next').textContent = roadMessage(message,trip,locked,parked || !remaining(road,trip));
    cancel.hidden = !nav || onAccess;
    cancel.textContent = 'Stay on '+road.number;
    const choices = nav ? [] : upcomingTurns(road,trip);
    for (const [button,kind] of [[nextExit,'exit'],[nextService,'service']]) {
      const turn = choices.find(t => t.junction.stop.kind === kind);
      button.hidden = !turn;
      if (turn) button.textContent = branch(turn.junction.stop)+' ↗\n'+distanceText(turn.distance);
    }
    stopPanel(parked,locked,nav?.target,junction?.town?.airport);
    if (!parked) return;
    const charge = byId('charge-car'), cafe = byId('visit-cafe');
    charge.hidden = !service || !junction.stop.charge;
    charge.disabled = trip.battery >= 1;
    const gain = Math.ceil(fullRangeKm*(1-trip.battery));
    charge.textContent = gain ? 'Charge +'+gain+' km' : 'Fully charged';
    cafe.hidden = !service || !junction.stop.cafe;
    cafe.textContent = nav.cafe ? 'Back to car' : 'Rest at café';
    byId('continue-road').textContent = 'Continue → '+goal.name;
    byId('reverse-road').hidden = !junction.town;
    byId('reverse-road').textContent = 'Back to '+destination(-direction).name;
  }
  function stopPanel(parked,locked,target,airport) {
    byId('road-pad').hidden = parked;
    byId('stop-actions').hidden = !parked;
    for (const button of document.querySelectorAll('#road-pad > div:first-child button')) button.disabled = locked;
    if (!parked) return;
    byId('road-plane').hidden = !airport || !['airport','spaceport','shipyard'].includes(target);
    byId('road-ship').hidden = target !== 'spaceport';
  }
  function worldGuidance(j,locked) {
    const {number,title,line,remaining,progress} = planner.guidance(j,locked);
    byId('road-number').textContent = number;
    byId('road-goal').textContent = title;
    byId('road-distance').textContent = remaining;
    byId('road-next').textContent = roadMessage(line,j.trip,locked,j.arrived);
    byId('road-progress').value = progress;
    cancel.hidden = nextExit.hidden = nextService.hidden = true;
    stopPanel(j.arrived,locked,j.target,j.hub?.town?.airport);
    if (!j.arrived) return;
    byId('charge-car').hidden = byId('visit-cafe').hidden = byId('reverse-road').hidden = true;
    byId('continue-road').textContent = 'Drive onward';
  }
  function update() {
    const {journey:j,rover} = flight, trip = j?.trip ?? flight.motorway;
    const route = j ? j.road ?? j.hub : road;
    const {cruiseKmh} = trip;
    const done = j ? j.arrived : !remaining(road,trip), parked = atStop(route,trip);
    const locked = guidedLane(route,trip);
    if (j) worldGuidance(j,locked);
    else guidance(trip,parked,locked);
    const percent = Math.floor(trip.battery*100);
    byId('battery-level').value = trip.battery;
    byId('road-battery').classList.toggle('low',percent < 15);
    byId('battery-range').textContent = trip.battery ?
      percent+'% · '+Math.floor(fullRangeKm*trip.battery)+' km' : 'Reserve · '+reserveKmh+' km/h';
    byId('kmh').textContent = Math.round(rover.speed*3.6);
    byId('road-limit').textContent = driveDeck(route,trip).limit;
    assist.setAttribute('aria-pressed',rover.cruise);
    assist.querySelector('span').textContent = rover.cruise ? (trip.following ? 'Following' : 'Cruise') : 'Set cruise';
    assist.querySelector('strong').textContent = cruiseKmh;
    byId('slower').disabled = done || cruiseKmh <= 60;
    byId('faster').disabled = done || cruiseKmh >= 130;
    assist.disabled = done;
    if (j) {
      tip.textContent = j.arrived ? 'R  Drive onward    G  Free drive    P  Map' :
        (locked ? 'Steering assist' : 'A/D  Lanes')+'    W/S  Pedals    C  Cruise    T  Time    P  Map';
      return;
    }
    tip.textContent = done ? 'Arrived · Open Route for a new drive' :
      parked && trip.navigation.target === 'service' ? 'C  Charge    T  Café    R  Continue    G  Free drive' :
      parked ? 'R  Continue    G  Free drive    P  Route' :
      (locked ? 'Guidance on' : 'A/D  Lanes')+'    W/S  Gas & brake    C  Cruise    P  Route';
  }
  return {open,press,modeChanged,update,world:planner,leave,get paused() { return menu.open || !!planner?.menu.open; },
    quickStart:resume => change(() => flight.startMotorway(undefined,1,resume))};
}
