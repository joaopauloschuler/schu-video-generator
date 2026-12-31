import { sameDesign } from './yard-blueprint.mjs';
import { createFlight } from './yard-flight.mjs';
import { earthTrial } from './yard-path-panel.mjs';
import { ask } from './yard-shelf.mjs';
import { el, button, node } from './yard-ui.mjs';
import { createVoyageStore, destinationName, earthFlight, helmIssue, voyageFromEarth } from './universe-voyage.mjs';

const inOrbit = f => f.site && f.environment==='orbit' && !f.eva && !f.result;

/** The assembly draft stays in the library. Only a voyage flight autosaves to Universe. */
export function installVoyage(yard,deck) {
  const store=createVoyageStore(), dialog=el('yardVoyage'), transfer=el('flightUniverse');
  const notify=(message,error=true)=>(deck.active ?? yard).notice(message,error,6500);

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

  function save(v,replace=false) {
    if (!store.save(v,{replace})) throw new Error(store.reason);
  }

  function checkpoint(s,leaving=false) {
    if (!s?.options.voyage || !inOrbit(s.flight)) return;
    try {
      save(voyageFromEarth(s.flight,store.voyage));
    } catch (error) {
      if (leaving) yard.notice(error.message,true,6500);
      else { s.pause(); notify(error.message); }
    }
  }

  function pilot() {
    if (!store.voyage) return notify(store.reason || 'No saved voyage on this device.');
    try {
      const f=earthFlight(store.voyage);
      save(store.voyage);
      let last=f.elapsed;
      const s=deck.start(f,{
        ...earthTrial(),label:'Voyage',voyage:true,paused:true,
        frame(session) {
          if (f.elapsed-last>=5) {
            last=f.elapsed;
            checkpoint(session);
          }
        },
        exit(session) {
          if (inOrbit(f)) checkpoint(session,true);
          else yard.notice('Voyage kept at the last crewed orbit.',true);
        },
      });
      s.notice('Resume to pilot · Universe saves in orbit with everyone aboard.',false,7000);
    } catch (error) { notify(error.message); }
  }

  function enter(v,replace=false) {
    save(v,replace);
    location.assign('universe.html');
  }

  function open(s) {
    s?.pause();
    if (!keepDraft()) return;
    const current=store.voyage;
    const flight=()=>s?.flight ?? createFlight(yard.bp,{...yard.options,site:'orbit'});
    const launch=previous=>voyageFromEarth(flight(),previous);
    try {
      if (s?.options.voyage) return enter(launch(current));
      if (!current && !store.invalid) return enter(launch(null));
    } catch (error) { return notify(error.message); }

    const options=el('voyageOptions');
    const choice=(label,action,style='')=>{
      const b=button(label,async ()=>{
        dialog.close();
        try { await action(); }
        catch (error) { notify(error.message); }
      });
      b.className=style;
      options.append(b);
    };
    options.replaceChildren();
    const name=(s?.flight.blueprint ?? yard.bp).name;
    if (current) {
      const saved=current.flight.blueprint.name, where=destinationName(current.transit?.to ?? current.here);
      options.append(node('strong',saved+' · '+(current.transit?'En route to '+where:where+' orbit')));
      choice('Continue saved voyage',()=>enter(current),'primary');
      const issue=helmIssue(current,'earth');
      if (issue) options.append(node('p','To change ships at Earth, open the saved voyage. '+issue));
      else {
        if (!s) choice('Pilot saved ship over Earth',pilot);
        const bp=s?.flight.blueprint ?? yard.bp;
        if (s || !sameDesign(bp,current.flight.blueprint)) {
          choice('Change ships · '+name,async ()=>{
            const next=launch(current);
            if (await ask('Change ships at Earth?',
              'Replace the saved flight of '+saved+' with '+name+' and its current stores. Crew take new stations if the design changes. Keep your colonies, journal and discoveries.','Change ships')) enter(next);
          });
        }
      }
    } else options.append(node('p',store.reason,'warn'));
    choice('New voyage · '+name,async ()=>{
      const next=launch(null);
      const saved=current?'the saved voyage and all its progress':'the unreadable voyage';
      if (await ask('Replace voyage?', 'Start at Earth in '+name+'. This permanently deletes '+saved+'.','Replace voyage')) enter(next,true);
    },'danger');
    dialog.showModal();
  }

  el('driveShipyard').onclick=()=>{
    if (keepDraft()) location.assign('mars-explorer.html?world=earth&motorway=shipyard');
  };
  el('universeLink').onclick=()=>open();
  transfer.onclick=()=>open(deck.active);
  function show({detail:s}) {
    transfer.hidden=!(s.options.trial || s.options.voyage) || !inOrbit(s.flight);
  }
  deck.addEventListener('start',show);
  deck.addEventListener('frame',show);
  window.addEventListener('pagehide',()=>checkpoint(deck.active));
  document.addEventListener('visibilitychange',()=>{ if (document.hidden) checkpoint(deck.active); });
  if (location.hash==='#pilot') {
    history.replaceState(null,'',location.pathname+location.search);
    pilot();
  }
}
