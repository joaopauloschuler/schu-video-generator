import { element, restartConfirmation } from './board.mjs';
import { completed } from './flight.mjs';
import { ODYSSEY_LEGS, kitStatus, missionClock, odysseyLeg } from './odyssey-guidance.mjs';

const byId = id => document.getElementById(id);
const fuel = flight => Math.floor(flight.propellant) + ' m/s';
const hull = flight => Math.round(flight.condition) + '%';
const stats = flight => `Fuel ${fuel(flight)} · Hull ${hull(flight)} · ${kitStatus(flight)}`;

function checkpointNote(trip) {
  const name = trip.checkpoint ? 'Checkpoint · ' + odysseyLeg(trip.checkpoint.stage).name : 'Odyssey complete';
  return name + (trip.saved ? ' · Saved on this device' : ' · This session only');
}

export function odysseyBoard(trip, fly, resume) {
  const start = () => fly(trip.start());
  const restart = restartConfirmation('Odyssey', 'confirmOdyssey', start);
  const launch = byId('launchOdyssey');
  const restore = byId('resumeOdyssey');
  launch.onclick = start;
  return live => {
    const { status, checkpoint } = trip;
    const finished = status === 'complete';
    const current = live || checkpoint;
    const leg = current && odysseyLeg(current.stage);
    const index = leg?.index ?? (finished ? ODYSSEY_LEGS.length : -1);
    byId('odysseyStatus').textContent = finished ? 'All 8 legs complete' : leg ? 'Leg ' + leg.title : 'One continuous flight';
    byId('odysseyBrief').textContent = finished ?
      'The crew returned safely to Earth after installing a seismic station on the Moon.' :
      current ? missionClock(current.missionTime) + ' · ' + stats(current) :
      'Launch from Earth, refuel at Kestrel and drive a rover to a lunar survey site. Bring the crew home on the fuel you have left.';
    launch.hidden = status !== 'new';
    restore.hidden = !checkpoint;
    restore.textContent = live ? 'Resume flight' : 'Resume from checkpoint';
    restore.onclick = live ? resume : () => fly(trip.resume());
    const note = byId('odysseyStorage');
    note.textContent = status === 'new' ?
      'Checkpoints save automatically when storage is available. Press P for help and R to restore.' : checkpointNote(trip);
    note.classList.toggle('warning', status !== 'new' && !trip.saved);
    restart(status === 'new' ? '' : finished ? 'New Odyssey' : 'Start over');
    byId('odysseyTrack').replaceChildren(...ODYSSEY_LEGS.map(([title], i) => {
      const row = element('li', '', i < index ? 'done' : '');
      if (i === index) row.setAttribute('aria-current', 'step');
      row.append(element('b', i + 1), element('span', title), element('strong', i < index ? '✓' : i === index ? 'Now' : ''));
      return row;
    }));
  };
}

export function showOdysseyLeg(stage) {
  const leg = odysseyLeg(stage);
  byId('missionName').textContent = leg.title;
  byId('odysseyProgress').replaceChildren(...ODYSSEY_LEGS.map(([title], i) => {
    const segment = element('span', '', i < leg.index ? 'done' : i === leg.index ? 'current' : '');
    segment.title = title;
    return segment;
  }));
}

export function updateOdysseyHud(flight, trip, replay, practice) {
  byId('clock').textContent = missionClock(flight.missionTime);
  byId('odysseyFuel').textContent = fuel(flight);
  byId('odysseyCondition').textContent = hull(flight);
  byId('odysseyKit').textContent = kitStatus(flight);
  const save = byId('odysseySave');
  save.textContent = replay ? 'Replay' : practice ? 'No save' : trip.saved ? '✓ Saved' : 'Session';
  save.title = checkpointNote(trip);
  save.classList.toggle('warning', !replay && (!trip.saved || practice));
}

export function odysseyPanel(trip, flight, practice) {
  const report = byId('odysseyReport');
  report.hidden = !flight.odyssey;
  byId('restoreOdyssey').hidden = !flight.odyssey || !trip.checkpoint || !(flight.result || practice);
  if (!flight.odyssey) return;
  const success = completed(flight);
  const title = odysseyLeg(flight.stage).title;
  byId('destination').textContent = 'Earth–Moon Odyssey / ' + title;
  if (success) byId('heading').textContent = practice ? 'Practice landing' : 'Odyssey complete';
  report.classList.toggle('complete', success && !practice);
  byId('odysseyReportTitle').textContent = (success ? '8 legs flown' : 'Mission time') + ' · ' + missionClock(flight.missionTime);
  byId('odysseyStats').textContent = stats(flight);
  byId('odysseyCheckpoint').textContent = (practice ? 'Practice · Official progress unchanged. ' : '') +
    checkpointNote(trip) + (trip.checkpoint ? ' · R to restore' : '');
}
