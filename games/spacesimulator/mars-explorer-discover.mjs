import { generateSystem } from 'vidgen/planet-exoplanets';
import { discoveries, discoveryURL } from './mars-explorer-atlas.mjs';

const byId = id => document.getElementById(id);
const node = (tag,text) => {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
};

/** Keep the map, world menu and boarding destinations on the same seed. */
export function discoveryPanel(world,flight) {
  const book = discoveries();
  book.visit(world);
  const atlas = byId('atlas'), seed = byId('seed'), recent = byId('discoveries');
  const picker = byId('world'), routes = byId('fly-world');
  const alias = byId('alias'), status = byId('name-status'), address = byId('share-address');
  let system;
  function visit(id) {
    if (id === world.id) return atlas.close();
    const url = new URL(location.href);
    url.search = '';
    url.searchParams.set('world',id);
    location.replace(url);
  }
  function catalogue(select) {
    const selected = select.value;
    select.querySelector('optgroup')?.remove();
    const group = document.createElement('optgroup');
    group.label = system.name+' · '+system.seed;
    for (const body of system.worlds) {
      if (select === routes && body.id === world.id) continue;
      // Retain the return destination added during a ship arrival.
      if ([...select.options].some(option => option.value === body.id)) continue;
      group.append(new Option(book.name(body),body.id));
    }
    select.append(group);
    if ([...select.options].some(option => option.value === selected)) select.value = selected;
    else if (select === picker) select.value = world.id;
  }
  function map(number) {
    system = generateSystem(number);
    seed.value = number;
    byId('system-name').textContent = system.name+' · '+number;
    const stars = byId('stars');
    stars.textContent = system.binary ? 'Binary suns' : 'Single sun';
    stars.classList.toggle('binary',system.binary);
    const list = byId('bodies');
    list.replaceChildren();
    for (const body of system.worlds) {
      const row = node('button',''), globe = node('i','');
      row.className = body.kind;
      if (body.parentId) row.classList.add('moon');
      if (world.id === body.id) row.setAttribute('aria-current','true');
      if (body.rings) globe.classList.add('ringed');
      const details = node('span','');
      const info = (body.parentId ? 'Moon · ' : '')+body.label+(body.rings ? ' · Rings' : '');
      details.append(node('b',book.name(body)),node('span',info));
      const size = node('span','');
      size.append(node('b',body.gravity.toFixed(2)+' m/s²'),node('span','R '+body.radius/1000+' km'));
      row.append(globe,details,size);
      row.onclick = () => visit(body.id);
      list.append(row);
    }
    catalogue(picker);
    catalogue(routes);
    if (world.systemSeed != null) {
      // Keep the occupied world selectable even while previewing another system.
      const current = [...picker.options].find(option => option.value === world.id);
      if (current) current.text = book.name(world);
      else picker.add(new Option(book.name(world),world.id));
      picker.value = world.id;
      document.title = book.name(world)+' · Planet Explorer';
      byId('current-world').textContent = book.name(world)+' · '+world.systemSeed;
    }
    const entries = book.entries;
    recent.hidden = !entries.length;
    recent.replaceChildren(new Option('Revisit a discovery…',''));
    for (const body of entries) recent.add(new Option(book.name(body)+' · '+body.systemSeed,body.id));
  }

  recent.onchange = () => { if (recent.value) visit(recent.value); };
  byId('generate').onsubmit = event => {
    event.preventDefault();
    map(seed.valueAsNumber);
  };
  byId('shuffle').onclick = () => map(Math.floor(Math.random()*4294967296));
  byId('discovery').hidden = world.systemSeed == null;
  byId('rename').onsubmit = event => {
    event.preventDefault();
    if (!book.rename(world,alias.value.trim())) {
      status.textContent = 'Start with a letter or number. Use letters, numbers, spaces, dots, apostrophes, underscores or hyphens.';
      return;
    }
    status.textContent = book.saved ? 'Name saved on this device.' : 'Storage unavailable. Name lasts until reload.';
    map(system.seed);
  };
  byId('share').onclick = async () => {
    address.value = discoveryURL(location.href,world,flight).href;
    address.hidden = false;
    address.select();
    try {
      await navigator.clipboard.writeText(address.value);
      status.textContent = 'Copied the seed, world and coordinates. Local names and saves stay here.';
    } catch {
      status.textContent = 'Copy the selected link to share this location.';
    }
  };
  byId('discover').onclick = () => {
    recent.value = '';
    address.hidden = true;
    status.textContent = book.saved ? 'Names stay on this device. Links share the seed and coordinates.' :
      'Local storage unavailable. Copy a link to return.';
    alias.value = book.name(world) === world.name ? '' : book.name(world);
    atlas.showModal();
    atlas.scrollTop = 0;
  };
  byId('atlas-close').onclick = () => atlas.close();
  atlas.onclose = () => byId('vista').focus();
  map(world.systemSeed ?? book.entries[0]?.systemSeed ?? 813);
}
