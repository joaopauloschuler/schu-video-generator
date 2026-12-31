import { WORLDS, worldById } from 'vidgen/planet-worlds';
import { GIANTS } from 'vidgen/planet-giants';

const byId = id => document.getElementById(id);
const canvas = byId('vista');
const url = new URL(location.href);
const id = url.searchParams.get('world');
const giant = GIANTS.find(body => body.id === id);
const selected = giant ?? worldById(id);
const picker = byId('world');
for (const {id, name} of [...WORLDS,...GIANTS]) picker.add(new Option(name,id));
picker.value = selected.id;
picker.onchange = () => {
  if (picker.value === selected.id) return;
  url.searchParams.set('world', picker.value);
  location.replace(url);
};
document.body.dataset.world = selected.id;
document.title = selected.name + ' · Planet Explorer';
canvas.setAttribute('aria-label', selected.name + '. ' + canvas.getAttribute('aria-label'));

if (giant) byId('loading').textContent = 'Mapping cloud belts…';
const game = giant
  ? (await import('./mars-explorer-giant.mjs')).giantExplorer(giant)
  : await import('./mars-explorer-solid.mjs');

export const {world,flight,draw,settlements} = game;
