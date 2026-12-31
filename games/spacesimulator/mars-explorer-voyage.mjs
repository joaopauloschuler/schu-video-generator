import { destination } from '../../src/vidgen/data/web/modules/planet-worlds.js';
import { createVoyage, createVoyageStore, helmIssue, performVoyage, restoreVoyage } from './universe-voyage.mjs';

/** Only a departure made here can complete through Explorer. A reload resumes at the Universe helm. */
export function boarding(here,store=createVoyageStore()) {
  let crossing;
  function prepare(blueprint) {
    const issue = store.reason || store.voyage && helmIssue(store.voyage,here);
    if (issue) throw new Error(issue);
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
      crossing = save(v);
      return v.flight;
    },
    arrive() {
      if (!crossing || crossing !== store.voyage) throw new Error('No crossing in progress.');
      const v = restoreVoyage(crossing);
      performVoyage(v,{op:'skip'});
      save(v);
      crossing = null;
      return v;
    },
  };
}
