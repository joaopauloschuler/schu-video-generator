import { exoplanet } from '../../src/vidgen/data/web/modules/planet-exoplanets.js';
import { latLon } from '../../src/vidgen/data/web/modules/planet-surface.js';

export const validName = s => typeof s === 'string' && s.length <= 24 && /^[\p{L}\p{N}][\p{L}\p{N}\p{M} ._'-]*$/u.test(s);

const key = 'schu.explorer.discoveries.v1';

/** Keep local names separate from addresses, settlement data and expedition saves. */
export function discoveries(storage = () => localStorage) {
  const names = new Map();
  let recent = [], saved = true;
  try {
    const data = JSON.parse(storage().getItem(key));
    if (Array.isArray(data?.names)) for (const entry of data.names) {
      if (Array.isArray(entry) && validName(entry[1]) && exoplanet(entry[0])) names.set(entry[0],entry[1]);
    }
    if (Array.isArray(data?.recent)) recent = data.recent.slice(0,16).filter(id => exoplanet(id));
  } catch { saved = false; }

  function visit(world) {
    if (world.systemSeed == null) return;
    recent = [world.id,...recent.filter(id => id !== world.id)].slice(0,16);
    try {
      storage().setItem(key,JSON.stringify({recent,names:[...names]}));
      saved = true;
    } catch { saved = false; }
  }
  return {visit,
    name: world => names.get(world.id) ?? world.name,
    get saved() { return saved; },
    get entries() { return [...new Set([...recent,...names.keys()])].map(exoplanet); },
    rename(world,name) {
      if (world.systemSeed == null || !validName(name)) return false;
      names.set(world.id,name);
      visit(world);
      return true;
    },
  };
}

/** Share the selected pin in orbit or the actual vehicle position on the surface. */
export function discoveryURL(href,world,flight) {
  const url = new URL(href);
  url.search = url.hash = '';
  const axis = flight.dive?.up ?? flight.plane?.up ?? flight.rover?.up ?? flight.sample()?.up;
  const [lat,lon] = axis ? latLon(axis) : [flight.site.lat,flight.site.lon];
  url.searchParams.set('world',world.id);
  url.searchParams.set('lat',lat);
  url.searchParams.set('lon',lon);
  return url;
}

export function sharedPin(url,world) {
  if (world.systemSeed == null) return;
  const coord = key => {
    const text = url.searchParams.get(key);
    return text?.trim() ? Number(text) : NaN;
  };
  const lat = coord('lat'), lon = coord('lon');
  if (Math.abs(lat) <= 90 && Math.abs(lon) <= 180)
    return {id:'pin',name:'Shared landing',lat,lon,heading:244};
}
