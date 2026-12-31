import { adjustCruise, remaining, vergePose } from './mars-explorer-motorway.mjs';
import { stop } from './mars-explorer-rover.mjs';
import { Vector3 } from 'three';
import { clamp } from 'vidgen/music-time';

/** Keep the chase camera within its own bore even at full zoom-out and steering lock. */
export function chaseMotorway(camera,road,{s,offset,direction,lateral},{yaw=0,pitch=0,zoom=1} = {}) {
  const deck = road.sample(s,offset);
  const up = new Vector3(...deck.up), nose = new Vector3(...deck.forward).multiplyScalar(direction);
  const right = new Vector3(...deck.right);
  const center = up.clone().multiplyScalar(road.radius+deck.height);
  const portrait = clamp((1-camera.aspect)*2);
  const range = (10.2+4*portrait)/clamp(zoom,.82,1.17);
  const height = clamp(3.58+portrait*.52+pitch*3.5,2.55,5);
  const side = clamp(yaw*5*direction-lateral*7,-2,2);
  camera.position.copy(center).addScaledVector(nose,-range).addScaledVector(right,side)
    .addScaledVector(up,height-direction*deck.grade*range);
  const down = (height-.75)/range-.15+portrait*.068;
  const aim = center.addScaledVector(nose,16).addScaledVector(right,.5*deck.curve*16**2)
    .addScaledVector(up,height+16*direction*deck.grade-down*(range+16));
  camera.up.copy(up);
  camera.lookAt(aim);
  camera.updateMatrixWorld();
}

const byId = id => document.getElementById(id);
const km = metres => (metres/1000).toFixed(1)+' km';
const distanceText = metres => metres >= 1000 ? km(metres) : Math.round(metres)+' m';

/** Route picker and live dashboard. Starting another trip leaves the lander save alone. */
export function motorwayPanel(road,flight,{release,refresh,focus}) {
  const button = byId('motorway'), menu = byId('drive-plan');
  const resume = byId('continue-drive'), free = byId('free-drive');
  const assist = byId('road-cruise'), tip = byId('road-tip');
  const start = road.stops[0], finish = road.stops.at(-1);
  const destination = direction => direction > 0 ? finish : start;
  byId('road-number').textContent = road.number;
  byId('drive-title').textContent = road.name;

  function change(callback) {
    callback();
    const url = new URL(location.href);
    if (flight.motorway) url.searchParams.set('motorway',road.id);
    else url.searchParams.delete('motorway');
    history.replaceState({motorway:flight.motorway ? road.id : null},'',url);
    menu.close();
    refresh();
  }
  function launch(s,direction) {
    change(() => flight.startMotorway(s,direction));
  }
  const starts = byId('drive-starts');
  function option(title,detail,s,direction) {
    const item = document.createElement('button'), note = document.createElement('span');
    note.textContent = detail;
    item.append(title,note);
    item.onclick = () => launch(s,direction);
    starts.append(item);
  }
  option('Viaduct & tunnel','Quick drive · '+km(road.showcase),road.showcase,1);
  for (const direction of [1,-1]) {
    const from = destination(-direction);
    option(from.name+' → '+destination(direction).name,'Full route · '+road.length/1000+' km',from.s,direction);
  }

  function open() {
    release();
    const active = flight.mode === 'motorway';
    const trip = active ? flight.motorway : flight.savedMotorway;
    byId('drive-status').textContent = road.number+' · '+(active ? 'Paused' : road.length/1000+' km');
    byId('drive-save').textContent = active ? (flight.persist() ?
      'Drive saved separately on this device.' : 'Storage unavailable. Keep this tab open to continue.') :
      'Starting a drive replaces your last road trip. Your expedition stays saved separately.';
    resume.hidden = !trip;
    if (trip) {
      const travelled = road.length-Math.abs(destination(trip.direction).s-trip.s);
      resume.textContent = 'Resume '+destination(trip.direction).name+' · '+km(travelled);
    }
    resume.onclick = () => active ? menu.close() : change(() => flight.startMotorway(undefined,1,true));
    free.hidden = byId('leave-drive').hidden = !active;
    if (active) {
      free.disabled = !vergePose(road,trip);
      free.textContent = free.disabled ? 'Free drive available on open road' : 'Park on verge & drive freely';
    }
    menu.showModal();
  }
  function press(code) {
    const {motorway:trip,rover} = flight;
    if (!remaining(road,trip)) return;
    if (code === 'KeyA' || code === 'KeyD') trip.lane = code === 'KeyA' ? 0 : road.lanes.count-1;
    else if (code === 'KeyC') rover.cruise = !rover.cruise;
    else if (code === 'Equal' || code === 'Minus') adjustCruise(trip,rover,code === 'Equal' ? 10 : -10);
    else return;
    byId('vista').focus();
  }
  button.onclick = open;
  free.onclick = () => change(() => {
    stop(flight.rover);
    flight.freeDrive();
  });
  byId('leave-drive').onclick = () => change(flight.leaveMotorway);
  byId('road-menu').onclick = open;
  byId('drive-close').onclick = () => menu.close();
  menu.onclose = focus;
  menu.onkeydown = e => {
    if (e.code === 'KeyP' && !e.repeat) {
      e.stopPropagation();
      menu.close();
    }
  };
  assist.onclick = () => press('KeyC');
  byId('slower').onclick = () => press('Minus');
  byId('faster').onclick = () => press('Equal');

  function modeChanged() {
    const {mode,motorway:trip} = flight;
    byId('motorway-hud').hidden = mode !== 'motorway';
    const target = mode === 'orbit' ? 'orbit-actions' : mode === 'landed' ? 'touchdown' : 'garage';
    button.hidden = !!trip || !['orbit','landed','racer','rover'].includes(mode) || !!flight.race;
    button.textContent = 'Drive '+road.number;
    byId(target).append(button);
  }

  function update() {
    const {motorway:trip,rover} = flight;
    const {s,direction,cruiseKmh} = trip;
    const goal = destination(direction);
    const done = !remaining(road,trip);
    const next = direction > 0 ? road.stops.find(p => p.s > s) : road.stops.findLast(p => p.s < s);
    byId('kmh').textContent = Math.round(rover.speed*3.6);
    byId('road-limit').textContent = road.profile(s).limit;
    byId('road-goal').textContent = '→ '+goal.name;
    const travelled = road.length-Math.abs(goal.s-s);
    byId('road-distance').textContent = (travelled/1000).toFixed(1)+' / '+road.length/1000+' km';
    byId('road-progress').value = travelled/road.length;
    byId('road-next').textContent = done ? 'Arrived · '+goal.name :
      'Next · '+next.name+'   '+distanceText(Math.abs(next.s-s));
    assist.setAttribute('aria-pressed',rover.cruise);
    assist.querySelector('span').textContent = rover.cruise ? 'Cruise' : 'Set cruise';
    assist.querySelector('strong').textContent = cruiseKmh;
    byId('slower').disabled = done || cruiseKmh <= 60;
    byId('faster').disabled = done || cruiseKmh >= 130;
    assist.disabled = done;
    tip.textContent = done ? 'Arrived · Open Route for a new drive' :
      'A/D  Lanes    W/S  Gas & brake    C  Cruise    P  Route';
  }
  return {open,press,modeChanged,update,get paused() { return menu.open; },
    quickStart:resume => change(() => flight.startMotorway(undefined,1,resume)),
    leave:() => change(flight.leaveMotorway)};
}
