import { createLibrary } from './yard-library.mjs';
import { starter } from './yard-blueprint.mjs';
import { arrivalURL, departurePad, destination, destinations, LEG_SECONDS } from './mars-explorer-route.mjs';
import { transferView } from './mars-explorer-ship.mjs';
import { metres } from './mars-explorer-targeting.mjs';

const byId = id => document.getElementById(id);

/** Keep the expedition frozen at its last dock while the guided ship flies the route. */
export function transfers(world,flight,arrival,{renderer,drawGlobe,release,finish,canSave}) {
  const board = byId('boarding'), journey = byId('journey');
  const route = byId('fly-world'), design = byId('ship-design');
  const next = byId('journey-next'), pause = byId('journey-pause');
  let view, pad, ships, elapsed, paused, crossing, target;
  const defaultShip = starter('carrier');
  for (const body of destinations) {
    if (body.id !== world.id) route.add(new Option(body.name,body.id));
  }
  if (arrival?.from.systemSeed != null) route.add(new Option(arrival.from.name,arrival.from.id));
  route.value = arrival?.from.id ?? (world.id === 'earth' ? 'moon' : 'earth');

  function boardShip() {
    pad = departurePad(flight);
    if (!pad && flight.mode !== 'orbit') return;
    release();
    ships = createLibrary().list;
    design.replaceChildren(new Option(defaultShip.name,''));
    for (const ship of ships) design.add(new Option(ship.name,ship.id));
    if (ships.some(ship => ship.id === arrival?.ship)) design.value = arrival.ship;
    byId('berth').textContent = pad ? pad.town.site.name+' · Spaceport' : world.name+' orbit';
    byId('depart').textContent = pad ? 'Launch' : 'Depart';
    const saved = (!pad || flight.persist()) && (canSave?.() ?? true);
    byId('departure-note').textContent = !saved ?
      'Local save unavailable. Leaving can lose unsaved progress.' :
      pad && flight.journey ? 'Choose World roads on your return to resume at this spaceport.' :
      pad && flight.motorway ? 'Your drive stays saved here. Choose Drive '+world.motorway.number+' to resume it on your return.' :
      pad ? 'Your expedition stays at the pad. Choose a landing site on arrival.' :
      'Choose a landing or entry site on arrival.';
    board.showModal();
  }
  byId('board-ship').onclick = byId('orbit-ship').onclick = boardShip;
  byId('cancel-trip').onclick = () => board.close();
  byId('depart').onclick = () => {
    board.close();
    const ship = ships.find(candidate => candidate.id === design.value) ?? defaultShip;
    start(world,destination(route.value),ship);
  };

  function start(from,to,ship) {
    target = to;
    paused = crossing = false;
    elapsed = 0;
    view = transferView(renderer,drawGlobe,world,flight.site,ship,pad,from.id !== world.id);
    byId('journey-route').textContent = from.name+' → '+to.name;
    byId('journey-ship').textContent = ship.name;
    byId('resume-expedition').hidden = true;
    byId('journey-progress').value = 0;
    pause.textContent = 'Pause';
    pause.hidden = next.hidden = false;
    document.body.dataset.travel = '';
    journey.showModal();
  }
  const arriving = () => target.id === world.id;
  function togglePause() {
    paused = !paused;
    pause.textContent = paused ? 'Resume' : 'Pause';
  }
  function advance() {
    if (crossing) return;
    if (paused) togglePause();
    if (elapsed < view.launch) elapsed = view.launch;
    else if (elapsed < view.launch+LEG_SECONDS) elapsed = view.launch+LEG_SECONDS;
    else if (arriving()) {
      view.dispose();
      view = null;
      journey.close();
      delete document.body.dataset.travel;
      finish();
      byId('vista').focus();
    }
  }
  next.onclick = advance;
  pause.onclick = togglePause;
  journey.oncancel = e => {
    e.preventDefault();
    if (!pause.hidden) togglePause();
  };
  journey.onkeydown = e => {
    if (e.code === 'KeyP' && !pause.hidden && !e.repeat) togglePause();
  };
  byId('resume-expedition').onclick = () => location.reload();
  document.addEventListener('visibilitychange',() => {
    if (document.hidden && journey.open && !paused && !pause.hidden) togglePause();
  });

  function draw(dt,settle) {
    if (byId('atlas').open || board.open || byId('replace-save').open || crossing) return true;
    if (!view) return false;
    if (!settle && (paused || pause.hidden)) return true;
    const duration = view.launch+LEG_SECONDS;
    if (!paused) elapsed = Math.min(duration,elapsed+dt);
    const arrived = arriving();
    if (!arrived && elapsed === duration) {
      crossing = true;
      byId('journey-stage').textContent = 'Approaching '+target.name+'…';
      location.replace(arrivalURL(location.href,world,target,design.value));
      return true;
    }
    const frame = view.draw(elapsed,innerWidth,innerHeight,settle);
    const fraction = elapsed/duration;
    byId('journey-progress').value = (fraction+Number(arrived))/2;
    byId('journey-stage').textContent = frame ? 'Ascent · '+metres(frame.altitude) :
      arrived ? fraction === 1 ? 'In orbit' : fraction < .58 ? 'Approach' : 'Orbit insertion' :
      elapsed-view.launch < 2 ? world.name+' orbit' : 'Transfer';
    next.textContent = frame ? 'Skip ascent' : fraction < 1 ? 'Skip' : world.climate ? 'Choose landing site' : 'Choose entry site';
    if (fraction === 1) {
      pause.hidden = true;
      byId('resume-expedition').hidden = !flight.previousSite;
      next.focus();
    }
    return true;
  }

  if (arrival) {
    const url = new URL(location.href);
    url.searchParams.delete('from');
    url.searchParams.delete('ship');
    history.replaceState(null,'',url);
    const ship = createLibrary().list.find(candidate => candidate.id === arrival.ship) ?? defaultShip;
    start(arrival.from,world,ship);
  }
  return {draw,boardShip,get busy() { return byId('atlas').open || board.open || journey.open || byId('replace-save').open; }};
}
