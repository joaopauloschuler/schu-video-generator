import { completed } from './flight.mjs';

export const ROUTE = [
  { leg: 1, ids: ['runway'] },
  { leg: 2, ids: ['rescue', 'lunar'], name: 'Rescue or lunar cargo' },
  { leg: null, ids: ['halo'] },
  { leg: 3, ids: ['jupiter', 'saturn'], name: 'Jupiter or Saturn' },
  { leg: 4, ids: ['signal', 'mountain'], name: 'Black hole or asteroid' },
  { leg: 5, ids: ['return'] },
];

const KEY = 'schu-space-simulator/expedition';
export const MEDALS = ['Gold', 'Silver', 'Bronze'];
export const SPARES = 2;

function initial() {
  return { log: [], chosen: null, step: 0, spares: SPARES, status: 'active' };
}

function allowed(run, id) {
  return run.status === 'active' && ROUTE[run.step].ids.includes(id) && (!run.chosen || run.chosen === id);
}

function outcome(run, id, result) {
  if (!allowed(run, id)) return null;
  const optional = id === 'halo';
  const success = MEDALS.includes(result);
  if (!success && result !== 'Failed' && !(result === 'Skipped' && optional && !run.chosen)) return null;
  const retry = !success && !optional;
  const lost = retry && !run.spares;
  const step = retry ? run.step : run.step + 1;
  return {
    step,
    log: [...run.log, { id, result }],
    chosen: retry && !lost ? id : null,
    spares: run.spares + (optional && success ? 1 : retry && !lost ? -1 : 0),
    status: lost ? 'lost' : step === ROUTE.length ? 'complete' : 'active',
  };
}

// Rebuild spares, route and final status from the same rules as live flights.
function restore(save) {
  if (save?.version !== 1 || !Array.isArray(save.log) || save.log.length > ROUTE.length + SPARES + 1) return null;
  let run = initial();
  for (const entry of save.log) {
    run = outcome(run, entry?.id, entry?.result);
    if (!run) return null;
  }
  if (save.chosen === null) return run.log.length && !run.chosen ? run : null;
  return allowed(run, save.chosen) ? { ...run, chosen: save.chosen } : null;
}

/** Save only decisions and outcomes. A fresh launch always starts at the beginning of a leg. */
export function expedition(storage = () => globalThis.localStorage) {
  let run = null;
  let saved = false;
  try {
    run = restore(JSON.parse(storage().getItem(KEY)));
    saved = Boolean(run);
  } catch { /* Missing or malformed storage leaves the board ready for a new trip. */ }

  function update(next) {
    run = next;
    try {
      storage().setItem(KEY, JSON.stringify({ version: 1, log: run.log, chosen: run.chosen }));
      saved = true;
    } catch { saved = false; }
  }

  function launch(id, from = run) {
    if (!from || !allowed(from, id)) return null;
    const attempt = { ...from, chosen: id };
    update(attempt);
    return {
      id, leg: ROUTE[attempt.step].leg,
      finish(flight, practice, score) {
        // A settled, replaced or rewound attempt cannot spend another spare.
        if (run !== attempt || !flight.result || practice) return;
        const next = outcome(run, id, completed(flight) ? score?.medal : 'Failed');
        if (next) update(next);
      },
    };
  }

  function skipHalo() {
    const next = run && outcome(run, 'halo', 'Skipped');
    if (next) update(next);
  }

  return {
    get run() { return run; },
    get saved() { return saved; },
    canLaunch: id => !!run && allowed(run, id),
    get canSkipHalo() { return !!run && allowed(run, 'halo') && !run.chosen; },
    start: () => launch('runway', initial()),
    launch: id => launch(id),
    skipHalo,
  };
}
