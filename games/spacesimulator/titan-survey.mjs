import { TITAN_SITES, titanSite } from './titan-world.mjs';

export const TITAN_GRID = { size: 32, step: 750 };
const { size, step } = TITAN_GRID;
const cell = x => Math.floor(x / step + size / 2);
const inside = i => i >= 0 && i < size;
const mapped = (radar, i) => !!(parseInt(radar[i >> 2], 16) & (1 << (i & 3)));
const columns = size ** 2 / 4;

export function titanSurveyFields() {
  return { titanRadar: '0'.repeat(columns), titanFinds: 0, titanTarget: '' };
}

export function validTitanSurvey({ titanRadar, titanFinds, titanTarget }) {
  return typeof titanRadar === 'string' && titanRadar.length === columns && /^[0-9a-f]+$/.test(titanRadar) &&
    Number.isInteger(titanFinds) && titanFinds >= 0 && titanFinds < 2 ** TITAN_SITES.length &&
    (titanTarget === '' || !!titanSite(titanTarget));
}

export function titanMapped({ titanRadar }, x, y) {
  const i = cell(x), j = cell(y);
  return inside(i) && inside(j) && mapped(titanRadar, j * size + i);
}

/** Radar sees through haze. High flight maps a wider swath. Update only
 * changed nibbles so old recorder frames keep their own chart. */
export function mapTitan(f) {
  const reach = 1 + Math.floor(f.altitude / 1700);
  const x = cell(f.x), y = cell(f.y);
  for (let j = y - reach; j <= y + reach; j++) {
    if (!inside(j)) continue;
    for (let i = x - reach; i <= x + reach; i++) {
      if (!inside(i) || (i - x) ** 2 + (j - y) ** 2 > reach ** 2) continue;
      const k = j * size + i;
      const bits = f.titanRadar;
      if (mapped(bits, k)) continue;
      const index = k >> 2;
      const digit = parseInt(bits[index], 16) | (1 << (k & 3));
      f.titanRadar = bits.slice(0, index) + digit.toString(16) + bits.slice(index + 1);
    }
  }
}

export function titanDiscovered(f, id) {
  return !!(f.titanFinds & titanSite(id)?.bit);
}

// The lifetime catalog can guide the next sortie, but never supplies a dive log.
export function titanCatalogued(f, id) {
  return !!((f.titanCatalog | f.titanFinds) & titanSite(id)?.bit);
}

export function titanSiteCount(f) {
  const catalog = f.titanCatalog | f.titanFinds;
  return TITAN_SITES.filter(site => catalog & site.bit).length + '/' + TITAN_SITES.length;
}

export function titanCoverage({ titanRadar }) {
  let total = 0;
  for (const digit of titanRadar) {
    let bits = parseInt(digit, 16);
    while (bits) {
      total++;
      bits &= bits - 1;
    }
  }
  return Math.floor(100 * total / (size * size)) + '%';
}

/** Call when a survey instrument resolves a site, including from the sub. */
export function discoverTitan(f, id) {
  const site = titanSite(id);
  if (!site || titanDiscovered(f, id)) return false;
  f.titanFinds |= site.bit;
  return true;
}
