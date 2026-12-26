import { missionFlight } from './missions.mjs';
import { COURSES, startCourse } from './yard-course.mjs';
import { courseView } from './yard-course-view.mjs';
import { coursePanel } from './yard-course-panel.mjs';
import { button, el, node } from './yard-ui.mjs';

function flyCourse(deck,bp,id,options,open) {
  const course = startCourse(bp,id,options);
  const {flight,mission} = course;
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
    title:mission.name, label:'Trial', context:'Course', view:'formation', paused:true,
    start(s) {
      s.scenery = scenery = courseView(s.view,course);
      panel = coursePanel(s,course,() => { deck.exit(); open(); });
    },
    step(s,input) { panel.step(input); },
    action(s) { course.sample(); refresh(s); },
    frame(s) {
      scenery.update();
      if (flight.elapsed>=next || flight.result && !ended || s.paused!==s.wasPaused) refresh(s);
      s.wasPaused = s.paused;
    },
    exit(s) {
      scenery?.dispose();
      s.panel.classList.remove('course-panel');
    },
    retry() { deck.exit(); flyCourse(deck,bp,id,options,open); },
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
  addGroup('Kestrel · Earth orbit','Fit an outward docking port and RCS clusters. Try the orbital tug for a guided start.',
    COURSES.map(mission => ({
      id:mission.id, name:mission.name, objective:mission.objective,
      detail:missionFlight(mission).range+' m',
      launch:(yard,deck,open) => flyCourse(deck,yard.bp,mission.id,yard.options,open),
    })));
  return {open,addGroup};
}
