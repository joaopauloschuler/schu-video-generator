import { element } from './board.mjs';
import { PROXIMA_BUILD, PROXIMA_SITES } from './proxima-world.mjs';
import { PROXIMA_LY } from './proxima-motion.mjs';
import { EARTH_SIGNAL } from './proxima-surface-guidance.mjs';

const count = (value, name) => value + ' ' + name + (value === 1 ? '' : 's');
const evidence = f => PROXIMA_SITES.filter(site => f.samples & site.bit).length + '/' + PROXIMA_SITES.length;
const construction = ['Dusk pad', 'Power online', 'Habitat online', 'Lab online', 'Surveying', 'Airfield open'];

export function proximaCargo(f) {
  if (f.base !== undefined) return construction[f.base];
  if (f.stage === 'proximaEva') return 'Leak';
  if (f.deflector !== undefined) return 'Shield ' + f.deflector + '%';
  return f.kit ? 'Kit aboard' : 'No kit';
}

/** Progress stays visible from the aircraft and across later surveys. */
export function outpostStats(f) {
  if (f.base === undefined) return null;
  const airfield = f.base === PROXIMA_BUILD.length;
  return {
    progressLabel: airfield ? 'Sites' : 'Base',
    progress: airfield ? evidence(f) : f.base + '/' + PROXIMA_BUILD.length,
    detailLabel: airfield ? 'Reports' : 'Next',
    detail: airfield ? f.reports : PROXIMA_BUILD[f.base].name,
  };
}

export function crossingSummary(f) {
  const clocks = 'Earth ' + f.earthYears.toFixed(2) + ' yr · Ship ' + f.shipYears.toFixed(2) + ' yr';
  if (f.base === undefined) return clocks + ' · ' + f.lightYears.toFixed(2) + ' ly · ' + proximaCargo(f);
  const progress = f.base === PROXIMA_BUILD.length ? count(f.landings, 'landing') + ' · ' + count(f.reports, 'field report') :
    f.base + '/' + PROXIMA_BUILD.length + ' built';
  return proximaCargo(f) + ' · ' + progress + '\n' + clocks;
}

/** The receiver and the field journal belong to this save, including completed surveys. */
export function showProximaLog(f) {
  const airfield = f?.base === PROXIMA_BUILD.length;
  document.getElementById('proximaPlan').textContent = airfield ? '8 legs complete · Airfield open' : '8 legs · Then explore Proxima b';
  const log = document.getElementById('proximaLog');
  log.hidden = !(f?.base >= 2);
  if (log.hidden) return;
  const signal = element('blockquote', EARTH_SIGNAL);
  log.replaceChildren(element('small', 'Earth signal · ' + PROXIMA_LY + ' years in transit'), signal);
  if (!airfield) return;
  const sites = element('ul', '');
  for (const site of PROXIMA_SITES) {
    const found = f.samples & site.bit;
    const row = element('li', '', found ? 'logged' : '');
    const method = site.bit === 4 ? 'Rover' : 'Aircraft';
    row.append(element('b', (found ? '✓ ' : '') + site.name), element('span', found || f.reports ? site.finding : method));
    sites.append(row);
  }
  log.append(element('small', 'Survey ' + (f.reports + 1) + ' · ' + evidence(f) + ' sites'), sites);
  if (f.reports) log.append(element('p', 'Field report ' + f.reports +
    ' · These traces could come from life. Geology and chemistry could also explain them.'));
  log.append(element('p', 'Scan both sites by air and sample the spring by rover. Compare all three at the lab.'));
}
