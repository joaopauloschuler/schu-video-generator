import { discoveryPanel } from './mars-explorer-discover.mjs';
import { destinations } from './mars-explorer-route.mjs';
import { enterExplorer } from './mars-explorer-entry.mjs';
import { GIANTS } from 'vidgen/planet-giants';

export let world,flight,draw,settlements;
const byId = id => document.getElementById(id);
const canvas = byId('vista'), picker = byId('world');

await enterExplorer(async visit => {
  const {base,arrival,storage} = visit;
  const giant = GIANTS.find(body => body.id === base.id);
  for (const {id,name} of destinations) picker.add(new Option(name,id));
  picker.value = base.id;
  document.body.dataset.world = base.id;
  document.title = base.name+' · Planet Explorer';
  canvas.setAttribute('aria-label',base.name+'. '+canvas.getAttribute('aria-label'));

  if (arrival) byId('loading').textContent = 'Approaching '+base.name+'…';
  else if (giant) byId('loading').textContent = 'Mapping cloud belts…';
  const game = giant
    ? (await import('./mars-explorer-giant.mjs')).giantExplorer(giant,visit)
    : await import('./mars-explorer-solid.mjs');
  ({world,flight,draw,settlements} = game);
  picker.onchange = () => {
    const id = picker.value;
    picker.value = world.id;
    if (id === 'discover') byId('discover').click();
    else if (id !== world.id) game.travel.boardShip(id);
  };
  discoveryPanel(world,flight,storage,game.travel.boardShip);
  window.addEventListener('pagehide',() => {
    if (!visit.stopped && !game.travel.departed) flight.checkpoint();
  });
});
