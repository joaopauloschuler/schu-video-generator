import { supportKW } from './campaign-route.mjs';
import { missionFlight } from './missions.mjs';
import { voyagePlace } from './universe-voyage.mjs';
import { COURSES } from './yard-course.mjs';
import { starter } from './yard-blueprint.mjs';
import { soaringPanel } from './yard-soaring-panel.mjs';
import { courseView, soaringView } from './yard-course-view.mjs';
import { coursePanel } from './yard-course-panel.mjs';
import { prepareTrial } from './yard-mission.mjs';
import { ask } from './yard-shelf.mjs';
import { button, el, node } from './yard-ui.mjs';

function presentCourse(deck,liveCourse,back,retry) {
  const {course,label}=liveCourse;
  const {flight,mission} = course;
  const soaring=!mission;
  let scenery, panel, next = 0, ended = false;
  function refresh(s) {
    if (flight.result && !ended) {
      ended = true;
      s.cut();
      s.showContext();
      s.pause();
    }
    panel.update();
    next = flight.elapsed+.08;
  }
  return deck.start(flight,{
    title:(mission?.name ?? 'Silent Flight')+' · '+flight.blueprint.name,
    label,liveCourse,locked:()=>liveCourse.failed,
    context:soaring ? 'Lesson' : 'Course', view:soaring ? 'chase' : 'formation', paused:!soaring,
    start(s) {
      s.scenery = scenery = (soaring ? soaringView : courseView)(s.view,course);
      panel = (soaring ? soaringPanel : coursePanel)(s,course,back);
    },
    step(s,input) { panel.step(input); },
    action(s) { course.sample?.(); refresh(s); },
    frame(s) {
      scenery.update();
      if (flight.elapsed>=next || flight.result && !ended || s.paused!==s.wasPaused) refresh(s);
      s.wasPaused = s.paused;
    },
    exit(s) {
      scenery?.dispose();
      panel?.dispose?.();
      s.panel.classList.remove('course-panel');
    },
    retry,
  });
}

/** Route menu choices, board links and retries through the same paid launch. */
export function installTrials(yard,deck) {
  const modal=el('trialDialog'), status=el('trialStatus'), {session}=yard;
  const choices=new Map();
  function open(message='') {
    const v=session.voyage;
    const ship=v ? v.flight.blueprint.name+' · '+voyagePlace(v) : '';
    el('trialDraft').textContent=ship+' · Draft · '+yard.bp.name+' · '+yard.options.mode;
    status.textContent=message || session.store.issue() || '';
    const active=v?.operations.active;
    let selected;
    for (const [id,{item,launch,record}] of choices) {
      const key='yard-'+item.mission;
      const progress=v?.operations.progress[key],best=v?.kestrel?.[id];
      record.hidden=!progress && !best;
      record.textContent=[progress && progress.completed+' / '+progress.attempts+' complete',
        best && 'Best '+best.toFixed(2)+' s'].filter(Boolean).join(' · ');
      const selectedTrial=active?.kind==='trial' && active.id===key &&
        active.stage===(item.loaner ?? (item.draft?'Draft':'Voyage'));
      if (selectedTrial || active?.kind==='kestrel' && active.id===id) selected=launch;
    }
    modal.showModal();
    selected?.focus();
  }

  async function fly(item,board=false) {
    if (deck.active) return;
    try {
      const plan=prepareTrial(session,item.mission,{
        draft:item.draft ? yard.bp : null,loaner:item.loaner,mode:yard.options.mode,
      });
      if (plan.message && !await ask('Change flight?',plan.message,'Fly')) return open();
      const run=plan.launch(true);
      function leave() {
        deck.exit();
        if (run.failed) return open(session.store.issue() || 'Could not save this flight. Reload to resume.');
        if (board) return location.assign('index.html#missions');
        open();
      }
      function retry() {
        if (run.failed || deck.active?.options.liveCourse!==run) return;
        deck.exit();
        if (!run.failed) return fly(item,board);
      }
      const s=(item.present ?? presentCourse)(deck,run,leave,retry);
      s.lastCourseSave=0;
      s.notice(run.notice+' Select Auto-fly for guidance.',false,8000);
    } catch (error) { open(error.message); }
    finally { yard.refreshVoyage?.(); }
  }

  function addGroup(name,description,items) {
    const group = node('section');
    const list = node('div','','trial-list');
    for (const item of items) {
      const launch = button(item.name,() => {
        modal.close();
        return fly(item);
      });
      launch.dataset.trial = item.id;
      if (item.detail) launch.append(node('span',item.detail));
      launch.setAttribute('aria-label',[item.name,item.detail,item.objective].filter(Boolean).join(' · '));
      const record=node('small','','ready');
      choices.set(item.id,{item,launch,record});
      launch.append(node('small',item.objective),record);
      list.append(launch);
    }
    group.append(node('h3',name),node('p',description),list);
    el('trialGroups').append(group);
  }
  const action = button('Missions',()=>open(),'focus','Shipyard missions');
  action.id = 'yardMissions';
  action.setAttribute('aria-haspopup','dialog');
  el('fleet').after(action);
  addGroup('Silent Flight · Runway 36','Rise, hover, then glide through two rings and land between the amber lines. Auto-fly can show you how.',[
    {id:'silent-flight-ship',mission:'silent-flight',name:'Your ship',objective:'Requires a sailplane with field lift'},
    {id:'silent-flight',mission:'silent-flight',draft:true,name:'Your draft',objective:'Requires a sailplane with field lift'},
    ...['albatross','dragonfly','condor'].map(loaner=>{
      const [name,objective]=starter(loaner).name.split(' • ');
      return {id:'silent-flight-'+loaner,mission:'silent-flight',loaner,name,objective,detail:'Borrow · '+supportKW('silent-flight')+' kW'};
    }),
  ]);
  addGroup('Kestrel · Earth orbit','Fly your voyage ship with a working outward port and RCS. Fuel use and damage persist on retry.',
    COURSES.map(mission => ({
      id:mission.id,mission:mission.id,name:mission.name,objective:mission.objective,
      detail:missionFlight(mission).range+' m',
    })));
  function dock(id) {
    if (!COURSES.some(course=>course.id===id)) return open('Choose a Kestrel approach.');
    return fly(choices.get(id).item,true);
  }
  return {open,addGroup,dock};
}
