import { MEDALS, ROUTE, SPARES } from './expedition.mjs';
import { MISSIONS } from './missions.mjs';

const byId = id => document.getElementById(id);
const mission = id => MISSIONS.find(item => item.id === id);
const spares = count => count === 1 ? '1 spare' : count + ' spares';
const cleared = run => ROUTE.slice(0, run?.step ?? 0).filter(stop => stop.leg).length;

function element(tag, text, style) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (style) node.className = style;
  return node;
}

function routeLog(run) {
  const progress = cleared(run);
  byId('routeProgress').textContent = run ? `Flight log · ${progress} / 5 legs` : 'Flight plan · 5 legs';
  const track = byId('expeditionTrack');
  track.replaceChildren();
  ROUTE.forEach(({ leg, ids, name }, index) => {
    const current = index === run?.step;
    const entries = run?.log.filter(entry => ids.includes(entry.id)) ?? [];
    const last = entries.at(-1);
    const id = last?.id ?? (current ? run.chosen : null);
    const row = element('li', '');
    if (current && run.status === 'active') row.setAttribute('aria-current', 'step');
    if (index < run?.step) row.className = 'done';
    const title = id ? mission(id).name : name ?? mission(ids[0]).name;
    const description = element('span', title);
    const failures = entries.filter(entry => entry.result === 'Failed').length;
    if (failures && leg) {
      description.append(element('span', failures === 1 ? '1 failed attempt' : failures + ' failed attempts', 'losses'));
    }
    if (!leg && MEDALS.includes(last?.result)) description.append(' · +1 spare');
    const label = last?.result === 'Failed' && current && run.status === 'active' ? 'Retry' :
      last?.result ?? (current ? 'Next' : leg ? '' : 'Optional');
    row.append(element('b', leg ?? '+'), description, element('strong', label, label));
    track.append(row);
  });
}

function brief(run, live) {
  if (!run) return [
    'Expedition', 'Beyond Kestrel',
    'Launch from Runway 36. Choose your assignments and bring the crew home. Each failed leg uses one spare. Fail with none left and the expedition ends.',
  ];
  if (run.status === 'complete') return [
    'Expedition complete', 'Welcome home',
    'Your crew is back on Runway 36. All five legs are complete.',
  ];
  if (run.status === 'lost') return [
    'Expedition ended', 'Out of spares',
    'Your last attempt ended at ' + mission(run.log.at(-1).id).name + '.',
  ];
  const stop = ROUTE[run.step];
  if (!stop.leg) return [
    'Optional stop', 'Earn an extra spare',
    'Thread the two gates and dock at Kestrel. If you miss, continue to the gas giants at no cost.',
  ];
  const fork = {
    2: 'Choose your assignment',
    3: 'Choose a gas giant',
    4: 'Choose your final detour',
    5: 'Fly home',
  };
  return [
    'Leg ' + stop.leg + ' / 5',
    live ? 'Flight paused' : run.chosen ? 'Resume expedition' : fork[stop.leg],
    (run.spares ? 'A failed leg costs one spare.' : 'Last attempt. A failed leg ends your expedition.') +
      (!run.chosen && stop.ids.length > 1 ? ' Your choice locks at launch.' : ''),
  ];
}

function tally(log) {
  const summary = element('div', '', 'medal-tally');
  for (const medal of MEDALS) {
    const count = log.filter(entry => entry.result === medal).length;
    summary.append(element('span', count + ' ' + medal, medal));
  }
  return summary;
}

/** Present the saved route alongside the independent single-mission board. */
export function expeditionBoard(journey, fly, resume, onSkip) {
  const restart = byId('restartExpedition');
  const confirm = byId('confirmRestart');
  const tab = byId('expeditionTab');
  const singles = byId('missionsTab');
  let live;

  function display(show) {
    const { run } = journey;
    const active = run?.status === 'active';
    tab.textContent = !run ? 'Expedition · 5 legs' : active ? 'Expedition · ' + cleared(run) + '/5' : 'Expedition log';
    tab.setAttribute('aria-pressed', show);
    singles.setAttribute('aria-pressed', !show);
    byId('expedition').hidden = !show;
    byId('singleMissions').hidden = show;
    byId('board').scrollTop = 0;
    if (!show) return;

    const count = run?.spares ?? SPARES;
    byId('spares').textContent = '◆'.repeat(count) + ' ' + spares(count);
    byId('spares').classList.toggle('warning', !count);
    const [status, title, detail] = brief(run, live);
    byId('expeditionStatus').textContent = status;
    byId('expeditionHeading').textContent = title;
    byId('briefing').textContent = detail;
    routeLog(run);
    const choices = byId('expeditionChoices');
    choices.replaceChildren();
    const start = () => fly(journey.start());
    if (!run) {
      const button = element('button', 'Start expedition · Runway to Kestrel');
      button.id = 'startExpedition';
      button.onclick = start;
      choices.append(button);
    } else if (active) {
      for (const id of run.chosen ? [run.chosen] : ROUTE[run.step].ids) {
        const item = mission(id);
        const button = element('button', '', 'mission-card');
        button.id = 'fly-' + id;
        const label = live ? 'Resume flight' : run.chosen ? 'Restart leg' : 'Launch';
        button.append(element('small', label + ' →'), element('strong', item.name), element('span', item.objective, 'objective'));
        button.onclick = live ? resume : () => fly(journey.launch(id));
        choices.append(button);
      }
      if (!run.chosen && !ROUTE[run.step].leg) {
        const skip = element('button', 'Skip · Choose a gas giant', 'secondary');
        skip.id = 'skipHalo';
        skip.onclick = () => {
          journey.skipHalo();
          onSkip();
          display(true);
          tab.focus();
        };
        choices.append(skip);
      }
    } else choices.append(tally(run.log));
    const note = byId('expeditionSave');
    note.textContent = !run ? 'The optional Halo run earns you an extra spare.' :
      !journey.saved ? 'Storage unavailable. Progress lasts until you leave this page.' :
      active ? 'Saved on this device. Reloading restarts the current leg.' : 'Flight log saved on this device.';
    note.classList.toggle('warning', Boolean(run && !journey.saved));
    confirm.hidden = true;
    restart.hidden = !run;
    restart.textContent = active ? 'Restart expedition' : 'New expedition';
    byId('replaceExpedition').onclick = start;
  }

  restart.onclick = () => {
    restart.hidden = true;
    confirm.hidden = false;
    byId('keepExpedition').focus();
    confirm.scrollIntoView({ block: 'nearest' });
  };
  byId('keepExpedition').onclick = () => {
    restart.hidden = false;
    confirm.hidden = true;
    restart.focus();
  };
  tab.onclick = () => display(true);
  singles.onclick = () => display(false);
  return (show, inFlight) => {
    live = inFlight;
    display(show);
  };
}

/** Keep expedition and practice actions distinct on the pause and result panels. */
export function expeditionPanel(journey, attempt, result, practice) {
  const note = byId('expeditionNote');
  const action = byId('expeditionAction');
  note.hidden = !attempt;
  action.hidden = !attempt || (!result && !practice);
  if (!attempt) return;
  const { run } = journey;
  const active = run.status === 'active';
  const last = run.log.at(-1);
  const event = practice ? 'Expedition unchanged' :
    !result ? (attempt.leg ? 'Expedition · Leg ' + attempt.leg + '/5' : 'Optional · Halo run') :
    !active ? (run.status === 'lost' ? 'Expedition ended' : 'Expedition complete') :
    !attempt.leg ? (last.result === 'Failed' ? 'Halo missed · No cost' : 'Halo clear · +1 spare') :
    run.chosen ? 'Spare used' : 'Leg ' + attempt.leg + ' complete';
  note.textContent = event + ' · ' + spares(run.spares) + (journey.saved ? '' : ' · Session only');
  action.textContent = !active ? 'View expedition log' : run.chosen ? 'Restart official leg' :
    !ROUTE[run.step].leg ? 'Continue · Optional Halo run' : 'Continue · Leg ' + ROUTE[run.step].leg + '/5';
}
