import { flightPlan, chargeSupport, supportKW } from './campaign-route.mjs';
import { arrivalIssue, sameActivity, travelPlan, travelTo } from './universe-travel.mjs';
import { helmIssue, voyageCourse } from './universe-voyage.mjs';
import { starter } from './yard-blueprint.mjs';
import { COURSES } from './yard-course.mjs';
import { sameHull } from './yard-deployment.mjs';
import { startExpedition, trialNames } from './yard-expedition.mjs';
import { afterTrial } from './yard-flight.mjs';
import { startSoaring } from './yard-soaring.mjs';

const changed='Voyage changed. Reload to resume.';

/** Quote a fitted approach or specialist sortie against one frozen selection and voyage. */
export function prepareTrial(session,id,{draft,loaner,mode}={}) {
  const {store,voyage}=session;
  const issue=store.issue() || helmIssue(voyage,voyage?.here);
  if (issue) throw new Error(issue);
  const key='yard-'+id, docking=COURSES.some(course=>course.id===id);
  if (!docking && !Object.hasOwn(trialNames,key)) throw new Error('Choose a Shipyard mission.');
  const activity=docking ? {kind:'kestrel',id} : {kind:'trial',id:key};
  const soaring=id==='silent-flight';
  const companion=docking ? null : loaner ? starter(loaner) :
    draft && !sameHull(voyage.flight.blueprint,draft) ? draft : null;
  const ship=voyage.flight.blueprint.name;
  const label=companion ? loaner ? 'Loaner' : 'Draft' : 'Voyage';
  const usesSupport=!!companion || id==='proxima';
  const route=docking || soaring ? ['earth'] : id==='proxima' ? ['earth','proxima'] : [id];
  const plan=flightPlan(voyage,activity,route,usesSupport ? supportKW(id) : 0);
  if (!plan.ok) throw new Error(plan.reason);
  const description=companion ? label+' · '+companion.name+' deployed from '+ship+'.' :
    ship+' · Fuel use and damage persist, even on retry.';

  function launch(confirmed=false) {
    if (session.voyage!==voyage) throw new Error(changed);
    if (plan.needsConfirmation && confirmed!==true) throw new Error('Confirm the transfer or change of activity first.');
    const issue=store.issue();
    if (issue) throw new Error(issue);
    let course,capture;
    let current=session.update(v=>{
      if (!travelTo(v,plan.to,{activity,confirmed})) return;
      if (docking) {
        ({course,checkpoint:capture}=voyageCourse(store,id,v));
      } else {
        const source=companion ? null : v.flight;
        const bp=companion ?? source.blueprint;
        course=soaring ? startSoaring(bp,{source,mode}) : startExpedition(bp,id,{source,mode});
        if (!usesSupport) capture=next=>{ next.flight=afterTrial(source,course.flight); };
      }
      const count=v.operations.progress[key]??={attempts:0,completed:0};
      count.attempts++;
      v.operations.active={...activity,here:v.here,stage:loaner ?? label,elapsed:0};
    });
    if (current.incident) throw new Error(arrivalIssue(current));
    const {flight}=course;
    let elapsed=0,settled=false;

    function save() {
      if (settled) return;
      if (session.voyage!==current || !sameActivity(current.operations.active,activity)) throw new Error(changed);
      const issue=store.issue() || helmIssue(current,plan.to);
      if (issue) throw new Error(issue);
      const success=docking ? flight.result==='Docked' : soaring ? flight.result==='Landed' : flight.success;
      current=session.update(v=>{
        if (capture) capture(v);
        else chargeSupport(v,id,flight.elapsed-elapsed);
        v.operations.active.elapsed=flight.elapsed;
        if (!flight.result) return;
        if (success && id==='proxima') {
          const quote=travelPlan(v,id,activity);
          if (!quote.ok) throw new Error(quote.reason);
          if (quote.label!==plan.crossings[0]?.label) throw new Error('Transfer cost changed. Return to Missions for a new quote.');
          travelTo(v,id,{activity,confirmed});
        }
        if (success) v.operations.progress[key].completed++;
        v.operations.active=null;
      });
      elapsed=flight.elapsed;
      settled=!!flight.result;
      return arrivalIssue(current);
    }
    const notice=description+(usesSupport ? ' Ship support · '+plan.support+' kW.' : '');
    return {course,save,label,notice};
  }
  return {message:plan.needsConfirmation ? description+' '+plan.message : '',launch};
}
