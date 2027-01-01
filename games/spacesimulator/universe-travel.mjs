import { course, destinationName, helmIssue, performVoyage } from './universe-voyage.mjs';

export function sameActivity(a,b) {
  return !!a && a.kind===b?.kind && a.id===b.id;
}

/** Quote the transfer and any change of activity. Opening a link never authorizes either. */
export function travelPlan(v,to,activity) {
  const reason=helmIssue(v,v?.here);
  if (reason) return {ok:false,reason};
  const from=v.here, local=from===to;
  const quote=local ? {ok:true,to,months:0,burnKg:0} : course(v,to);
  if (!quote.ok) return quote;
  const active=v.operations?.active;
  // Between legs the expedition remembers the finished leg until the pilot chooses the next.
  const nextLeg=active?.kind==='expedition' && active.stage==='choose' && activity?.kind==='expedition';
  const park=active && !nextLeg && !sameActivity(active,activity) ? active : null;
  const label=local ? destinationName(to) : destinationName(from)+' → '+destinationName(to)+
    ' · '+quote.drive+' · '+quote.months+' months · '+Number(quote.burnKg.toPrecision(4))+' kg fuel';
  return {...quote,from,local,park,label,needsConfirmation:!local || !!park};
}

/** Call inside session.update. Commit an arrival alarm and defer the requested launch until repair. */
export function travelTo(v,to,{activity,confirmed=false}={}) {
  const plan=travelPlan(v,to,activity);
  if (!plan.ok) throw new Error(plan.reason);
  if (plan.needsConfirmation && confirmed!==true) throw new Error('Confirm the transfer or change of activity first.');
  if (!plan.local) {
    performVoyage(v,{op:'depart',to});
    performVoyage(v,{op:'skip'});
  }
  if ((plan.park || !plan.local) && v.operations) v.operations.active=null;
  return !v.incident;
}

export function arrivalIssue(v) {
  if (v?.incident) return destinationName(v.here)+' arrival · '+v.incident.kind+
    '. Resolve the alarm at the Universe helm, then resume.';
}
