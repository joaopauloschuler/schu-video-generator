import { RATES } from './mars-explorer-rover.mjs';
import { journeyDefaults, planTurn, startJourney } from './mars-explorer-journey.mjs';
import { roadMap } from './mars-explorer-road-map.mjs';
import { discoveries } from './mars-explorer-atlas.mjs';

const byId = id => document.getElementById('world-'+id);
const facility = {city:'City centre',airport:'Airport',spaceport:'Spaceport',shipyard:'Shipyard'};
const distance = value => value < 1000 ? Math.ceil(value)+' m' :
  (value/1000).toLocaleString('en-US',{maximumFractionDigits:value < 10000 ? 1 : 0})+' km';

function duration(metres,kmh,rate) {
  const seconds = Math.ceil(metres*3.6/kmh/rate);
  if (seconds < 60) return seconds+' s';
  const minutes = Math.ceil(seconds/60);
  return minutes < 60 ? minutes+' min' : Math.floor(minutes/60)+' h '+minutes%60+' min';
}

/** World planner and road-specific controls. The regional dashboard owns the shared instruments. */
export function worldRoads(world,flight,{change,release,focus,leave,storage}) {
  const {graph,network} = world, node = id => graph.byId.get(id);
  const defaults = journeyDefaults(network);
  const menu = byId('plan'), kind = byId('kind'), link = byId('link');
  const from = byId('from'), origin = byId('origin'), to = byId('to'), target = byId('target');
  const rate = byId('rate'), traffic = byId('traffic'), speed = byId('speed');
  const go = byId('go'), resume = byId('resume'), exit = byId('exit');
  let map, current, locked, saved, persisted, preview, options, worldName;
  const cities = [...graph.cities].sort((a,b) => a.name.localeCompare(b.name));
  for (const city of cities) for (const select of [from,to]) select.add(new Option(city.name,city.id));
  for (const value of RATES) for (const select of [rate,speed]) select.add(new Option(value+'×',value));

  function facilities(city,place,value = place.value) {
    const list = network.hub(node(city.value)).targets;
    place.replaceChildren(...list.map(id => new Option(facility[id],id)));
    place.value = list.includes(value) ? value : 'city';
  }
  function previewRoute(reset = false) {
    const editing = kind.value === 'edit', restoring = kind.value === 'saved';
    const lap = Number(kind.value) || 0, continuing = editing && current.arrived;
    const final = editing && !current.next;
    const unchanged = editing && !continuing && !link.value && to.value === current.to && target.value === current.target;
    from.disabled = origin.disabled = locked || editing || restoring || !!lap;
    to.disabled = target.disabled = restoring || final || !!lap;
    byId('turn').hidden = !editing || !current.next || continuing;
    byId('start').hidden = editing && !continuing;
    byId('options').hidden = restoring || final;
    if (editing && current.next) {
      byId('junction').textContent = 'Exit at '+node(current.next).name+' · '+distance(current.nextMetres);
    }
    options = {lap,from:from.value,origin:origin.value,to:to.value,target:target.value,
      traffic:traffic.checked,rate:Number(rate.value)};
    preview = restoring ? saved : unchanged ? current : editing ?
      planTurn(current,to.value,target.value,link.value || undefined) : startJourney(network,options);
    go.disabled = !preview;
    if (!preview) {
      byId('save').textContent = 'Route unavailable. Choose another city or start a new trip.';
      return;
    }
    if (editing && current.next && !continuing) {
      const next = preview.path[current.index+2];
      link.options[0].text = link.value ? 'Follow route' : next ? 'Follow route → '+node(next).name : 'Enter city';
    }
    const moving = (editing || restoring) && !continuing;
    const kmh = editing ? current.trip.cruiseKmh : preview.trip.cruiseKmh;
    const progress = moving ? preview.remaining : preview.length;
    byId('km').textContent = distance(progress)+(moving ? ' left' : '');
    byId('time').textContent = preview.arrived ? 'Parked · '+facility[preview.target] :
      '≈ '+duration(progress,kmh,Number(rate.value))+' at '+kmh+' km/h';
    const stops = preview.path.slice(preview.index).map(node).filter(n => n.kind === 'city');
    byId('via').textContent = stops.map(n => n.name).join(' → ')+(preview.path.length === 1 ?
      ' · '+facility[preview.origin]+' → '+facility[preview.target] : '');
    const position = editing ? flight.rover.up : restoring ? saved.deck.up : null;
    byId('you').hidden = !position;
    byId('hint').textContent = final ? 'On the final approach. Pick another destination after parking.' :
      restoring || lap ? 'Zoom in and drag to explore the route.' : 'Tap a city to set your destination. Zoom in and drag to pan.';
    map(preview,position,reset);
    go.textContent = restoring || unchanged ? 'Resume '+(preview.free ? 'free drive' : node(preview.to).name) :
      editing ? continuing ? 'Drive onward' : 'Apply route' : lap ? 'Start W1 lap' : 'Start drive';
    resume.hidden = !current || unchanged;
    resume.textContent = current?.arrived ? 'Back to car' : 'Resume original route';
    byId('save').textContent = current && !persisted ? 'Storage unavailable. Keep this tab open.' :
      editing ? 'Drive saved · '+current.charges+' charging stops · '+distance(current.metres)+' driven' :
      restoring ? 'Saved drive · '+distance(saved.metres)+' driven' :
      'New drives replace the World roads save on '+worldName+'. '+
      (world.motorway ? 'Your '+world.motorway.number+' trip and expedition stay separate.' : 'Your expedition stays separate.');
  }

  function configure() {
    const source = kind.value === 'edit' ? current : kind.value === 'saved' ? saved : null;
    const lap = Number(kind.value) || 0, onward = kind.value === 'edit' && current.arrived;
    from.value = onward ? source.to : source?.from ?? defaults.from;
    facilities(from,origin,onward ? source.target : source?.origin ?? defaults.origin);
    to.value = lap ? from.value : onward ? source.from : source?.to ?? defaults.to;
    facilities(to,target,lap ? origin.value : onward ? source.origin : source?.target ?? 'city');
    if (source) {
      rate.value = source.rate;
      traffic.checked = source.trafficEnabled;
    }
    link.replaceChildren(new Option('Follow route',''));
    if (current?.next) {
      const hub = network.hub(node(current.next));
      for (const arm of hub.arms) if (arm.edge) link.add(new Option(arm.number+' → '+arm.name,arm.to));
    }
    previewRoute(true);
  }
  function open(shipyard = false) {
    release();
    current = flight.journey;
    locked = shipyard && !!world.shipyard;
    persisted = current && flight.persist();
    saved = !current && !locked && flight.savedJourney;
    worldName = world.systemSeed == null ? world.name : discoveries(storage).name(world);
    byId('status').textContent = worldName+' · '+graph.cities.length+' cities'+(current ? ' · Paused' : '');
    byId('map').ariaLabel = worldName+' highway map. Select a destination here or use the city menus.';
    kind.replaceChildren();
    if (current) kind.add(new Option(current.arrived ? 'Continue from '+node(current.to).name :
      current.lap ? 'Current W1 lap · '+(current.lap > 0 ? 'East' : 'West') : 'Current route','edit'));
    else if (saved) kind.add(new Option('Saved · '+node(saved.from).name+' → '+node(saved.to).name,'saved'));
    kind.add(new Option('New city trip','new'));
    kind.add(new Option('W1 · World lap eastbound','1'));
    kind.add(new Option('W1 · World lap westbound','-1'));
    byId('leave').hidden = !current;
    rate.value = 1;
    traffic.checked = true;
    menu.showModal();
    map ??= roadMap(byId('map'),world,id => {
      if (to.disabled) return;
      to.value = id;
      to.onchange();
    });
    configure();
    menu.scrollTop = 0;
  }
  function apply() {
    if (kind.value === 'saved') return flight.resumeJourney();
    if (kind.value !== 'edit') return flight.startJourney(options);
    if (preview !== current && !flight.routeJourney(options.to,options.target,link.value || undefined)) return false;
    flight.setJourneyTraffic(options.traffic);
    if (options.rate !== current.rate) flight.setJourneyRate(options.rate);
    flight.persist();
    return true;
  }
  kind.onchange = configure;
  from.onchange = () => { facilities(from,origin); previewRoute(true); };
  to.onchange = () => { facilities(to,target); previewRoute(true); };
  link.onchange = () => previewRoute(true);
  origin.onchange = target.onchange = rate.onchange = traffic.onchange = () => previewRoute();
  go.onclick = () => {
    if (apply()) change();
    else byId('save').textContent = 'Drive unavailable. Select a new route.';
  };
  byId('roads').onclick = () => open();
  byId('leave').onclick = leave;
  byId('close').onclick = resume.onclick = () => menu.close();
  exit.onclick = () => open();
  speed.onchange = () => {
    flight.setJourneyRate(Number(speed.value));
    flight.persist();
    focus();
  };
  function cycle() {
    const rate = flight.journey.rate;
    speed.value = RATES[(RATES.indexOf(rate)+1)%RATES.length];
    speed.onchange();
  }
  function guidance(j,locked) {
    const road = j.road, nav = j.trip.navigation;
    const arm = j.hub?.arms.find(a => a.to && a.to === j.next);
    const next = j.next && node(j.next).name;
    const turn = j.path[j.index+2];
    const name = node(j.to).name;
    const charge = nav?.target === 'service';
    const destination = facility[j.target];
    const line = j.arrived ? 'Parked · '+destination+' · '+distance(j.metres) :
      charge && locked ? 'Charging stop · '+(nav.returning ? 'Rejoining' : 'Approach') :
      !road && next ? distance(j.trip.hubPath.length-nav.metres)+' to motorway' :
      !next ? 'Arriving · '+destination : next+' · '+distance(j.nextMetres);
    const title = j.lap && !j.arrived ? 'Lap '+(j.lap > 0 ? 'east' : 'west') : name;
    exit.hidden = !next || j.arrived;
    exit.textContent = turn ? '↗ '+node(turn).name : '↗ '+destination;
    speed.hidden = j.arrived;
    if (+speed.value !== j.rate) speed.value = j.rate;
    byId('shipyard').hidden = !world.shipyard || !j.arrived || j.target !== 'shipyard';
    return {number:road?.number ?? arm?.number ?? 'City',title,line,
      remaining:j.arrived ? 'Arrived' : distance(j.remaining),progress:j.metres/j.length};
  }
  return {open,menu,cycle,guidance};
}
