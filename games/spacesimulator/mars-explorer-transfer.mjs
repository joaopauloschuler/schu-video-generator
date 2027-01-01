import { boarding } from './mars-explorer-voyage.mjs';
import { calendar } from './universe-bearing.mjs';
import { course, voyagePlace } from './universe-voyage.mjs';
import { inspectFlight } from './yard-flight.mjs';
import { number, reading } from './yard-ui.mjs';
import { arrivalURL, departurePad, destination, destinations, LEG_SECONDS } from './mars-explorer-route.mjs';
import { transferView } from './mars-explorer-ship.mjs';
import { metres } from './mars-explorer-targeting.mjs';

const byId = id => document.getElementById(id);

/** Keep the expedition frozen at its last dock while the guided ship flies the route. */
export function transfers(world,flight,visit,{renderer,drawGlobe,release,finish,canSave}) {
  const board = byId('boarding'), journey = byId('journey');
  const route = byId('fly-world'), design = byId('ship-design');
  const next = byId('journey-next'), pause = byId('journey-pause');
  let view, pad, elapsed, paused, crossing, target, departed = false;
  const {arrival,session} = visit;
  const voyage = boarding(world.id,session.store);
  const helm = byId('helm'), take = byId('take-helm');
  const depart = byId('depart'), report = byId('course');
  const unsaved = 'Could not save the expedition or settlements. Keep this tab open.';
  helm.hidden = false;
  helm.title = session.voyage.flight.blueprint.name+' · '+voyagePlace(session.voyage);
  let quoted, selected;
  function canLeave() {
    return !visit.stopped && !departed && flight.checkpoint() && (canSave?.() ?? true);
  }
  helm.onclick = event => {
    if (!canLeave()) {
      event.preventDefault();
      if (!visit.stopped) window.alert(unsaved);
    }
  };
  for (const body of destinations) {
    if (body.id !== world.id) route.add(new Option(body.name,body.id));
  }
  if (arrival?.from.systemSeed != null) route.add(new Option(arrival.from.name,arrival.from.id));
  route.value = arrival?.from.id ?? (world.id === 'earth' ? 'moon' : 'earth');

  function problem(error) {
    report.textContent = error.message;
    depart.disabled = true;
  }
  function quote() {
    try {
      const v = voyage.prepare();
      selected = route.value;
      quoted = session.voyage;
      const leg = course(v,selected);
      report.textContent = leg.ok ? calendar(v.genesis.month)+' · '+number(inspectFlight(v.flight).fuelKg,1)+
        ' kg fuel · '+v.crew.length+' crew · '+leg.drive+' · '+leg.months+' months to arrival · '+
        reading(leg.burnKg,2)+' kg burn' : leg.reason;
      depart.disabled = !leg.ok;
    } catch (error) { problem(error); }
  }
  function boardShip(id) {
    if (visit.stopped || departed || board.open || journey.open) return;
    pad = departurePad(flight);
    if (!pad && flight.mode !== 'orbit') {
      if (id) window.alert('Board at a spaceport or return to orbit to travel to another world.');
      return;
    }
    if (id) {
      const body = destination(id);
      if (!body || id === world.id) return;
      if (![...route.options].some(option => option.value === id)) route.add(new Option(body.name,id));
      route.value = id;
    }
    release();
    if (!canLeave()) {
      if (!visit.stopped) window.alert(unsaved);
      return;
    }
    const v = session.voyage;
    design.replaceChildren(new Option(v.flight.blueprint.name));
    design.disabled = true;
    byId('design-source').textContent = 'Universe · '+voyagePlace(v);
    byId('berth').textContent = pad ? pad.town.site.name+' · Spaceport' : world.name+' orbit';
    depart.textContent = pad ? 'Launch' : 'Depart';
    take.textContent = 'Return to helm · '+voyagePlace(v);
    byId('departure-note').textContent =
      pad && flight.journey ? 'Choose World roads on your return to resume at this spaceport.' :
      pad && flight.motorway ? 'Your drive stays saved here. Choose Drive '+world.motorway.number+' to resume it on your return.' :
      pad ? 'Your expedition stays at the pad. Choose a landing site on arrival.' :
      'Choose a landing or entry site on arrival.';
    quote();
    board.showModal();
  }
  route.onchange = quote;
  byId('board-ship').onclick = byId('orbit-ship').onclick = () => boardShip();
  byId('cancel-trip').onclick = () => board.close();
  take.onclick = () => helm.click();
  depart.onclick = () => {
    if (!board.open || depart.disabled || departed || visit.stopped) return;
    try {
      if (session.voyage !== quoted || route.value !== selected)
        throw new Error('The route changed. Reopen Board ship.');
      if (pad ? departurePad(flight)?.town !== pad.town : flight.mode !== 'orbit')
        throw new Error('Board at a spaceport or return to orbit first.');
      const to = destination(selected);
      const ship = voyage.depart(null,to?.id);
      departed = true;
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
  byId('resume-expedition').onclick = byId('load-save').onclick = () =>
    location.replace('mars-explorer.html?world='+world.id+'&expedition');
  document.addEventListener('visibilitychange',() => {
    if (document.hidden && journey.open && !paused && !pause.hidden) togglePause();
  });

  function draw(dt,settle) {
    if (visit.stopped || byId('atlas').open || board.open || byId('replace-save').open || crossing) return true;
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

  if (arrival) start(arrival.from,world,session.voyage.flight);
  return {draw,boardShip,get departed() { return departed; },
    get busy() { return byId('atlas').open || board.open || journey.open || byId('replace-save').open; }};
}
