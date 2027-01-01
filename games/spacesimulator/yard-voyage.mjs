import { createFlight } from './yard-flight.mjs';
import { earthDeployments, needsTow, sameHull } from './yard-deployment.mjs';
import { ask } from './yard-shelf.mjs';
import { el, button, node } from './yard-ui.mjs';
import { createVoyageSession, helmIssue, voyageFromEarth, voyagePlace } from './universe-voyage.mjs';

/** The library holds drawings. Every Earth launch uses the voyage's one physical ship. */
export function installVoyage(yard,deck,trials) {
  const session=yard.session ?? createVoyageSession();
  const {store}=session, flights=earthDeployments(session);
  const dialog=el('yardVoyage'), transfer=el('flightUniverse'), resume=el('yardContinue');
  const notify=(message,error=true)=>(deck.active ?? yard).notice(message,error,6500);
  const helm=()=>location.assign('universe.html');

  function keepDraft() {
    if (!deck.active && yard.placing) {
      notify('Finish or cancel the placement before leaving Shipyard.');
      return false;
    }
    yard.library.saveDraft(yard.bp);
    if (yard.library.saved) return true;
    notify('Could not save your draft. Export it in Library before leaving Shipyard.');
    return false;
  }

  function status() {
    const v=session.voyage;
    if (!v) return store.reason;
    const place=flights.reserved() ? 'Earth · '+(v.operations.active?.stage ?? 'Shipyard') : voyagePlace(v);
    return v.flight.blueprint.name+' · '+place;
  }

  function refresh() {
    const issue=store.issue();
    resume.hidden=!issue && flights.first();
    resume.textContent=issue ?? 'Continue · '+status();
    resume.title=resume.textContent;
  }
  yard.refreshVoyage=refresh;

  function fail(s,reason,leaving=false) {
    const run=s.options.deployment ?? s.options.liveCourse ?? s.options.fleet;
    if (run) run.failed=true;
    if (leaving) yard.notice(reason,true,0);
    else {
      if (!s.paused) s.pause();
      s.notice(reason,true,0);
    }
  }

  function checkpoint(s,leaving=false) {
    if (!s) return;
    const {deployment,liveCourse,fleet}=s.options;
    if (deployment?.failed || deployment?.released || liveCourse?.failed || fleet?.failed) return;
    try {
      if (fleet) fleet.checkpoint();
      else if (liveCourse) {
        s.lastCourseSave=s.flight.elapsed;
        const alarm=liveCourse.save();
        if (alarm) s.notice(alarm+' Choose Hangar, then Universe.',true,0);
      } else if (deployment) {
        deployment.checkpoint(s);
        s.lastSave=performance.now();
      }
    } catch (error) { fail(s,error.message,leaving); }
  }

  async function launch(bp,settings,toHelm=false,paused=false) {
    try {
      const plan=flights.prepare(bp,settings);
      if (plan.message && !await ask('Change flight?',plan.message,'Confirm')) return;
      const run=plan.launch(true,toHelm);
      if (toHelm) return helm();
      deck.trial(run,paused);
    } catch (error) { notify(error.message+' Use Universe to check the voyage.'); }
    finally { refresh(); }
  }

  function pilot() {
    if (deck.active) return;
    try {
      if (!flights.reserved()) return launch(flights.first() ? yard.bp : null,{...yard.options,site:'orbit'},false,true);
      const run=flights.resume();
      const s=deck.trial(run,true);
      if (run.flight.eva) s.notice('Resume to continue EVA · Hold T to reel in and board.');
      else if (run.flight.result) s.notice('Recover the ship or return to Universe with current damage and stores.');
      else s.notice('Flight restored · Resume to take control.');
    } catch (error) { notify(error.message); }
  }

  async function returnShip(s) {
    try {
      s?.pause();
      const run=s?.options.deployment ?? flights.resume();
      if (run.failed || run.released) return;
      if (needsTow(run.flight)) {
        if (!await ask('Recover to Earth orbit?',
          'A tender will tow this ship to 200 km in one month. This ends the flight and preserves damage and stores.','Recover')) return;
      } else if ((s?.trip?.active || run.trip?.active || run.flight.ion?.auto) &&
        !await ask('End guidance?','Take this ship and its current trajectory to Universe.','Transfer')) return;
      run.finish(true);
      run.released=true;
      if (s) deck.exit();
      helm();
    } catch (error) { notify(error.message); }
  }

  function open() {
    if (deck.active || !keepDraft()) return;
    if (flights.first()) return launch(yard.bp,{...yard.options,site:'orbit'},true);
    const current=session.voyage, options=el('voyageOptions');
    const choice=(label,action,style='')=>{
      const b=button(label,async ()=>{
        dialog.close();
        try { await action(); }
        catch (error) { notify(error.message); }
      });
      b.className=style;
      options.append(b);
    };
    options.replaceChildren(node('strong',status()));
    if (!store.invalid && store.issue()) {
      options.append(node('p',store.issue(),'warn'));
      choice('Reload voyage',()=>location.reload());
    } else if (flights.reserved()) {
      choice('Continue Shipyard flight',pilot,'primary');
      const {flight}=flights.resume();
      if (flight.eva) options.append(node('p','Board the ship in Shipyard to return to Universe.'));
      else choice(needsTow(flight) ? 'Recover to orbit · 1 month' : 'Return to Universe',()=>returnShip());
    } else if (current) {
      choice('Continue saved voyage',helm,'primary');
      const issue=helmIssue(current,'earth');
      if (issue) options.append(node('p','To launch here, open the saved voyage. '+issue));
      else {
        choice('Pilot saved ship over Earth',pilot);
        if (!sameHull(yard.bp,current.flight.blueprint)) {
          choice('Change ships · '+yard.bp.name,()=>launch(yard.bp,{...yard.options,site:'orbit'},true));
        }
      }
    }
    if (store.invalid || current && !store.issue()) choice('New voyage · '+yard.bp.name,async ()=>{
      const next=voyageFromEarth(createFlight(yard.bp,{...yard.options,site:'orbit'}));
      if (!await ask('Replace voyage?', 'Start at Earth in '+yard.bp.name+
        '. This permanently deletes the saved voyage, including the current flight, colonies, fleet, missions and road trips.','Replace voyage')) return;
      if (!store.save(next,{replace:true})) throw new Error(store.reason);
      helm();
    },'danger');
    dialog.showModal();
  }

  el('driveShipyard').onclick=()=>{
    if (deck.active) return;
    if (flights.reserved() || store.issue()) return open();
    if (keepDraft()) location.assign('mars-explorer.html?world=earth&motorway=shipyard');
  };
  el('universeLink').onclick=open;
  resume.onclick=()=>{
    const kind=session.voyage?.operations.active?.kind;
    if (!store.issue() && !flights.reserved() && ['trial','kestrel'].includes(kind)) return trials.open();
    if (store.issue() || !flights.reserved() && (helmIssue(session.voyage,'earth') || session.voyage.operations.active)) return open();
    pilot();
  };
  transfer.onclick=()=>{ if (deck.active?.options.deployment) return returnShip(deck.active); };
  deck.addEventListener('launch',({detail})=>{
    if (deck.active) return;
    if (flights.reserved() || store.issue() || helmIssue(session.voyage,'earth')) return open();
    if (keepDraft()) launch(yard.bp,detail);
  });
  function show({detail:s}) {
    const run=s.options.deployment;
    transfer.hidden=!run || !!s.flight.eva || !!run.failed;
    if (run) {
      const label=needsTow(s.flight) ? 'Recover' : 'Universe';
      if (transfer.textContent!==label) transfer.textContent=label;
      s.lastSave??=performance.now();
      if (!s.paused && performance.now()-s.lastSave>=2000) checkpoint(s);
    }
    if (s.options.liveCourse && s.flight.elapsed>s.lastCourseSave &&
        (s.paused || s.flight.result || s.flight.elapsed-s.lastCourseSave>=2)) checkpoint(s);
  }
  deck.addEventListener('start',show);
  deck.addEventListener('frame',show);
  for (const event of ['pause','action']) deck.addEventListener(event,({detail:s})=>{
    if (s.options.deployment || s.options.liveCourse) { checkpoint(s); show({detail:s}); }
    else if (event==='pause' && s.options.fleet) checkpoint(s);
  });
  deck.addEventListener('exit',({detail:s})=>{ checkpoint(s,true); refresh(); });
  window.addEventListener('pagehide',()=>checkpoint(deck.active));
  document.addEventListener('visibilitychange',()=>{ if (document.hidden) checkpoint(deck.active); });
  window.addEventListener('pageshow',event=>{
    if (event.persisted && store.issue() && !store.invalid) location.reload();
  });
  window.addEventListener('storage',()=>{
    const issue=store.issue();
    if (issue && deck.active) fail(deck.active,issue);
    refresh();
  });
  refresh();
  const id=location.hash?.match(/^#kestrel=(.+)$/)?.[1];
  if (location.hash==='#pilot' || location.hash==='#trials' || id) {
    const menu=location.hash==='#trials';
    history.replaceState(null,'',location.pathname+location.search);
    if (id) trials.dock(id);
    else if (menu) trials.open();
    else pilot();
  }
}
