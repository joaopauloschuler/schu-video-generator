import { boarding } from './mars-explorer-voyage.mjs';
import { calendar } from './universe-bearing.mjs';
import { course, destinationName, helmIssue } from './universe-voyage.mjs';
import { createFlight, inspectFlight } from './yard-flight.mjs';
import { number } from './yard-ui.mjs';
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
  const voyage = boarding(world.id), {store} = voyage;
  const current = store.voyage, helm = byId('helm'), take = byId('take-helm');
  const depart = byId('depart'), report = byId('course');
  const defaultShip = starter('carrier');
  const where = current && destinationName(current.transit?.to ?? current.here);
  const berth = current?.transit ? 'En route to '+where : where+' orbit';
  const unsaved = 'Could not save the expedition or settlements. Keep this tab open.';
  helm.hidden = !current;
  if (current) helm.title = current.flight.blueprint.name+' · '+berth;
  let saved;
  function canLeave() {
    return (!(flight.rover || flight.mode === 'landed') || flight.persist()) && (canSave?.() ?? true);
  }
  helm.onclick = event => {
    if (!canLeave()) {
      event.preventDefault();
      window.alert(unsaved);
    }
  };
  for (const body of destinations) {
    if (body.id !== world.id) route.add(new Option(body.name,body.id));
  }
  if (arrival?.from.systemSeed != null) route.add(new Option(arrival.from.name,arrival.from.id));
  route.value = arrival?.from.id ?? (world.id === 'earth' ? 'moon' : 'earth');

  function blueprint() {
    return current?.flight.blueprint ?? ships[design.selectedIndex];
  }
  function problem(error) {
    report.textContent = error.message;
    depart.disabled = true;
    if (!current && !store.invalid) take.disabled = true;
  }
  function quote() {
    depart.disabled = take.disabled = !saved;
    if (!saved) return;
    try {
      const v = voyage.prepare(blueprint());
      const leg = course(v,route.value);
      report.textContent = leg.ok ? calendar(v.genesis.month)+' · '+number(inspectFlight(v.flight).fuelKg,1)+
        ' kg fuel · '+v.crew.length+' crew · '+leg.months+' months to arrival · '+number(leg.burnKg,2)+' kg burn' : leg.reason;
      depart.disabled = !leg.ok;
    } catch (error) { problem(error); }
  }
  function boardShip() {
    pad = departurePad(flight);
    if (!pad && flight.mode !== 'orbit') return;
    release();
    const library = !current && createLibrary();
    ships = current ? [current.flight.blueprint] : [defaultShip,...library.list];
    design.replaceChildren(...ships.map(ship => new Option(ship.name,ship.id)));
    if (!current && library.draft) {
      ships.push(library.draft);
      design.add(new Option('Draft · '+library.draft.name,'draft'));
    }
    if (!current && library.list.some(ship => ship.id === arrival?.ship)) design.value = arrival.ship;
    design.disabled = !!current;
    byId('design-source').textContent = current ? 'Universe · '+berth : 'New voyage · Starts here with this ship';
    byId('berth').textContent = pad ? pad.town.site.name+' · Spaceport' : world.name+' orbit';
    depart.textContent = pad ? 'Launch' : 'Depart';
    take.textContent = current ? 'Return to helm · '+berth : store.invalid ? 'Manage voyage' : 'Start voyage at the helm';
    saved = canLeave();
    report.textContent = '';
    byId('departure-note').textContent = !saved ? unsaved :
      pad && flight.journey ? 'Choose World roads on your return to resume at this spaceport.' :
      pad && flight.motorway ? 'Your drive stays saved here. Choose Drive '+world.motorway.number+' to resume it on your return.' :
      pad ? 'Your expedition stays at the pad. Choose a landing site on arrival.' :
      'Choose a landing or entry site on arrival.';
    quote();
    board.showModal();
  }
  design.onchange = route.onchange = quote;
  byId('board-ship').onclick = byId('orbit-ship').onclick = boardShip;
  byId('cancel-trip').onclick = () => board.close();
  take.onclick = () => {
    try {
      if (store.invalid) return location.assign('universe.html#voyage');
      if (!current) voyage.takeHelm(blueprint());
      location.assign('universe.html');
    } catch (error) { problem(error); }
  };
  depart.onclick = () => {
    try {
      const to = destination(route.value);
      const ship = voyage.depart(blueprint(),to?.id);
      board.close();
      start(world,to,ship);
    } catch (error) { problem(error); }
  };

  function start(from,to,ship) {
    target = to;
    paused = crossing = false;
    elapsed = 0;
    view = transferView(renderer,drawGlobe,world,flight.site,ship,pad,from.id !== world.id);
    byId('journey-route').textContent = from.name+' → '+to.name;
    byId('journey-ship').textContent = ship.blueprint.name;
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
      try {
        const v = voyage.arrive();
        location.replace(v.incident ? 'universe.html' : arrivalURL(location.href,world,target));
      } catch (error) {
        byId('journey-stage').textContent = error.message;
        pause.hidden = true;
        next.textContent = 'Return to helm';
        next.onclick = () => location.assign('universe.html');
      }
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
    if (current && !helmIssue(current,world.id)) start(arrival.from,world,current.flight);
    else {
      // A legacy trip link can replay the approach, but never edits a voyage.
      const design = createLibrary().list.find(candidate => candidate.id === arrival.ship);
      let ship;
      try { ship = createFlight(design ?? defaultShip); }
      catch { ship = createFlight(defaultShip); }
      start(arrival.from,world,ship);
    }
  }
  return {draw,boardShip,get busy() { return byId('atlas').open || board.open || journey.open || byId('replace-save').open; }};
}
