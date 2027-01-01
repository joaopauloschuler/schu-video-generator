import { destination } from '../../src/vidgen/data/web/modules/planet-worlds.js';
import { element } from './board.mjs';
import { missionSite, supportKW } from './campaign-route.mjs';
import { MISSIONS, medal, missionFlight } from './missions.mjs';
import { restoreFlight } from './yard-flight.mjs';
import { trialNames } from './yard-expedition.mjs';
import { COURSES } from './yard-course.mjs';
import { calendar } from './universe-bearing.mjs';
import { travelPlan, travelTo } from './universe-travel.mjs';
import {
  destinationName, explorerURL, helmIssue, SHIPYARD_FLIGHT, voyageCourse, voyagePlace,
} from './universe-voyage.mjs';

const byId = id => document.getElementById(id);
const link = (title, href) => Object.assign(element('a', title), { href });
const action = (label, onclick) => Object.assign(element('button', label), { onclick });
const campaigns = {
  odyssey: 'Earth–Moon Odyssey', mars: 'Mars Sample Return', europa: 'Europa',
  titan: 'Titan expedition', titanFree: 'Titan exploration', proxima: 'Interstellar',
};
const approachURL = id => 'shipyard.html#kestrel=' + id;

/** Use the same destination from the helm and the mission board. */
export function continuation(v) {
  const active = v?.operations?.active;
  if (v?.operations?.records[SHIPYARD_FLIGHT] || active?.kind === 'shipyard') {
    return { title: 'Shipyard flight', href: 'shipyard.html#pilot' };
  }
  if (!active) return;
  const { kind, id, stage } = active;
  const name = MISSIONS.find(item => item.id === id)?.name;
  if (kind === 'explorer') return { title: 'Explore ' + destinationName(id), href: 'mars-explorer.html?world=' + id + '#resume' };
  if (kind === 'glass-lake') return { title: 'Glass Lake', href: 'universe.html?trip=glass-lake' };
  if (kind === 'trial') return { title: 'Shipyard · ' + trialNames[id], href: 'shipyard.html#trials' };
  if (kind === 'kestrel') return { title: name, href: approachURL(id) };
  if (kind === 'expedition') return { title: stage === 'choose' ? 'Expedition · Next leg' : 'Expedition · ' + name };
  return { title: campaigns[id] ?? name };
}

export function scoreLabel(item, value) {
  return item.points ? value + ' pts' : value.toFixed(2) + ' s';
}

/** Authorize the fitted approach before Shipyard takes over the controls. */
export function boardCourse(session, id, confirm) {
  const { store, voyage } = session;
  const issue = store.issue();
  if (issue) throw new Error(issue);
  voyageCourse(store, id);
  const activity = { kind: 'kestrel', id };
  const plan = travelPlan(voyage, 'earth', activity);
  if (plan.park && !confirm('Park ' + continuation(voyage).title + ' and fly your ship at Kestrel?')) return;
  if (session.voyage !== voyage) throw new Error('Voyage changed. Reload to resume.');
  session.update(v => {
    travelTo(v, 'earth', { activity, confirmed: true });
    v.operations.active = { ...activity, here: v.here };
  });
  return approachURL(id);
}

function courseOptions(store) {
  try {
    const { course } = voyageCourse(store, COURSES[0].id);
    return { ready: true, note: course.info.mono.toFixed(1) +
      ' kg RCS fuel. Your ship keeps fuel use and damage on every attempt. Mission craft earn medals.' };
  } catch (error) {
    return { ready: false, note: 'To fly your ship, ' + error.message[0].toLowerCase() + error.message.slice(1) };
  }
}

function missionCard(item, index, best, options, actions) {
  const { session, game, fly, blocked, leave } = actions;
  const v = session.voyage;
  const active = v?.operations.active;
  const current = active?.id === item.id && ['mission', 'kestrel'].includes(active.kind);
  const card = byId('missionCard').content.firstElementChild.cloneNode(true);
  const field = name => card.querySelector(name);
  const number = String(index + 1).padStart(2, '0');
  const site = missionSite(item.id, v?.here ?? 'earth');
  const local = v && !v.transit && site === v.here;
  field('.number').textContent = number + ' · ' + (current ? 'Current' : local ? 'Local' : destinationName(site));
  if (current) card.setAttribute('aria-current', 'true');
  if (item.featured) card.classList.add('featured');
  if (best !== null) {
    const rank = medal(item, best);
    field('.best').textContent = rank + ' · Best ' + scoreLabel(item, best);
    field('.best').classList.add(rank);
  }
  field('strong').textContent = item.name;
  const route = item.gates ? ' · ' + item.gates.length + ' gates' : '';
  const start = missionFlight(item);
  field('.conditions').textContent = (item.conditions ??
    start.range + ' m · ' + start.closing + ' m/s closing') + route;
  field('.objective').textContent = item.objective;
  const target = n => item.points ? '≥ ' + n + ' pts' : '≤ ' + n + ' s';
  field('.Gold').textContent = 'Gold ' + target(item.gold);
  field('.Silver').textContent = 'Silver ' + target(item.silver);
  const launch = field('button');
  const fitted = options.ready && COURSES.includes(item);
  launch.textContent = (fitted ? 'Mission craft' : current ? 'Restart' : local ? 'Launch' : 'Plan flight') +
    ' · ' + supportKW(item.id) + ' kW';
  launch.dataset.mission = item.id;
  launch.setAttribute('aria-label', launch.textContent + ' · ' + item.name);
  launch.onclick = () => fly(game.mission(item));
  if (fitted) {
    const best = v.kestrel?.[item.id];
    const own = action('Fly my ship' + (best ? ' · ' + best.toFixed(2) + ' s' : ''), () => {
      try {
        const href = boardCourse(session, item.id, message => window.confirm(message));
        if (href) {
          leave();
          location.assign(href);
        }
      } catch (error) { blocked(error.message); }
    });
    own.dataset.course = item.id;
    own.setAttribute('aria-label', own.textContent + ' · ' + item.name);
    launch.className = 'secondary';
    launch.before(own);
  }
  return card;
}

function singles(actions) {
  const { session, game } = actions;
  const v = session.voyage;
  const bests = MISSIONS.map(game.log.best);
  const count = bests.filter(time => time !== null).length;
  byId('completed').textContent = count + ' / ' + MISSIONS.length + ' cleared';
  byId('progress').max = MISSIONS.length;
  byId('progress').value = count;
  const options = courseOptions(session.store);
  const list = byId('missionCards');
  const approaches = byId('approachHeading');
  byId('approachNote').textContent = options.note;
  list.replaceChildren();
  const local = item => v && !v.transit && missionSite(item.id, v.here) === v.here;
  const flights = MISSIONS.filter(m => !COURSES.includes(m)).sort((a, b) => local(b) - local(a));
  for (const item of [...flights, approaches, ...COURSES]) {
    if (item === approaches) list.append(approaches);
    else {
      const i = MISSIONS.indexOf(item);
      list.append(missionCard(item, i, bests[i], options, actions));
    }
  }
}

// Draw the saved modules in the same grid as the assembly editor.
function schematic(flight) {
  const canvas = byId('shipPlan'), ctx = canvas.getContext('2d');
  if (!ctx) return;
  const project = ([x, y, z]) => [x * .57 - z, (z * .57 + x) * .46 - y];
  const blocks = flight.blueprint.parts.map(p => ({ ...p, xy: project(p.at) }));
  const extent = i => blocks.map(({ xy }) => xy[i]);
  const left = Math.min(...extent(0)), top = Math.min(...extent(1));
  const width = Math.max(...extent(0)) - left, height = Math.max(...extent(1)) - top;
  const unit = Math.min(canvas.width / (width + 2), canvas.height / (height + 2));
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.save();
  ctx.translate(canvas.width / 2 - unit * (left + width / 2), canvas.height / 2 - unit * (top + height / 2));
  ctx.scale(unit, unit);
  const depth = ({ at: [x, y, z] }) => x + y * .46 + z * .57;
  for (const part of blocks.sort((a, b) => depth(a) - depth(b))) {
    ctx.save();
    ctx.translate(...part.xy);
    ctx.scale(part.scale, part.scale);
    const tint = flight.health[part.id] < 1 ? 15 : part.id === flight.blueprint.root ? 39 :
      part.type === 'solar' ? 211 : 172;
    const face = (light, ...points) => {
      ctx.beginPath();
      for (const point of points) ctx.lineTo(...point);
      ctx.closePath();
      ctx.fillStyle = 'hsl(' + tint + ' 65% ' + light + '%)';
      ctx.fill();
      ctx.strokeStyle = '#0a263e';
      ctx.lineWidth = .05;
      ctx.stroke();
    };
    face(35, [-.75, -.38], [.21, -.14], [.21, .8], [-.75, .55]);
    face(48, [.21, -.14], [.75, -.55], [.75, .38], [.21, .8]);
    face(78, [-.75, -.38], [-.21, -.8], [.75, -.55], [.21, -.14]);
    ctx.restore();
  }
  ctx.restore();
}

function shipStatus(v, actions, mode) {
  const { session, game, fly, paused } = actions;
  const next = continuation(v);
  const site = v.operations.records[SHIPYARD_FLIGHT];
  const ship = site ? restoreFlight(JSON.parse(site)) : v.flight;
  const fuel = Object.values(ship.fuelKg).reduce((sum, mass) => sum + mass, 0);
  const damage = Object.values(ship.health).filter(h => h < 1).length;
  const place = site ? 'Earth · Shipyard flight' : voyagePlace(v);
  byId('voyagePlace').textContent = place + ' · ' + calendar(v.genesis.month);
  byId('shipName').textContent = ship.blueprint.name;
  byId('shipStores').textContent = fuel.toFixed(1) + ' kg fuel · ' + ship.batteryKWh.toFixed(2) +
    ' kWh · ' + (damage ? damage + ' damaged modules' : 'Hull intact');
  schematic(ship);
  const task = byId('currentActivity');
  task.replaceChildren();
  if (next && (!helmIssue(v, v.here) || site)) {
    const button = next.href ? link('Continue', next.href) : action('Continue', () => fly(game.resumeActive()));
    button.id = 'continueFlight';
    const active = v.operations.active;
    const checkpoint = active?.kind === 'campaign' && game.trips[active.id].checkpoint;
    const label = checkpoint ? actions.decks[active.id].leg(checkpoint.stage, checkpoint).name : '';
    task.append(element('strong', next.title + (label ? ' · ' + label : '')));
    const onRoute = mode === 'expedition' && active?.kind === 'expedition' ||
      active?.kind === 'campaign' && actions.decks[active.id].board === mode;
    if (!paused && !onRoute) task.append(button);
  } else if (!session.store.saved && !next) {
    task.append(element('span', 'Launch to save this ship or build one in Shipyard.'));
  }
}

function campaignRecords(v, { game, decks, select }) {
  const row = byId('flightLogs');
  row.replaceChildren();
  const add = (mode, title, status) => row.append(action(title + ' · ' + status, () => select(mode)));
  const run = game.journey.run;
  const active = v.operations.active;
  if (run && active?.kind !== 'expedition') add('expedition', 'Expedition', run.status);
  for (const [id, title] of Object.entries(campaigns)) {
    const trip = game.trips[id];
    const count = v.operations.progress[id]?.completed;
    if (!count && (trip.status === 'new' || active?.id === id)) continue;
    const status = [trip.checkpoint && decks[id].leg(trip.checkpoint.stage, trip.checkpoint).name,
      count && count + ' complete'].filter(Boolean).join(' · ');
    add(decks[id].board, title, status || trip.status);
  }
  row.hidden = !row.childElementCount;
}

/** Render the current session without writing or starting a flight. */
export function voyageBoard(mode, actions) {
  const { session } = actions;
  const v = session.voyage;
  const blocked = session.store.issue() || helmIssue(v, v?.here);
  const issue = blocked || actions.cameraError;
  byId('boardIssue').hidden = !issue;
  byId('issueMessage').textContent = issue ?? '';
  byId('boardVoyage').hidden = !v;
  const world = v && !blocked && destination(v.here);
  const explorer = byId('marsExplorerLink');
  explorer.textContent = world ? 'Explore ' + world.name : 'Planet Explorer';
  explorer.href = world ? explorerURL(world) : 'mars-explorer.html';
  if (v) shipStatus(v, actions, mode);
  if (mode === 'singleMissions') {
    if (v) campaignRecords(v, actions);
    singles(actions);
  }
}
