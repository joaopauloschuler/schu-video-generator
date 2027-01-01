import { planVisit } from './mars-explorer-visit.mjs';
import { createVoyageSession, voyagePlace } from './universe-voyage.mjs';
import { continuation } from './voyage-board.mjs';
import { button, el, node } from './yard-ui.mjs';
import { starter } from './yard-blueprint.mjs';
import { createLibrary } from './yard-library.mjs';

const session = createVoyageSession();
const dialog = el('visit');
const link = (text,href) => Object.assign(node('a',text),{href});
export let visit;

function panel(title) {
  dialog.replaceChildren(node('small','Planet Explorer'),node('h2',title));
  dialog.oncancel = e => e.preventDefault();
  if (!dialog.open) dialog.showModal();
}

function exits() {
  const active = continuation(session.voyage);
  if (active?.href) dialog.append(link('Continue · '+active.title,active.href));
  dialog.append(link('Universe helm','universe.html'),link('Mission board','index.html#missions'));
}

function stop(reason) {
  if (visit) visit.stopped = true;
  panel('Voyage paused');
  dialog.append(node('p',reason),button('Reload voyage',() => location.reload()));
  exits();
}

function check() {
  const issue = session.store.issue();
  if (issue) stop(issue);
  return !issue && !visit?.stopped;
}

function chooseShip() {
  const library = createLibrary();
  const ships = [session.voyage.flight.blueprint,starter('carrier'),...library.list];
  if (library.draft) ships.push(library.draft);
  const label = node('label','Ship'), picker = node('select');
  for (const ship of ships) picker.add(new Option(ship.name));
  label.append(picker);
  dialog.append(label);
  return () => ships[picker.selectedIndex];
}

/** Delay terrain, controls and autosaves until the requested visit has a valid ship. */
export async function enterExplorer(start) {
  window.addEventListener('pageshow',check);
  window.addEventListener('storage',check);
  const url = new URL(location.href);
  let offer;
  try { offer = planVisit(session,url); }
  catch (error) { return stop(error.message); }
  const {base,plan,fresh,pad} = offer;
  const title = base.name+(base.systemSeed == null ? '' : ' · '+base.systemSeed);
  let selected;
  async function enter(confirmed) {
    if (visit || !check()) return;
    try {
      visit = offer.open(confirmed,selected?.(),stop);
      dialog.close();
      url.searchParams.set('world',base.id);
      for (const key of ['lat','lon','orbit','from','ship','expedition']) url.searchParams.delete(key);
      url.hash = '';
      history.replaceState(null,'',url);
      await start(visit);
    } catch (error) { stop(error.message); }
  }
  if (!fresh && !plan.needsConfirmation) return enter(false);
  panel(title);
  if (fresh) {
    dialog.append(node('p','Start your voyage in '+base.name+' orbit. Missions, Shipyard and Explorer will share this ship.'));
    selected = chooseShip();
  } else {
    const v = session.voyage;
    const berth = pad ? pad.town.site.name+' spaceport' : voyagePlace(v);
    dialog.append(node('p',v.flight.blueprint.name+' · '+berth));
    if (plan.park) {
      const activity = plan.park.kind === 'explorer' ? 'the current expedition' : continuation(v).title;
      dialog.append(node('p','Park '+activity+' and keep its saved progress.'));
    }
    if (!plan.local) dialog.append(node('strong',plan.label));
  }
  const go = button(fresh ? 'Start voyage here' : plan.local ? 'Explore '+title : 'Fly to '+title,() => enter(true));
  go.id = 'confirmHandoff';
  go.className = 'primary';
  dialog.append(go);
  exits();
}
