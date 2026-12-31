import { missionFlight } from './missions.mjs';
import { COURSES, startCourse } from './yard-course.mjs';
import { starter } from './yard-blueprint.mjs';
import { startSoaring } from './yard-soaring.mjs';
import { soaringPanel } from './yard-soaring-panel.mjs';
import { courseView, soaringView } from './yard-course-view.mjs';
import { coursePanel } from './yard-course-panel.mjs';
import { button, el, node } from './yard-ui.mjs';

function flyCourse(deck,bp,id,options,open) {
  const soaring = id==='silent-flight';
  const course = soaring ? startSoaring(bp,options) : startCourse(bp,id,options);
  return presentCourse(deck,course,open,()=>flyCourse(deck,bp,id,options,open),soaring);
}

function presentCourse(deck,course,open,retry,soaring=false,liveCourse) {
  const {flight,mission} = course;
  const name=flight.blueprint.name;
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
    title:soaring ? 'Silent Flight · '+name : mission.name+(liveCourse?' · '+name:''),
    label:liveCourse?'Voyage':'Trial',liveCourse,locked:()=>liveCourse?.failed,
    context:soaring ? 'Lesson' : 'Course', view:soaring ? 'chase' : 'formation', paused:!soaring,
    start(s) {
      s.scenery = scenery = (soaring ? soaringView : courseView)(s.view,course);
      panel = (soaring ? soaringPanel : coursePanel)(s,course,() => { deck.exit(); open(); });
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
    retry() { deck.exit(); retry(); },
  });
}

/** Register groups of isolated trials. Each launch callback receives the current editor, deck and menu. */
export function installTrials(yard,deck) {
  const modal = el('trialDialog'), status = el('trialStatus');
  function open() {
    el('trialDraft').textContent = yard.bp.name+' · '+yard.options.mode;
    status.textContent = '';
    modal.showModal();
  }
  function addGroup(name,description,items) {
    const group = node('section');
    const list = node('div','','trial-list');
    for (const item of items) {
      const launch = button(item.name,() => {
        modal.close();
        try { item.launch(yard,deck,open); }
        catch (error) {
          open();
          status.textContent = error.message;
        }
      });
      launch.dataset.trial = item.id;
      if (item.detail) launch.append(node('span',item.detail));
      launch.append(node('small',item.objective));
      list.append(launch);
    }
    group.append(node('h3',name),node('p',description),list);
    el('trialGroups').append(group);
  }
  const action = button('Missions',open,'focus','Mission trials');
  action.id = 'yardMissions';
  action.setAttribute('aria-haspopup','dialog');
  el('fleet').after(action);
  addGroup('Silent Flight · Runway 36','Rise, hover, then glide through two rings and land between the amber lines. Auto-fly can show you how.',
    [null,'albatross','dragonfly','condor'].map(key => {
      const loaner = key && starter(key);
      const [name,shape] = loaner ? loaner.name.split(' • ') : ['Your draft','Requires a sailplane with field lift'];
      return {
        id:key ? 'silent-flight-'+key : 'silent-flight',name,objective:shape,detail:key ? 'Borrow' : '',
        launch:(yard,deck,open) => flyCourse(deck,loaner ?? yard.bp,'silent-flight',yard.options,open),
      };
    }));
  addGroup('Kestrel · Earth orbit','Fit an outward docking port and RCS clusters. Try the orbital tug for a guided start.',
    COURSES.map(mission => ({
      id:mission.id, name:mission.name, objective:mission.objective,
      detail:missionFlight(mission).range+' m',
      launch:(yard,deck,open) => flyCourse(deck,yard.bp,mission.id,yard.options,open),
    })));
  function flyVoyage(run,back,retry) {
    return presentCourse(deck,run.course,back,retry,false,run);
  }
  return {open,addGroup,flyVoyage};
}
