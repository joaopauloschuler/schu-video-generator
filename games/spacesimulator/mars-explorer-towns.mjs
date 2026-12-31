import { createCity } from 'vidgen/planet-city';

const byId = id => document.getElementById(id);

/** Keep only nearby cities resident, including on a steered approach from a different site. */
export function cityView(scene,world) {
  const visible = new Map();
  return camera => {
    const range = town => camera.position.distanceToSquared(town.origin);
    const nearby = world.settlements.filter(town => range(town) < 20000**2)
      .sort((a,b) => range(a)-range(b)).slice(0,4);
    for (const town of nearby) {
      if (visible.has(town)) continue;
      const city = createCity(world,town);
      scene.add(city.object);
      visible.set(town,city);
    }
    for (const [town,city] of visible) {
      if (nearby.includes(town)) {
        city.update(camera);
        continue;
      }
      city.dispose();
      visible.delete(town);
    }
  };
}

/** Choose a destination from orbit, build on the ground or retarget the rover compass. */
export function townPanel(book,flight,{open,close,choose,rebuild,locationText}) {
  const panel = byId('towns'), picker = byId('town'), status = byId('construction-status');
  const route = byId('route'), grow = byId('grow'), found = byId('found');
  const button = byId('settlements'), name = byId('town-name');
  const selected = () => book.towns[picker.selectedIndex];
  const pose = () => flight.rover ?? flight.sample();
  const occupied = () => [flight.sample().up,flight.rover?.up].filter(Boolean);
  let beacon;
  function refresh(current) {
    const orbit = flight.mode === 'orbit';
    const near = orbit ? {} : book.nearest(pose().up);
    const local = near.range <= 400 ? near.town : null;
    picker.replaceChildren(...book.towns.map(t => new Option(t.site.name,t.site.id)));
    if (current) picker.value = current.site.id;
    else if (near.town) picker.value = near.town.site.id;
    else if (book.towns.some(t => t.site.id === flight.site.id)) picker.value = flight.site.id;
    byId('directory').hidden = !book.towns.length;
    const town = selected();
    if (town) {
      const {site} = town;
      const tier = town.spaceport ? 'Spaceport city' : town.airport ? 'Airport town' : 'Outpost';
      byId('town-info').textContent = tier+' · '+locationText(site.lat,site.lon);
      byId('visit').hidden = !orbit;
      byId('bearings').hidden = !flight.rover;
      byId('to-airport').hidden = !town.airport;
      byId('to-port').hidden = !town.spaceport;
    }
    const allowed = !orbit && !flight.rover?.airtime;
    found.hidden = !allowed || !!local;
    grow.hidden = !allowed || !local || local !== town || !!town.spaceport;
    if (!grow.hidden) grow.textContent = town.airport ? 'Build spaceport and city' : 'Build airport and district';
    byId('town-tip').textContent = orbit ? 'Land on dry ground to found a settlement.'
      : !allowed ? 'Finish your jump before building.'
      : !local ? 'Survey the ground ahead and build a road loop and the first blocks.'
      : local !== town ? 'Come within 400 m of the town centre to develop it.'
      : town.spaceport && !town.airport ? 'Follow the avenue and turn right for the spaceport.'
      : town.spaceport ? 'Follow the avenue to the airport. Turn right before the runway for the spaceport.'
      : 'Expand the settlement here or return from orbit at any time.';
    byId('storage-warning').hidden = book.saved;
  }
  function build(result) {
    if (result.error) {
      status.textContent = result.error;
      return;
    }
    rebuild();
    refresh(result.town);
    status.textContent = result.town.site.name+(book.saved ? ' saved on this device.' : ' built.');
    name.value = '';
  }
  found.onsubmit = e => {
    e.preventDefault();
    build(book.found(name.value,pose(),occupied()));
  };
  grow.onclick = () => build(book.grow(selected(),occupied()));
  button.onclick = () => {
    open();
    status.textContent = '';
    refresh();
    panel.showModal();
  };
  picker.onchange = () => {
    status.textContent = '';
    refresh(selected());
  };
  byId('visit').onclick = () => {
    panel.close();
    choose(selected().site);
  };
  byId('town-close').onclick = () => panel.close();
  panel.onclose = close;
  route.onclick = e => {
    const key = e.target.dataset.target;
    if (!key) return;
    const town = selected(), target = town[key];
    beacon = key === 'lander' ? null : {
      up:target ? town.pose(target.x,target.z).up : town.up,
      label:e.target.textContent+' ',
    };
    panel.close();
  };
  return {
    get beacon() { return beacon; },
    reset() { beacon = null; },
    update() { button.disabled = !['orbit','landed','rover','racer'].includes(flight.mode) || !!flight.race || !!flight.rover?.returning; },
  };
}
