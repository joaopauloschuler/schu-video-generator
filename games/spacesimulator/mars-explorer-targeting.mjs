import * as THREE from 'three';

const byId = id => document.getElementById(id);
const canvas = byId('vista'), targeting = byId('targeting'), pin = byId('pin');
const coordinates = byId('coordinates');

export function locationText(lat, lon) {
  return Math.abs(lat).toFixed(4)+'°'+(lat < 0 ? 'S' : 'N')+'  '+Math.abs(lon).toFixed(4)+'°'+(lon < 0 ? 'W' : 'E');
}
export function metres(value) {
  return value >= 10000 ? Math.round(value/1000)+' km' : value >= 1000 ?
    (value/1000).toFixed(2)+' km' : value.toFixed(value < 100 ? 1 : 0)+' m';
}

/** Place the orbit camera beside the controls on desktop and above them on phones. */
export function orbitLayout(renderer,camera) {
  const layout = {};
  const w = innerWidth, h = innerHeight;
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.6, 1750/Math.max(w,h)));
  renderer.setSize(w,h,false);
  const hidden = targeting.hidden;
  targeting.hidden = false;
  const side = targeting.getBoundingClientRect();
  targeting.hidden = hidden;
  const portrait = matchMedia('(max-width:759px) and (orientation:portrait)').matches;
  const width = portrait ? w : w-side.right;
  const height = portrait ? side.top-130 : h-115;
  const radius = Math.max(70, Math.min(width*.46, height*.48));
  layout.dx = portrait ? 0 : side.right/2;
  layout.dy = portrait ? (height-h)/2+85 : 0;
  layout.radius = radius;
  layout.focal = .5*h / Math.tan(THREE.MathUtils.degToRad(camera.fov/2));
  return {...layout, width, height};
}

export function placePin(camera,point) {
  const front = camera.position.dot(point) > point.lengthSq();
  const screen = point.project(camera);
  const x = (1+screen.x)*innerWidth/2, y = (1-screen.y)*innerHeight/2;
  pin.hidden = !front || Math.abs(screen.x) > 1 || Math.abs(screen.y) > 1;
  pin.classList.toggle('compact', x > innerWidth-220);
  pin.style.left = x+'px';
  pin.style.top = y+'px';
}

const symbols = {
  city: "M2 21h20M3 21V9h6v12m0 0V3h7v18m0-9h5v9M12 7h1m-1 4h1m-1 4h1M6 13v2",
  forest: "M7 4 2 12h3l-4 6h12l-4-6h3zM7 18v4M14 9l3-6 5 9h-3l4 6h-8m2 0v4",
  sea: "M2 9q3-4 6 0t6 0 7 0M2 14q3-4 6 0t6 0 7 0M2 19q3-4 6 0t6 0 7 0",
  rays: 'M12 2v4M12 18v4M2 12h4M18 12h4M5 5l3 3m8 8 3 3M5 19l3-3m8-8 3-3M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
  rift: 'M1 5h7l3 15h3l3-15h6M1 10h5l1 5M18 11h5',
  olympus: 'M1 20l8-13h6l8 13zM6 12l4 1 3-2 5 3M10 3h4',
  gale: 'M2 13a10 6 0 1 0 20 0 10 6 0 1 0-20 0m5 0a5 2.5 0 1 0 10 0 5 2.5 0 1 0-10 0',
  dunes: 'M2 7q4-3 10 0t10 0M2 12q4-3 10 0t10 0M2 17q4-3 10 0t10 0',
  hellas: 'M1 5l6 13h10l6-13M7 6l3 7h4l3-7',
  ice: 'M12 2v20M3 7l18 10M3 17 21 7M9 4l3 3 3-3M9 20l3-3 3 3M4 11l3-2V6m10 0v3l3 2M4 13l3 2v3m10 0v-3l3-2',
};

/** Share site buttons, the compact menu and the coordinates dialog across flight modes. */
export function targetPanel(base,flight,{starter,change,release,giant = false}) {
  const sitePicker = byId('site');
  const sites = base.sites.map(site => {
    const button = document.createElement('button');
    const baseSite = starter === site;
    const path = baseSite ? symbols.city : symbols[site.icon ?? site.id] ?? symbols.gale;
    const label = site.name + (baseSite ? (base.id === 'earth' ? ' · City' : ' · Base') : '');
    button.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+path+'"/></svg>';
    button.append(label);
    button.onclick = () => choose(site);
    byId('sites').append(button);
    sitePicker.add(new Option(label,site.id));
    return button;
  });
  const custom = new Option(giant ? 'Custom entry' : 'Custom landing','pin');
  custom.disabled = true;
  sitePicker.add(custom);
  sitePicker.onchange = () => choose(base.sites[sitePicker.selectedIndex]);
  const townOption = new Option('Settlement','town');
  townOption.disabled = true;
  sitePicker.add(townOption);
  function choose(site) {
    flight.site = site;
    const {lat, lon, name} = site;
    sites.forEach((button,i) => button.setAttribute('aria-pressed', site === base.sites[i]));
    townOption.text = name;
    townOption.hidden = site.id === 'pin' || base.sites.some(s => s.id === site.id);
    sitePicker.value = townOption.hidden ? site.id : 'town';
    byId('coords').textContent = locationText(lat,lon);
    pin.querySelector('b').textContent = name;
    if (!giant) byId('destination').textContent = name;
    change(site);
    canvas.focus();
  }
  byId('edit').onclick = () => {
    byId('lat').value = flight.site.lat;
    byId('lon').value = flight.site.lon;
    coordinates.showModal();
    release();
  };
  byId('cancel').onclick = () => coordinates.close();
  coordinates.querySelector('form').onsubmit = e => {
    e.preventDefault();
    coordinates.close();
    choose({id: 'pin', name: custom.text, lat: byId('lat').valueAsNumber, lon: byId('lon').valueAsNumber, heading: 80});
  };

  return choose;
}
