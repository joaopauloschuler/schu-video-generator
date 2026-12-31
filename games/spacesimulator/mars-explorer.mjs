import { discoveryPanel } from './mars-explorer-discover.mjs';
import { destinations } from './mars-explorer-route.mjs';
import { worldById } from 'vidgen/planet-worlds';
import { GIANTS } from 'vidgen/planet-giants';

const byId = id => document.getElementById(id);
const canvas = byId('vista');
const url = new URL(location.href);
const id = url.searchParams.get('world');
const giant = GIANTS.find(body => body.id === id);
const selected = giant ?? worldById(id);
const picker = byId('world');
for (const {id, name} of destinations) picker.add(new Option(name,id));
picker.value = selected.id;
picker.onchange = () => {
  if (picker.value === 'discover') {
    picker.value = selected.id;
    byId('discover').click();
    return;
  }
  if (picker.value === selected.id) return;
  const next = new URL(location.href);
  next.searchParams.delete('lat');
  next.searchParams.delete('lon');
  next.searchParams.delete('motorway');
  next.searchParams.set('world', picker.value);
  location.replace(next);
};
document.body.dataset.world = selected.id;
document.title = selected.name + ' · Planet Explorer';
canvas.setAttribute('aria-label', selected.name + '. ' + canvas.getAttribute('aria-label'));

if (url.searchParams.has('from')) byId('loading').textContent = 'Approaching '+selected.name+'…';
else if (giant) byId('loading').textContent = 'Mapping cloud belts…';
const game = giant
  ? (await import('./mars-explorer-giant.mjs')).giantExplorer(giant)
  : await import('./mars-explorer-solid.mjs');

export const {world,flight,draw,settlements} = game;
discoveryPanel(world,flight);
