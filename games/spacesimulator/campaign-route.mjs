import { europaTransferring } from './europa-transfer.mjs';
import { marsTransferring } from './mars-transfer.mjs';
import { transferring } from './odyssey-transfer.mjs';
import { proximaSurface } from './proxima-surface.mjs';
import { titanTransferring } from './titan-transfer.mjs';
import { restoreVoyage } from './universe-voyage.mjs';
import { travelPlan, travelTo } from './universe-travel.mjs';

const tours={
  odyssey:['earth','moon','earth'],
  mars:['earth','mars','earth'],
  europa:['earth','venus','earth','ganymede','europa','ganymede','earth'],
  titan:['earth','saturn','titan','earth'],
  titanFree:['titan'],
  proxima:['earth','proxima'],
};

// The flagship moves when the pilot reaches a safe arrival handoff. During a
// coast, the last port remains available for a retry or a different activity.
function stop(id,f) {
  if (!f || ['runway','orbit','service'].includes(f.stage)) return 0;
  const {stage,homebound}=f;
  if (stage==='entry' || stage==='rollout') return tours[id].length-1;
  switch (id) {
    case 'odyssey':
      if (homebound) return stage==='earthApproach' ? 2 : 1;
      return !transferring(f) || stage==='moonCapture' ? 1 : 0;
    case 'mars':
      if (homebound) return stage==='homeApproach' ? 2 : 1;
      return !marsTransferring(f) || stage==='marsApproach' ? 1 : 0;
    case 'europa':
      if (stage==='terraAim') return 6;
      if (['ganymedeBoost','terraCoast'].includes(stage)) return 5;
      if (homebound || !europaTransferring(f) || stage==='europaCapture') return 4;
      if (['ganymedeBrake','approachBelt','europaCoast'].includes(stage)) return 3;
      if (stage==='jupiterCruise') return 2;
      return ['earthAim','earthFlyby'].includes(stage) ? 1 : 0;
    case 'titan':
      if (stage==='titanEarth') return 3;
      if (homebound || !titanTransferring(f) || ['titanShield','titanCanopy'].includes(stage)) return 2;
      return ['cassiniPass','titanCoast'].includes(stage) ? 1 : 0;
    case 'proxima': return proximaSurface(f) ? 1 : 0;
    case 'titanFree': return 0;
  }
}

/** Signal uses the flagship's local relay. Other sites require an actual transfer. */
export function missionSite(id,here) {
  if (id==='signal') return here;
  if (id==='lunar') return 'moon';
  return id==='jupiter' || id==='saturn' ? id : 'earth';
}

export function campaignSite(id,checkpoint) {
  return tours[id][stop(id,checkpoint)];
}

export function supportKW(id) {
  if (id==='signal') return 12;
  if (Object.hasOwn(tours,id)) return 8;
  return 4;
}

// Deployment time is the pilot clock, separate from calendar months on the
// beam. A depleted ship waits for external power instead of getting a refill.
export function chargeSupport(v,id,seconds) {
  if (!Number.isFinite(seconds) || seconds<0) throw new Error('Invalid flight duration.');
  const kw=supportKW(id);
  const energy=Math.min(v.flight.batteryKWh,kw*seconds/3600);
  v.flight.batteryKWh-=energy;
  v.flight.elapsed+=seconds+Math.max(0,seconds-energy*3600/kw);
  v.flight.readings=null;
}

export function launchPlan(v,activity,checkpoint) {
  const {kind,id}=activity;
  const route=kind==='campaign' ? tours[id].slice(stop(id,checkpoint)) : [missionSite(id,v.here)];
  return flightPlan(v,activity,route,supportKW(id));
}

/** Price the actual transfers, including flybys, on a disposable copy of the ship. */
export function flightPlan(v,activity,route,support) {
  const plan=travelPlan(v,route[0],activity);
  if (!plan.ok) return plan;
  const crossings=[];
  if (route.length>1) {
    const preview=restoreVoyage(v);
    for (const [index,to] of route.entries()) {
      const quote=travelPlan(preview,to,activity);
      if (!quote.ok) return quote;
      if (index) crossings.push(quote);
      if (!travelTo(preview,to,{activity,confirmed:true})) break;
    }
  }
  const lines=[];
  if (plan.park) lines.push('Park '+plan.park.id+' at its last checkpoint.');
  if (!plan.local) lines.push('Before launch · '+plan.label);
  if (crossings.length) lines.push('At flight checkpoints',...crossings.map(q=>q.label));
  if (support) lines.push('Ship support · '+support+' kW during flight. Time and energy use persist.');
  return {...plan,crossings,support,needsConfirmation:plan.needsConfirmation || !!crossings.length,
    message:lines.join('\n')};
}
