import { element, restartConfirmation } from './board.mjs';
import { campaignSite, supportKW } from './campaign-route.mjs';
import { destinationName } from './universe-voyage.mjs';
import { completed } from './flight.mjs';
import {
  ODYSSEY_LEGS, journeyFuel, kitStatus, missionClock, odysseyLabels, odysseyLeg, profileStatus, sampleStatus, usingLander, vialStatus,
} from './odyssey-guidance.mjs';
import { MARS_LEGS, marsLabels, marsLeg } from './mars-legs.mjs';
import { EUROPA_LEGS, europaLabels, europaLeg } from './europa-legs.mjs';
import { TITAN_LEGS, titanLabels, titanLeg } from './titan-legs.mjs';
import { TITAN_SITES } from './titan-world.mjs';
import { PROXIMA_LEGS, proximaLabels, proximaLeg } from './proxima-legs.mjs';
import { crossingSummary, outpostStats, proximaCargo, showProximaLog } from './proxima-log.mjs';

const byId = id => document.getElementById(id);
const hull = flight => Math.round(flight.condition) + '%';
function stats(deck, flight) {
  if (deck.id === 'proxima' && flight.crossingEpoch) return crossingSummary(flight);
  if (flight.titanFree) return `Landings ${flight.titanLandings} · Dives ${flight.titanDives} · ${deck.cargo(flight)}`;
  const fuel = usingLander(flight) ? `Lander ${journeyFuel(flight)} · Orbiter ${Math.floor(flight.propellant)} m/s` :
    'Fuel ' + journeyFuel(flight);
  return `${fuel} · Hull ${hull(flight)} · ${deck.cargo(flight)}`;
}

const routes = {
  odyssey: {
    brand: 'Odyssey', legs: ODYSSEY_LEGS, leg: stage => odysseyLeg(stage), labels: odysseyLabels, cargo: kitStatus,
    brief: 'Launch from Earth, refuel at Kestrel and drive a rover to a lunar survey site. Bring the crew home on the fuel you have left.',
    complete: 'Odyssey complete', restart: 'New Odyssey',
    summary: 'The crew returned safely to Earth after installing a seismic station on the Moon.',
  },
  mars: {
    brand: 'Mars', legs: MARS_LEGS, leg: marsLeg, labels: marsLabels, cargo: sampleStatus,
    brief: 'Refuel at Kestrel, chart a course to Mars and land on a dry lakebed. Fly a drone to drill a clay core, dock with the orbiter and bring the sample home.',
    complete: 'Sample returned', restart: 'New Mars mission',
    summary: 'The crew delivered a sealed 60 cm core of ancient Martian clay to Runway 36.',
  },
  europa: {
    brand: 'Europa', legs: EUROPA_LEGS, leg: europaLeg, labels: europaLabels, cargo: vialStatus,
    brief: 'Ride gravity assists to Jupiter. Land on Europa and melt through six kilometres of ice. Pilot a tethered sub to a hydrothermal vent and bring a sealed vial back to Earth.',
    complete: 'Europa sample returned', restart: 'New Europa mission',
    summary: 'The crew returned to Runway 36 with a sealed vial from Europa’s ocean.',
  },
  titan: {
    brand: 'Titan', legs: TITAN_LEGS, leg: titanLeg, labels: titanLabels, cargo: profileStatus,
    brief: 'Cross Saturn’s rings, descend through orange haze and dive beneath a methane sea. Bring a sonar profile back to Earth.',
    launch: 'Launch expedition from Runway 36', resume: 'Resume expedition',
    confirm: 'Replace your expedition with a fresh launch from Earth? The atlas and free exploration stay intact.',
    complete: 'Titan profile returned', restart: 'New Titan expedition',
    summary: 'The crew returned to Runway 36 with a sonar profile from Kraken Mare.',
  },
  titanFree: {
    brand: 'Titan', board: 'titan', legs: [], leg: titanLeg, labels: titanLabels, cargo: profileStatus,
    brief: 'Start in the clouds over Kraken Mare. Fly, sail and dive at your own pace. Climb with S for your first view of Saturn.',
    launch: 'Explore Kraken Mare', resume: 'Resume free exploration',
    confirm: 'Replace your free exploration checkpoint? The atlas and expedition stay intact.',
  },
  proxima: {
    brand: 'Interstellar', legs: PROXIMA_LEGS, leg: proximaLeg, labels: proximaLabels, cargo: proximaCargo,
    brief: 'Assemble a starship at Kestrel and sail 4.24 light-years to Proxima b. Build an airfield in permanent twilight, then fly out to search for signs of life.',
    resume: 'Resume crossing', confirm: 'Launch again from Earth? This replaces your crossing, outpost, samples and field reports.',
    log: showProximaLog, resources: outpostStats,
  },
};

function checkpointNote({ trip, leg, complete }) {
  const name = trip.checkpoint ? 'Checkpoint · ' + leg(trip.checkpoint.stage, trip.checkpoint).name : complete;
  return name + (trip.saved ? ' · Saved on this device' : ' · Reload to resume');
}

/** Display the saved checkpoint or the current pilot's paused flight. */
export function journeyDeck(id, trip, fly, resume) {
  const route = routes[id];
  const { legs } = route;
  const suffix = id[0].toUpperCase() + id.slice(1);
  const title = byId(id + 'Heading').textContent;
  const deck = { board: id, ...route, id, title, trip, showBoard };
  const actions = byId('journeyActions').content.cloneNode(true);
  for (const node of actions.querySelectorAll('[data-action]')) node.id = node.dataset.action + suffix;
  actions.querySelector('span').textContent = title;
  if (route.confirm) actions.querySelector('[data-action=confirm] p').textContent = route.confirm;
  const note = actions.querySelector('.storage');
  note.id = id + 'Storage';
  byId(id + 'Brief').after(actions);
  const start = () => fly(trip.start());
  const restart = restartConfirmation(suffix, 'confirm' + suffix, start);
  const launch = byId('launch' + suffix);
  const restore = byId('resume' + suffix);
  if (route.launch) launch.textContent = route.launch;
  launch.onclick = start;
  function showBoard(live) {
    const { status, checkpoint } = trip;
    const finished = status === 'complete';
    const current = live || checkpoint;
    const leg = current && route.leg(current.stage, current);
    const index = leg?.index ?? (finished ? legs.length : -1);
    byId(id + 'Status').textContent = id === 'proxima' ? leg?.title ?? 'Proxima b · One way' :
      !legs.length ? leg?.title ?? 'Open flight · No time limit' :
      finished ? `All ${legs.length} legs complete` : leg ? 'Leg ' + leg.title : 'One continuous flight';
    const clock = id === 'proxima' && current?.crossingEpoch ? '' : current ? missionClock(current.missionTime) + ' · ' : '';
    byId(id + 'Brief').textContent = finished ? route.summary :
      current ? clock + stats(deck, current) : route.brief;
    route.log?.(current);
    launch.hidden = status !== 'new';
    restore.hidden = !checkpoint;
    restore.textContent = id === 'proxima' && current?.base !== undefined ? 'Resume on Proxima b' :
      route.resume ?? (live ? 'Resume flight' : 'Resume from checkpoint');
    restore.onclick = live ? resume : () => fly(trip.resume());
    const support = destinationName(campaignSite(id, checkpoint)) + ' · ' + supportKW(id) + ' kW support';
    note.textContent = finished ? checkpointNote(deck) : support + ' · ' +
      (checkpoint ? checkpointNote(deck) : 'Automatic checkpoints. P for help, Shift+R to restore.');
    note.classList.toggle('warning', status !== 'new' && !trip.saved);
    restart(status === 'new' ? '' : finished ? route.restart : 'Start over');
    if (!legs.length) return;
    byId(id + 'Track').replaceChildren(...legs.map(([title], i) => {
      const row = element('li', '', i < index ? 'done' : '');
      if (i === index) row.setAttribute('aria-current', 'step');
      row.append(element('b', i + 1), element('span', title), element('strong', i < index ? '✓' : i === index ? 'Now' : ''));
      return row;
    }));
  }
  return deck;
}

export function showOdysseyLeg(deck, stage, flight) {
  const leg = deck.leg(stage, flight);
  const base = deck.resources?.(flight);
  byId('missionName').textContent = leg.title;
  byId('fuelSource').textContent = base?.progressLabel ?? (flight.titanFree ? 'Landings' : usingLander({ stage }) ? 'Lander' : 'Fuel');
  byId('hullLabel').textContent = base?.detailLabel ?? (flight.titanFree ? 'Dives' : 'Hull');
  byId('odysseyHud').setAttribute('aria-label', deck.title + ' status');
  if (flight.titanFree) {
    byId('odysseyProgress').replaceChildren(...TITAN_SITES.map(site => {
      const segment = element('span', '');
      segment.title = site.name;
      return segment;
    }));
    return;
  }
  byId('odysseyProgress').replaceChildren(...deck.legs.map(([title], i) => {
    const segment = element('span', '', i < leg.index ? 'done' : i === leg.index ? 'current' : '');
    segment.title = title;
    return segment;
  }));
}

export function updateOdysseyHud(flight, deck, replay, practice) {
  const base = deck.resources?.(flight);
  byId('clock').textContent = base ? 'Dusk ' + missionClock(flight.surfaceTime) : missionClock(flight.missionTime);
  if (flight.titanFree) {
    const segments = byId('odysseyProgress').children;
    TITAN_SITES.forEach(({ bit }, i) => segments[i].classList.toggle('done', Boolean((flight.titanFinds | flight.titanCatalog) & bit)));
  }
  // Two recorder chapters can share a stage but have different visit numbers.
  if (flight.titanRadar) byId('missionName').textContent = deck.leg(flight.stage, flight).title;
  byId('odysseyFuel').textContent = base?.progress ?? (flight.titanFree ? flight.titanLandings : journeyFuel(flight));
  byId('odysseyCondition').textContent = base?.detail ?? (flight.titanFree ? flight.titanDives : hull(flight));
  byId('odysseyKit').textContent = deck.cargo(flight);
  const save = byId('odysseySave');
  save.textContent = replay ? 'Replay' : practice ? 'No save' : deck.trip.saved ? '✓ Saved' : 'Session';
  save.title = checkpointNote(deck);
  save.classList.toggle('warning', !replay && (!deck.trip.saved || practice));
}

export function odysseyPanel(deck, flight, practice) {
  const report = byId('odysseyReport');
  report.hidden = !deck;
  byId('restoreOdyssey').hidden = !deck?.trip.checkpoint || !(flight.result || practice);
  if (!deck) return;
  const success = completed(flight);
  report.setAttribute('aria-label', deck.title + ' log');
  byId('destination').textContent = deck.title + ' / ' + deck.leg(flight.stage, flight).title;
  if (success) byId('heading').textContent = practice ? 'Practice landing' : deck.complete;
  report.classList.toggle('complete', success && !practice);
  const label = success ? deck.legs.length + ' legs flown' : flight.titanFree ? 'Survey time' : 'Mission time';
  byId('odysseyReportTitle').textContent = label + ' · ' + missionClock(flight.missionTime);
  byId('odysseyStats').textContent = stats(deck, flight);
  byId('odysseyCheckpoint').textContent = (practice ? 'Practice · Official progress unchanged. ' : '') +
    checkpointNote(deck) + (deck.trip.checkpoint ? ' · Shift+R to restore' : '');
}
