import { destination } from '../../src/vidgen/data/web/modules/planet-worlds.js';
import { sameActivity } from './universe-travel.mjs';
import { createVoyage, createVoyageStore, helmIssue, performVoyage, restoreVoyage } from './universe-voyage.mjs';

/** Only a departure made here can complete through Explorer. A reload resumes at the Universe helm. */
export function boarding(here,store=createVoyageStore()) {
  let crossing;
  function prepare(blueprint) {
    const issue = store.issue() || store.voyage && helmIssue(store.voyage,here);
    if (issue) throw new Error(issue);
    const active = store.voyage?.operations?.active;
    if (active && !sameActivity(active,explorerActivity(here))) throw new Error('Resume Planet Explorer first.');
    return store.voyage ? restoreVoyage(store.voyage) : createVoyage(blueprint,here);
  }
  function save(v) {
    if (!store.save(v)) throw new Error(store.reason);
    return v;
  }
  return {
    store,prepare,
    takeHelm: blueprint => save(prepare(blueprint)),
    depart(blueprint,to) {
      const v = prepare(blueprint);
      if (!destination(to)) throw new Error('Choose a Planet Explorer destination.');
      performVoyage(v,{op:'depart',to});
      if (v.operations) v.operations.active = null;
      crossing = save(v);
      return v.flight;
    },
    arrive() {
      if (!crossing || crossing !== store.voyage) throw new Error('No crossing in progress.');
      const v = restoreVoyage(crossing);
      performVoyage(v,{op:'skip'});
      if (v.operations && !v.incident) v.operations.active = explorerActivity(v.here,'arrival '+here);
      save(v);
      crossing = null;
      return v;
    },
  };
}

export function explorerActivity(id,stage) {
  return {kind:'explorer',id,here:id,stage};
}

/** Only the current visit may write. A late pagehide must never reclaim a departed ship. */
export function explorerStorage(session,here,blocked) {
  const prefix = 'schu.'+here+'-explorer.';
  let stopped = false;
  const records = session.adapter((v,key,value) => {
    const active = v.operations.active;
    const issue = helmIssue(v,here);
    if (issue || stopped || !sameActivity(active,explorerActivity(here))) {
      throw new Error(issue || 'Planet Explorer is parked. Reload to resume.');
    }
    if (key === 'schu.explorer.discoveries.v1') return;
    if (!key.startsWith(prefix)) throw new Error('This save belongs to a different world.');
    const slot = key.slice(prefix.length).split('.')[0];
    if (['journey','motorway','expedition','glide','clock'].includes(slot))
      active.stage = value === null || slot === 'clock' ? 'orbit' : slot;
  })();
  function write(action) {
    try { action(); }
    catch (error) {
      if (!stopped) blocked?.(error.message);
      stopped = true;
      throw error;
    }
  }
  const target = {
    getItem:records.getItem,
    setItem:(key,value) => write(() => records.setItem(key,value)),
    removeItem:key => write(() => records.removeItem(key)),
  };
  return () => target;
}
