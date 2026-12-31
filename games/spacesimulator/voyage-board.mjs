import { destination } from '../../src/vidgen/data/web/modules/planet-worlds.js';
import { element } from './board.mjs';
import { MISSIONS, medal } from './missions.mjs';
import { COURSES } from './yard-course.mjs';
import { createVoyageStore, explorerURL, helmIssue, voyageCourse, voyagePlace } from './universe-voyage.mjs';

const link=(title,href)=>Object.assign(element('a',title),{href});

function docking(board,store) {
  const v=store.voyage;
  let course;
  try { ({course}=voyageCourse(store,COURSES[0].id)); }
  catch (error) {
    board.append(element('p','Kestrel · '+error.message));
    return;
  }
  const damage=Object.values(v.flight.health).filter(h=>h<1).length;
  const status=element('p','Kestrel · '+course.info.mono.toFixed(1)+' kg RCS fuel · '+
    (damage ? damage+' damaged' : 'Hull intact')+'. Fly your ship. Fuel use and damage persist on exit and retry.');
  const routes=element('div','','voyage-courses');
  for (const {id,name,objective} of COURSES) {
    const route=link(name,'shipyard.html#kestrel='+id);
    route.title=objective;
    if (v.kestrel?.[id]) route.append(element('span','Best '+v.kestrel[id].toFixed(2)+' s'));
    route.onclick=event=>{
      if (!store.save(v)) {
        event.preventDefault();
        status.textContent=store.reason;
      }
    };
    routes.append(route);
  }
  board.append(status,routes);
}

function localChallenges(row,here,{log,decks,fly,select}) {
  const singles={earth:['runway','return','rescue','mountain'],moon:['lunar'],saturn:['saturn'],jupiter:['jupiter']};
  const campaign={moon:'odyssey',mars:'mars',europa:'europa',titan:'titan',proxima:'proxima'}[here];
  for (const id of singles[here] ?? []) {
    const mission=MISSIONS.find(item=>item.id===id);
    const best=log.best(mission);
    const action=element('button',mission.name+(best===null?'':' · '+medal(mission,best)));
    action.onclick=()=>fly(mission);
    row.append(action);
  }
  if (campaign) {
    const deck=decks[campaign];
    const action=element('button',deck.title+' · '+deck.trip.status);
    action.onclick=()=>select(campaign);
    row.append(action);
  }
}

/** Refresh from the same save on every visit, including browser Back. */
export function voyageBoard(mode,actions) {
  const board=document.getElementById('boardVoyage');
  const store=createVoyageStore(), v=store.voyage;
  const row=element('div','','voyage-links');
  board.replaceChildren(row);
  document.getElementById('universeLabel').textContent=v?'Continue voyage':'Universe';
  const explorer=document.getElementById('marsExplorerLink');
  const world=v && !helmIssue(v,v.here) && destination(v.here);
  explorer.textContent=world?'Explore '+world.name:'Planet Explorer';
  explorer.href=world?explorerURL(world):'mars-explorer.html';
  explorer.title=world?'Planet Explorer · '+world.name:'Choose a world, land and explore by rover';
  if (v) {
    row.append(element('strong',v.flight.blueprint.name+' · '+voyagePlace(v)));
  } else row.append(element('strong',store.reason || 'Start a voyage in Universe or fly your Shipyard draft from Earth.'));
  row.append(link('World roads · Earth','mars-explorer.html?world=earth&motorway=world'));
  if (!v) return;
  const single=mode==='singleMissions';
  if (single) {
    if (v.here==='earth' && !v.transit) docking(board,store);
    else board.append(element('p','Fly your ship on six Kestrel approaches from Earth orbit.'));
  }
  const loans=element('div','','voyage-links loans');
  loans.append(element('span','Loan craft · Challenges and campaigns leave your voyage in place.'));
  if (single && !v.transit) localChallenges(loans,v.here,actions);
  board.append(loans);
}
