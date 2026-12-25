import { element } from './board.mjs';
import { GOLD, ICE, MINT, label, ring, shipMarker, stroke } from './transfer-chart.mjs';
import { TITAN_PICKUP, titanNavigation } from './titan-flight.mjs';
import { createTitanSurveyChart } from './titan-radar.mjs';
import { TITAN_GRID, titanCatalogued, titanCoverage, titanSiteCount } from './titan-survey.mjs';
import { TITAN_SEED, TITAN_SITES } from './titan-world.mjs';

const byId = id => document.getElementById(id);
const methods = {
  sonar: 'Stop over the site. Dive with Space and use sonar at both ends of the line.',
  sample: 'Sail into the circle, release to stop and tap Q for a liquid sample.',
  photo: 'Tap Space to photograph this site within 1,800 m of the terrain.',
  'low pass': 'Fly within 550 m of the terrain and tap Space. Watch for ridges.',
  sky: 'Climb above the clouds with W. Tap Space to scan the sky.',
};

function coordinates(site) {
  const axis = (value, units) => Math.round(Math.abs(value)) + ' m ' + units[Number(value < 0)];
  return axis(site.x, 'EW') + ' · ' + axis(site.y, 'NS');
}

const extent = TITAN_GRID.size * TITAN_GRID.step;
const east = x => 0.5 + x / extent;
const north = y => 0.5 - y / extent;

function drawChart(canvas, terrain, survey, flight, selected) {
  const ctx = canvas.getContext('2d');
  const side = canvas.width;
  const plot = p => ({ x: side * east(p.x), y: side * north(p.y) });
  const point = plot(selected);
  ctx.fillStyle = '#071729';
  ctx.fillRect(0, 0, side, side);
  ctx.drawImage(terrain, 0, 0, side, side);
  ctx.beginPath();
  for (let n = 1; n < 8; n++) {
    const pos = n * side / 8;
    ctx.moveTo(pos, 0);
    ctx.lineTo(pos, side);
    ctx.moveTo(0, pos);
    ctx.lineTo(side, pos);
  }
  stroke(ctx, '#9ed3e837', 2);
  if (flight) {
    const pilot = plot(flight);
    ctx.beginPath();
    ctx.moveTo(pilot.x, pilot.y);
    ctx.lineTo(point.x, point.y);
    stroke(ctx, GOLD, 2, [6, 6]);
    const heading = flight.heading * Math.PI / 180;
    shipMarker(ctx, pilot, { x: pilot.x + Math.sin(heading), y: pilot.y - Math.cos(heading) }, 2);
  }
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  if (selected.action === 'pickup') {
    ctx.strokeStyle = GOLD;
    ctx.lineWidth = 3;
    ctx.strokeRect(point.x - 12, point.y - 12, 24, 24);
  }
  TITAN_SITES.forEach((site, index) => {
    const p = plot(site);
    const color = site.id === selected.id ? GOLD : titanCatalogued(survey, site.id) ? MINT : ICE;
    if (site.id === selected.id) ring(ctx, p, 24, GOLD, 3);
    ring(ctx, p, 15, color, 3);
    ctx.fillStyle = '#061124';
    ctx.fill();
    label(ctx, p.x, p.y + 1, index + 1, color, 22);
  });
  label(ctx, side / 2, 28, '↑ N', MINT, 22);
  label(ctx, 70, side - 28, '3 km', ICE, 20);
  ctx.fillStyle = ICE;
  ctx.fillRect(40, side - 12, side / 8, 3);
}

/** Reveal observations from the shared survey. Only a live pilot can change course. */
export function createTitanAtlasView(atlas, target) {
  const canvas = byId('titanChart');
  const sites = byId('titanSites');
  const waypoint = byId('titanWaypoint');
  const auto = byId('titanAuto');
  let chart;
  return (flight, practice) => {
    byId('titan').classList.toggle('surveying', Boolean(flight));
    const survey = flight && practice ? flight : atlas.survey;
    chart ??= createTitanSurveyChart();
    const terrain = chart({ ...survey, titanSeed: TITAN_SEED });
    const fix = flight && titanNavigation(flight);
    byId('titanProgress').textContent = titanSiteCount(survey) + ' sites · ' + titanCoverage(survey) + ' mapped';
    byId('titanTargets').hidden = !flight;
    auto.disabled = !flight?.titanTarget;
    auto.onclick = () => target('');
    const note = flight ? (flight.titanTarget ? 'Waypoint' : 'Auto') + ' · ' + fix.name +
      (flight.titanAnchored ? ' · Dock to resume navigation.' : ' · Gold marks your course on radar.') :
      'Choose a site to see how to survey it. Set waypoints while exploring Kraken Mare.';
    byId('titanAtlasNote').textContent = flight && practice ? 'Practice · Changes stay in this flight. ' + note : note +
      (atlas.saved || !survey.titanFinds ? '' : ' Atlas saved for this session only.');

    function select(site, reveal = false) {
      const pickup = site.action === 'pickup';
      const known = titanCatalogued(survey, site.id);
      for (const button of sites.children) button.setAttribute('aria-pressed', button.dataset.site === site.id);
      byId('titanMethod').textContent = pickup ? 'Auto · Pickup' : (known ? 'Logged' : 'Survey') + ' · ' + site.action;
      byId('titanSiteName').textContent = site.name;
      byId('titanCoordinates').textContent = coordinates(site);
      byId('titanFinding').textContent = pickup ?
        `Fly at ${site.altitude} m and tap Space within ${TITAN_PICKUP.radius} m at cruise speed.` :
        known ? site.info : methods[site.action];
      waypoint.disabled = pickup || site.id === flight?.titanTarget;
      waypoint.textContent = pickup ? 'Tracking carrier' : waypoint.disabled ? 'Waypoint set' : 'Set waypoint';
      waypoint.onclick = pickup ? null : () => target(site.id);
      drawChart(canvas, terrain, survey, flight, site);
      if (reveal) {
        // The board reserves its sticky header via scroll-padding.
        byId('titanFieldNotes').scrollIntoView({ block: 'nearest' });
        if (flight) byId('titanTargets').scrollIntoView({ block: 'nearest' });
      }
    }

    sites.replaceChildren(...TITAN_SITES.map((site, i) => {
      const button = element('button', '');
      const known = titanCatalogued(survey, site.id);
      button.dataset.site = site.id;
      button.classList.toggle('logged', known);
      button.setAttribute('aria-label', site.name + (known ? ', logged' : ', uncharted'));
      button.append(element('b', i + 1), element('span', site.name + (known ? ' ✓' : '')));
      button.onclick = () => select(site, true);
      return button;
    }));
    canvas.onclick = event => {
      const box = canvas.getBoundingClientRect();
      let nearest, limit = 0.085;
      for (const site of TITAN_SITES) {
        const d = Math.hypot(event.offsetX / box.width - east(site.x), event.offsetY / box.height - north(site.y));
        if (d < limit) {
          nearest = site;
          limit = d;
        }
      }
      if (nearest) select(nearest, true);
    };
    select(fix ?? TITAN_SITES[0]);
  };
}
