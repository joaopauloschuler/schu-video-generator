import { cityPlan } from './universe-city-plan.mjs';
import { advanceGenesis, restoreGenesis } from './universe-genesis.mjs';
import { GLASS_LAKE } from './universe-operations.mjs';
import { roverPose } from './universe-rover.mjs';
import { travelPlan, travelTo } from './universe-travel.mjs';
import { helmIssue, objective, performVoyage } from './universe-voyage.mjs';

// Quote the same local survey, mining and landing orders offered at the helm.
function settlement(v,months) {
  if (v.genesis.colonies.mars) return [];
  const genesis=restoreGenesis(v.genesis), preview={...v,genesis,here:'mars'};
  if (months) advanceGenesis(genesis,months);
  const orders=[];
  while (!genesis.colonies.mars) {
    const {command,title}=objective(preview);
    if (!command) throw new Error('Gather the landing kit at the Universe helm first.');
    const result=performVoyage(preview,{op:'genesis',command});
    let label=title;
    if (result.months) label+=' · '+result.months+' months';
    if (result.cost) {
      const kit=Object.entries(result.cost).map(([resource,n])=>n+' '+resource);
      label='Found '+genesis.colonies.mars.name+' with '+result.colonists+' settlers · '+kit.join(', ');
    }
    orders.push({command,label});
  }
  return orders;
}

/** Only the accepted quote can spend fuel, advance the calendar and settle Mars. */
export function planLake(session) {
  const owner=session.voyage;
  const plan=travelPlan(owner,'mars',GLASS_LAKE);
  if (!plan.ok) throw new Error(plan.reason);
  const orders=settlement(owner,plan.months);
  const needsConfirmation=plan.needsConfirmation || orders.length>0;
  function launch(confirmed=false) {
    if (owner!==session.voyage) throw new Error('Voyage changed. Reload to resume.');
    if (needsConfirmation && confirmed!==true) throw new Error('Confirm the trip first.');
    return session.update(v=>{
      if (plan.needsConfirmation && !travelTo(v,'mars',{activity:GLASS_LAKE,confirmed})) return;
      const issue=helmIssue(v,'mars');
      if (issue) throw new Error(issue);
      for (const {command} of orders) performVoyage(v,{op:'genesis',command});
      v.trip??=roverPose(cityPlan(v.genesis,'mars'));
      v.operations.active={...GLASS_LAKE};
    });
  }
  return {plan,needsConfirmation,steps:orders.map(order=>order.label),launch};
}
