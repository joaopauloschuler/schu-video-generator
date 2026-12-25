import { element, restartConfirmation } from './board.mjs';
import { completed } from './flight.mjs';
import {
  ODYSSEY_LEGS, journeyFuel, kitStatus, missionClock, odysseyLabels, odysseyLeg, sampleStatus, usingLander, vialStatus,
} from './odyssey-guidance.mjs';
import { MARS_LEGS, marsLabels, marsLeg } from './mars-legs.mjs';
import { EUROPA_LEGS, europaLabels, europaLeg } from './europa-legs.mjs';

const byId = id => document.getElementById(id);
const hull = flight => Math.round(flight.condition) + '%';
function stats(deck, flight) {
  const fuel = usingLander(flight) ? `Lander ${journeyFuel(flight)} · Orbiter ${Math.floor(flight.propellant)} m/s` :
    'Fuel ' + journeyFuel(flight);
  return `${fuel} · Hull ${hull(flight)} · ${deck.cargo(flight)}`;
}

const routes = {
  odyssey: {
    brand: 'Odyssey', legs: ODYSSEY_LEGS, leg: odysseyLeg, labels: odysseyLabels, cargo: kitStatus,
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
};

function checkpointNote({ trip, leg, complete }) {
  const name = trip.checkpoint ? 'Checkpoint · ' + leg(trip.checkpoint.stage).name : complete;
  return name + (trip.saved ? ' · Saved on this device' : ' · This session only');
}

/** Bind each route's controls to its own save slot, even while another route is live. */
export function journeyDeck(id, trip, fly, resume) {
  const route = routes[id];
  const { brand, legs } = route;
  const title = byId(id + 'Heading').textContent;
  const deck = { ...route, id, title, trip, showBoard };
  const actions = byId('journeyActions').content.cloneNode(true);
  for (const node of actions.querySelectorAll('[data-action]')) node.id = node.dataset.action + brand;
  actions.querySelector('span').textContent = title;
  const note = actions.querySelector('.storage');
  note.id = id + 'Storage';
  byId(id + 'Brief').after(actions);
  const start = () => fly(trip.start());
  const restart = restartConfirmation(brand, 'confirm' + brand, start);
  const launch = byId('launch' + brand);
  const restore = byId('resume' + brand);
  launch.onclick = start;
  function showBoard(live) {
    const { status, checkpoint } = trip;
    const finished = status === 'complete';
    const current = live || checkpoint;
    const leg = current && route.leg(current.stage);
    const index = leg?.index ?? (finished ? legs.length : -1);
    byId(id + 'Status').textContent = finished ? `All ${legs.length} legs complete` : leg ? 'Leg ' + leg.title : 'One continuous flight';
    byId(id + 'Brief').textContent = finished ? route.summary :
      current ? missionClock(current.missionTime) + ' · ' + stats(deck, current) : route.brief;
    launch.hidden = status !== 'new';
    restore.hidden = !checkpoint;
    restore.textContent = live ? 'Resume flight' : 'Resume from checkpoint';
    restore.onclick = live ? resume : () => fly(trip.resume());
    note.textContent = status === 'new' ?
      'Checkpoints save automatically when storage is available. Press P for help and R to restore.' : checkpointNote(deck);
    note.classList.toggle('warning', status !== 'new' && !trip.saved);
    restart(status === 'new' ? '' : finished ? route.restart : 'Start over');
    byId(id + 'Track').replaceChildren(...legs.map(([title], i) => {
      const row = element('li', '', i < index ? 'done' : '');
      if (i === index) row.setAttribute('aria-current', 'step');
      row.append(element('b', i + 1), element('span', title), element('strong', i < index ? '✓' : i === index ? 'Now' : ''));
      return row;
    }));
  }
  return deck;
}

export function showOdysseyLeg(deck, stage) {
  const leg = deck.leg(stage);
  byId('missionName').textContent = leg.title;
  byId('fuelSource').textContent = usingLander({ stage }) ? 'Lander' : 'Fuel';
  byId('odysseyHud').setAttribute('aria-label', deck.title + ' status');
  byId('odysseyProgress').replaceChildren(...deck.legs.map(([title], i) => {
    const segment = element('span', '', i < leg.index ? 'done' : i === leg.index ? 'current' : '');
    segment.title = title;
    return segment;
  }));
}

export function updateOdysseyHud(flight, deck, replay, practice) {
  byId('clock').textContent = missionClock(flight.missionTime);
  byId('odysseyFuel').textContent = journeyFuel(flight);
  byId('odysseyCondition').textContent = hull(flight);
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
  byId('destination').textContent = deck.title + ' / ' + deck.leg(flight.stage).title;
  if (success) byId('heading').textContent = practice ? 'Practice landing' : deck.complete;
  report.classList.toggle('complete', success && !practice);
  const label = success ? deck.legs.length + ' legs flown' : 'Mission time';
  byId('odysseyReportTitle').textContent = label + ' · ' + missionClock(flight.missionTime);
  byId('odysseyStats').textContent = stats(deck, flight);
  byId('odysseyCheckpoint').textContent = (practice ? 'Practice · Official progress unchanged. ' : '') +
    checkpointNote(deck) + (deck.trip.checkpoint ? ' · R to restore' : '');
}
