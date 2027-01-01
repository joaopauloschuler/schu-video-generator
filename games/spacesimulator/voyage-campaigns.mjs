import { completed } from './flight.mjs';
import { flightInput } from './input.mjs';
import { MISSIONS, missionFlight, pilotLog } from './missions.mjs';
import { expedition } from './expedition.mjs';
import { titanAtlas } from './titan.mjs';
import { journeys } from './universe-operations.mjs';
import { helmIssue } from './universe-voyage.mjs';
import { arrivalIssue, sameActivity, travelPlan, travelTo } from './universe-travel.mjs';
import { campaignSite, launchPlan, supportKW } from './campaign-route.mjs';

const byId=id=>MISSIONS.find(m=>m.id===id);
const unsafe=Symbol('Keep last safe handoff');
const changed='Voyage changed. Reopen the board to resume.';
function requireClear(reason) {
  if (reason) throw new Error(reason);
}

function progress(v,id) {
  return v.operations.progress[id]??={attempts:0,completed:0};
}

function attempt(v,id,restart,alreadyCompleted=false) {
  const record=progress(v,id);
  if (restart || !alreadyCompleted && record.attempts===record.completed) record.attempts++;
}

function surveyed(id,f) {
  return id==='proxima' && !!f.reports || id==='titanFree' && f.titanEvidence;
}

function checkpoint(v,activity,flight) {
  v.operations.active={...activity,here:v.here,stage:flight.stage ?? 'docking',elapsed:flight.elapsed};
}

// Deployment time is the pilot clock, separate from calendar months on the
// beam. A depleted ship waits for external power instead of getting a refill.
function support(v,id,seconds) {
  if (!Number.isFinite(seconds) || seconds<0) throw new Error('Invalid flight duration.');
  const kw=supportKW(id);
  const energy=Math.min(v.flight.batteryKWh,kw*seconds/3600);
  v.flight.batteryKWh-=energy;
  v.flight.elapsed+=seconds+Math.max(0,seconds-energy*3600/kw);
  v.flight.readings=null;
}

function campaignResult(v,run,previous) {
  const {trip,flight,activity}=run;
  const {id}=activity;
  if (trip.status==='complete') {
    if (!completed(flight) || v.here!=='earth' || previous.stage!=='entry') throw new Error('Finish the Earth return first.');
    progress(v,id).completed++;
    v.operations.active=null;
    return;
  }
  // A failed sortie can restart at its last safe handoff, including after reload.
  checkpoint(v,activity,trip.checkpoint);
  if (surveyed(id,trip.checkpoint) && !surveyed(id,previous)) {
    const record=progress(v,id);
    if (record.completed<record.attempts) record.completed++;
  }
}

function missionResult(v,run,storage) {
  const {mission,flight,leg,route,activity}=run;
  const score=pilotLog(storage).record(mission,flight,false);
  if (score) progress(v,mission.id).completed++;
  v.operations.active=null;
  if (leg) {
    const previous=route.run;
    leg.finish(flight,false,score);
    if (!route.saved || route.run===previous) throw new Error('Unable to record this expedition leg.');
    if (route.run.status==='complete') progress(v,'expedition').completed++;
    if (route.run.status==='active') {
      v.operations.active={...activity,here:v.here,stage:route.run.chosen?'retry':'choose'};
    }
  }
  return score;
}

/** One live official flight. Only validated handoffs, results and explicit launches can change the voyage. */
export function createCampaigns(session,{confirm=()=>false,blocked=()=>{}}={}) {
  const {storage,store}=session;
  let live,reason='';
  const accept=offer=>!offer.needsConfirmation || confirm(offer)===true;

  function fail(error,run) {
    run?.input.halt();
    reason=error.message;
    blocked(reason);
    return null;
  }

  function ready() {
    const v=session.voyage;
    requireClear(!v && store.reason || helmIssue(v,v?.here) || store.issue());
    return v;
  }

  function check(run) {
    if (!run || run!==live || run.input.halted || run.snapshot!==session.voyage) throw new Error(changed);
    requireClear(helmIssue(run.snapshot,run.here));
    if (!run.settled && !sameActivity(run.snapshot.operations.active,run.activity)) throw new Error(changed);
  }

  // Read views always reflect the last commit, even if an adapter caught a
  // rejected save after updating its own in-memory state.
  function read(open) {
    let snapshot,view;
    return ()=>{
      if (!view || snapshot!==session.voyage) {
        snapshot=session.voyage;
        view=open(storage);
      }
      return view;
    };
  }

  function crossing(v,run,to) {
    if (v.here===to) return;
    const expected=run.crossings[0];
    if (to!==expected?.to || expected.from!==v.here) throw new Error('Restore the previous flight checkpoint.');
    const quote=travelPlan(v,to,run.activity);
    requireClear(quote.reason);
    if (quote.label!==expected.label && !accept({...quote,message:'Revised course · '+quote.label})) {
      throw new Error('Transfer cancelled. Resume from the previous checkpoint.');
    }
    travelTo(v,to,{activity:run.activity,confirmed:true});
    run.crossings.shift();
  }

  function transition(run,flight,save) {
    if (run!==live || run.settled || run.input.halted || run.input.retried || (!save && !flight.result)) return;
    try {
      check(run);
      requireClear(store.issue());
      const previous=run.trip?.checkpoint;
      let score;
      run.snapshot=session.update(v=>{
        if (save) {
          save();
          if (!run.trip.saved) throw new Error('Unable to save this checkpoint. Reload to resume.');
          const next=run.trip.checkpoint;
          if (next===previous && !flight.result) throw unsafe;
          if (next!==previous && next) crossing(v,run,campaignSite(run.activity.id,next));
          campaignResult(v,run,previous);
        } else score=missionResult(v,run,storage);
        support(v,run.activity.id,flight.elapsed-(previous?.elapsed ?? 0));
      });
      run.here=run.snapshot.here;
      run.settled=!!flight.result;
      run.score=score;
      requireClear(arrivalIssue(run.snapshot));
    } catch (error) {
      if (error!==unsafe) fail(error,run);
    }
  }

  function launch(activity,{restart=false,continued=false}={}) {
    const {id,kind}=activity;
    const campaign=kind==='campaign';
    try {
      const snapshot=ready();
      const mission=campaign ? null : byId(id);
      if (campaign ? !Object.hasOwn(journeys,id) : !mission) throw new Error('Choose a valid flight.');
      const trip=campaign && journeys[id](storage);
      const route=kind==='expedition' && expedition(storage);
      if (route && !restart && !route.canLaunch(id)) throw new Error('Choose the next expedition leg.');
      if (trip && !restart && !trip.checkpoint) throw new Error('No checkpoint. Start this campaign first.');
      const plan=launchPlan(snapshot,activity,restart ? null : trip?.checkpoint);
      requireClear(plan.reason);
      if (!accept(plan)) return null;
      if (snapshot!==session.voyage) throw new Error(changed);
      const run={activity,mission,route,trip,crossings:plan.crossings,attempt:null};
      const onTransition=(f,save)=>transition(run,f,save);
      run.snapshot=session.update(v=>{
        if (!travelTo(v,plan.to,{activity,confirmed:true})) return;
        if (trip) {
          Object.assign(run,restart ? trip.start(onTransition) : trip.resume(onTransition));
          if (!run.flight || !trip.saved) throw new Error('Unable to open this campaign checkpoint.');
          attempt(v,id,restart,surveyed(id,run.flight));
        } else {
          if (route) {
            run.leg=restart ? route.start() : route.launch(id);
            if (!run.leg || !route.saved) throw new Error('Unable to open this expedition leg.');
            run.attempt={id,leg:run.leg.leg};
            attempt(v,'expedition',restart);
          }
          run.flight=missionFlight(mission);
          run.input=flightInput(run.flight,onTransition);
          attempt(v,id,!continued);
        }
        checkpoint(v,activity,run.flight);
      });
      live?.input.halt();
      live=null;
      requireClear(arrivalIssue(run.snapshot));
      run.here=run.snapshot.here;
      live=run;
      reason='';
      return {mission,attempt:run.attempt,flight:run.flight,input:run.input};
    } catch (error) { return fail(error); }
  }

  function skipHalo() {
    try {
      const v=ready(),route=expedition(storage);
      if (!route.canSkipHalo) throw new Error('Halo is unavailable.');
      const activity={kind:'expedition',id:route.run.log.at(-1).id};
      const plan=travelPlan(v,v.here,activity);
      if (plan.park && !accept({...plan,message:'Park '+plan.park.id+' and skip Halo?'})) return null;
      session.update(draft=>{
        travelTo(draft,draft.here,{activity,confirmed:true});
        route.skipHalo();
        if (!route.saved) throw new Error('Unable to save this expedition.');
        draft.operations.active={...activity,here:draft.here,stage:'choose'};
      });
      if (plan.park) live?.input.halt();
      else if (live?.settled) live.snapshot=session.voyage;
      return true;
    } catch (error) { return fail(error); }
  }

  function control(action) {
    try {
      check(live);
      requireClear(store.issue());
      const result=action(live.input);
      return !live.input.halted && (result ?? true);
    } catch (error) { return fail(error,live); }
  }

  const trips=Object.fromEntries(Object.entries(journeys).map(([id,open])=>{
    const current=read(open),activity={kind:'campaign',id};
    return [id,{
      get status(){return current().status;},
      get checkpoint(){return current().checkpoint;},
      get saved(){return current().saved;},
      start:()=>launch(activity,{restart:true}),
      resume:()=>launch(activity),
    }];
  }));
  const route=read(expedition),atlas=read(titanAtlas),log=read(pilotLog);
  const journey={
    get run(){return route().run;},
    get saved(){return route().saved;},
    start:()=>launch({kind:'expedition',id:'runway'},{restart:true}),
    launch:id=>launch({kind:'expedition',id}),
    skipHalo,
  };

  function resumeActive() {
    const active=session.voyage?.operations.active;
    if (!active || !['campaign','mission','expedition'].includes(active.kind)) return null;
    const {kind,id}=active;
    if (kind==='expedition' && journey.run?.chosen!==id) return {board:'expedition'};
    return launch({kind,id},{continued:active.stage!=='retry'});
  }

  return {
    trips,journey,resumeActive,
    atlas:{get survey(){return atlas().survey;},get saved(){return atlas().saved;}},
    log:{best:item=>log().best(item)},
    mission:item=>launch({kind:'mission',id:typeof item==='string'?item:item?.id}),
    get score(){return live && !live.input.retried ? live.score : null;},
    get reason(){return reason;},
    pause:(now,options)=>control(input=>input.pause(now,options)),
    resume:now=>control(input=>input.resume(now)),
    retry:()=>control(input=>input.retry()),
    takeOver:index=>control(input=>input.takeOver(index)),
    target:id=>control(input=>input.target(id)),
  };
}
