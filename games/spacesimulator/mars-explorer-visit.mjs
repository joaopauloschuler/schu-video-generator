import { destination, departurePad, readArrival } from './mars-explorer-route.mjs';
import { sharedPin } from './mars-explorer-atlas.mjs';
import { explorerActivity, explorerStorage } from './mars-explorer-voyage.mjs';
import { createSettlements } from './mars-explorer-settlements.mjs';
import { createExpedition } from './mars-explorer-expedition.mjs';
import { createVoyage } from './universe-voyage.mjs';
import { arrivalIssue, sameActivity, travelPlan, travelTo } from './universe-travel.mjs';

/** Rebuild the occupied vehicle without autosaving a drive while quoting an external link. */
function savedPad(session,active) {
  const base = destination(active.id);
  if (!base?.surface) return;
  const {world} = createSettlements(base,session.storage);
  const flight = createExpedition(session.storage,world,{resume:active.stage});
  if (active.stage === 'journey' && !flight.journey ||
      active.stage === 'motorway' && !flight.motorway) return;
  return departurePad(flight);
}

/** A URL requests an exact destination. Only a just-completed crossing has an approach. */
export function planVisit(session,url) {
  const {store,voyage:current} = session, params = url.searchParams;
  if (!current) throw new Error(store.reason);
  const fresh = store.fresh;
  const home = fresh || ['proxima','ember'].includes(current.here) ? 'mars' : current.here;
  const id = params.get('world') ?? home;
  const base = destination(id);
  if (!base) throw new Error('Choose a Planet Explorer world. Proxima and Ember are at the Universe helm.');
  const activity = explorerActivity(id);
  const plan = travelPlan(current,id,activity);
  if (!plan.ok) throw new Error(plan.reason);
  const active = current.operations.active;
  let pad;
  if (!plan.local && active?.kind === 'explorer' && active.stage && active.stage !== 'orbit' &&
      !active.stage.startsWith('arrival ')) {
    pad = savedPad(session,active);
    if (!pad) throw new Error('Continue your expedition and reach a spaceport or return to orbit before departure.');
  }

  const request = readArrival(url,base);
  const local = plan.local && sameActivity(active,activity);
  const arrival = local && request && !params.has('ship') && active.stage === 'arrival '+request.from.id ?
    request : null;
  const shared = !arrival && sharedPin(url,base);
  const road = !arrival && !shared && params.get('motorway');
  const inOrbit = !!(arrival || shared || params.has('orbit') || !fresh && !plan.local);
  const stage = local && active.stage;
  const sameRoad = stage === 'journey' ? road === 'world' :
    stage === 'motorway' && Object.hasOwn(current.operations.records,'schu.'+id+'-explorer.motorway.'+road+'.v1');
  const resume = !inOrbit && (!road || sameRoad) && !params.has('expedition') && stage;
  const orbit = !!(inOrbit || resume === 'orbit' || resume && resume.startsWith('arrival '));
  if (stage && !resume && !stage.startsWith('arrival ') && stage !== 'orbit' &&
      (inOrbit || stage !== 'expedition')) {
    plan.park = active;
    plan.needsConfirmation = true;
  }
  function open(confirmed = false,blueprint,blocked) {
    if (session.voyage !== current) throw new Error('Voyage changed. Reload to resume.');
    if ((fresh || plan.needsConfirmation) && confirmed !== true) throw new Error('Confirm the voyage first.');
    const next = session.update(v => {
      if (fresh) Object.assign(v,createVoyage(blueprint,id));
      else if (!travelTo(v,id,{activity,confirmed})) return;
      const slot = base.surface ? 'expedition' : 'glide';
      const saved = v.operations.records['schu.'+id+'-explorer.'+slot+'.v1'];
      v.operations.active = explorerActivity(id,orbit ? 'orbit' : resume || (saved ? slot : 'orbit'));
    });
    if (next.incident) throw new Error(arrivalIssue(next));
    return {base,arrival,shared,orbit,road,resume,session,storage:explorerStorage(session,id,blocked)};
  }
  return {base,fresh,plan,pad,open};
}
