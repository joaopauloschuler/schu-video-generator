import { LIMITS } from './flight.mjs';
import { docked, journey, journeyFlight, safeEntry, validSnapshot } from './journey.mjs';
import { LAUNCH_BUDGET, dockingWear } from './odyssey-flight.mjs';
import { returnFlight } from './return.mjs';
import { matches, matchesShape } from './snapshot.mjs';
import { TITAN_TRANSFER_CAPACITY, safeTitanTransfer, titanTransferFields, titanTransferring } from './titan-transfer.mjs';
import { safeTitanFlight, titanFlightFields, titanFlying } from './titan-flight.mjs';
import { safeTitanSub, titanDiving, titanSubFields } from './titan-sub.mjs';
import { TITAN_SEED, TITAN_SITES } from './titan-world.mjs';
import { titanSurveyFields, validTitanSurvey } from './titan-survey.mjs';

const KEY = 'schu-space-simulator/titan';
const ATLAS = KEY + '-atlas';
const maxDockWear = dockingWear(LIMITS.closing, LIMITS.drift);
const initial = () => ({ ...journeyFlight(), destination: 'titan' });

// Keep radar nibbles immutable, including on earlier frames of the recorder.
function union(a, b) {
  if (a === b) return a;
  let radar = '';
  for (let i = 0; i < a.length; i++) radar += (parseInt(a[i], 16) | parseInt(b[i], 16)).toString(16);
  return radar;
}

/** Share only science and terrain between the two independent save slots.
 * A board can hold one atlas for both trips even if storage is unavailable. */
export function titanAtlas(storage = () => globalThis.localStorage) {
  let survey = Object.freeze(titanSurveyFields());
  let saved = false;
  function merge(other) {
    const titanRadar = union(survey.titanRadar, other.titanRadar);
    const titanFinds = survey.titanFinds | other.titanFinds;
    if (titanRadar !== survey.titanRadar || titanFinds !== survey.titanFinds) {
      survey = Object.freeze({ titanRadar, titanFinds, titanTarget: '' });
    }
  }
  function refresh() {
    try {
      const data = JSON.parse(storage().getItem(ATLAS));
      if (data?.version === 1 && data.seed === TITAN_SEED && validTitanSurvey(data) && data.titanTarget === '') {
        merge(data);
        saved = data.titanFinds === survey.titanFinds && data.titanRadar === survey.titanRadar;
      } else saved = false;
    } catch { saved = false; }
  }
  function sync(f) {
    if (f.titanSeed !== TITAN_SEED || !validTitanSurvey(f)) return;
    refresh();
    const previous = survey;
    merge(f);
    f.titanRadar = survey.titanRadar;
    f.titanCatalog = survey.titanFinds;
    if (previous === survey && saved) return;
    try {
      storage().setItem(ATLAS, JSON.stringify({ version: 1, seed: TITAN_SEED, ...survey }));
      saved = true;
    } catch { saved = false; }
  }
  return {
    sync,
    get survey() { refresh(); return survey; },
    get saved() { return saved; },
  };
}

const { gates } = journeyFlight();
const freeBase = {
  destination: 'titan', odyssey: true, result: null, condition: 100, propellant: 0,
  gates, gateIndex: gates.length, range: 0, closing: 0,
};
const exploration = () => ({ ...freeBase, ...titanFlightFields({ titanFree: true }) });
const local = f => titanFlying(f) || titanDiving(f);

function sortieShape(f, shape) {
  Object.assign(shape, titanFlightFields());
  if (f.titanDives) Object.assign(shape, titanSubFields(shape));
}

function safeSortie(f) {
  return f.range === 0 && f.closing === 0 && Number.isInteger(f.titanCatalog) &&
    f.titanCatalog >= 0 && f.titanCatalog < 2 ** TITAN_SITES.length && (f.titanCatalog & f.titanFinds) === f.titanFinds &&
    safeTitanFlight(f) && safeTitanSub(f);
}

function safeExploration(f) {
  if (!local(f) || !matches(f, freeBase) || !f.titanFree || f.titanEpoch !== 0 || f.titanOffset !== 0 ||
      Math.abs(f.titanTime - 6 * f.elapsed) > 1e-5 + f.elapsed * 1e-7) return false;
  const shape = { ...freeBase };
  sortieShape(f, shape);
  return matchesShape(f, shape) && safeSortie(f);
}

function safeJourney(f) {
  const shape = initial();
  if (['runway', 'orbit', 'service'].includes(f.stage)) {
    const wear = f.stage === 'service' ? maxDockWear : 0;
    return !f.kit && Number.isInteger(f.condition) && f.condition >= 100 - wear && validSnapshot(f, shape, LAUNCH_BUDGET);
  }
  const entry = f.stage === 'entry';
  if (!(local(f) || titanTransferring(f) || entry)) return false;
  const deployed = local(f) || f.homebound;
  Object.assign(shape, titanTransferFields(false));
  if (deployed) sortieShape(f, shape);
  if (entry) Object.assign(shape, returnFlight());
  if (!validSnapshot(f, shape, TITAN_TRANSFER_CAPACITY) || f.kit !== !deployed ||
      !safeTitanTransfer(f, { maxDockWear })) return false;
  if (!deployed) return docked(f);
  return !f.titanFree && safeSortie(f) && (!entry || safeEntry(f));
}

function trip(key, start, safe, storage, atlas, openEnded) {
  let target;
  const route = journey(key, start, safe, storage, {
    openEnded, prepare: atlas.sync, onResume(input) { target = input.target; },
  });
  return Object.assign(route, { atlas, target: id => target?.(id) ?? false });
}

export function titanJourney(storage, atlas = titanAtlas(storage)) {
  return trip(KEY, initial, safeJourney, storage, atlas, false);
}

export function titanExploration(storage, atlas = titanAtlas(storage)) {
  return trip(KEY + '-free', exploration, safeExploration, storage, atlas, true);
}
