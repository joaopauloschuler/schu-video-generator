import { button, el, node } from './yard-ui.mjs';
import { continuation } from './voyage-board.mjs';
import { calendar } from './universe-bearing.mjs';
import { planLake } from './universe-lake.mjs';
import { newVoyage } from './universe-panels.mjs';
import { arrivalIssue } from './universe-travel.mjs';
import { createVoyage, shipyardIssue, voyagePlace } from './universe-voyage.mjs';

const link=(text,href)=>Object.assign(node('a',text,'link'),{href});
const board=()=>link('Mission board','index.html#missions');

function entryPanel(title) {
  const dialog=el('console'), body=el('content');
  body.replaceChildren();
  el('loading').hidden=true;
  el('close').hidden=true;
  el('consoleTitle').textContent=title;
  dialog.className='entry';
  dialog.dataset.panelName='entry';
  dialog.oncancel=e=>e.preventDefault();
  if (!dialog.open) dialog.showModal();
  return body;
}

export function reloadVoyage(reason) {
  entryPanel('Voyage paused').append(node('p',reason),button('Reload voyage',()=>location.reload()),board());
}

/** Resolve the actual ship and any pending handoff before mounting controls or starting the clock. */
export function enterUniverse(session,glassLake,start) {
  const {store,voyage:v}=session;
  function launch() {
    const dialog=el('console');
    dialog.close();
    dialog.className='';
    delete dialog.dataset.panelName;
    el('content').replaceChildren();
    el('close').hidden=false;
    el('loading').hidden=false;
    start();
  }
  function recovery() {
    const body=entryPanel('Voyage unavailable');
    body.append(node('p',store.reason),button('Reload voyage',()=>location.reload()),board());
    if (glassLake) body.append(link('Universe helm','universe.html'));
    else if (store.invalid) newVoyage(body,null,bp=>{
      if (store.save(createVoyage(bp,'earth'),{replace:true})) launch();
      else reloadVoyage(store.reason);
    },recovery);
  }
  if (!v) return recovery();
  const active=continuation(v);
  const parked=shipyardIssue(v);
  if (parked) {
    const body=entryPanel('Shipyard flight');
    body.append(node('strong',v.flight.blueprint.name+' · Earth'),node('p',parked),
      node('p','Board after a spacewalk. In Shipyard, choose Universe to return or recover the ship with a tow.'),
      link('Continue in Shipyard',active.href),board());
    return;
  }
  function offer(title) {
    const body=entryPanel(title);
    body.append(node('strong',v.flight.blueprint.name+' · '+voyagePlace(v)),node('time',calendar(v.genesis.month)));
    return body;
  }
  function choices(body) {
    if (active) body.append(link((active.href?'Continue · ':'Mission board · ')+active.title,active.href ?? 'index.html#missions'));
    if (glassLake) body.append(link('Universe helm','universe.html'));
    if (!active || active.href) body.append(board());
  }
  function accept(body,label,run) {
    const go=button(label,()=>{
      if (!go.isConnected || go.disabled) return;
      go.disabled=true;
      try { run(); }
      catch (error) { reloadVoyage(error.message); }
    });
    go.className='primary';
    go.id='confirmHandoff';
    body.append(go);
    choices(body);
  }
  if (!glassLake) {
    if (!active) return launch();
    const body=offer('Universe helm');
    body.append(node('p','Park '+active.title+' to pilot the ship here. Your saved progress stays in this voyage.'));
    if (v.incident) body.append(node('p',arrivalIssue(v)));
    accept(body,'Park and take the helm',()=>{
      session.update(next=>{next.operations.active=null;});
      launch();
    });
    return;
  }
  document.title='Glass Lake · Mars';
  function blocked(reason) {
    const body=entryPanel('Glass Lake · Mars');
    body.append(node('p',reason));
    choices(body);
  }
  let trip;
  try { trip=planLake(session); }
  catch (error) { return blocked(error.message); }
  function begin(confirmed) {
    const next=trip.launch(confirmed);
    if (next.incident) return blocked(arrivalIssue(next));
    launch();
  }
  if (!trip.needsConfirmation) {
    try { begin(false); }
    catch (error) { reloadVoyage(error.message); }
    return;
  }
  const body=offer('Glass Lake · Mars');
  if (trip.plan.park) body.append(node('p','Park '+active.title+' and keep its progress.'));
  if (!trip.plan.local) body.append(node('h3','Crossing'),node('strong',trip.plan.label));
  if (trip.steps.length) body.append(node('h3','Establish a settlement'),...trip.steps.map(text=>node('p',text)));
  accept(body,trip.steps.length?'Settle Mars and visit Glass Lake':'Visit Glass Lake',()=>begin(true));
}
