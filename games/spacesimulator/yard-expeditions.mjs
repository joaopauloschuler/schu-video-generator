import { supportKW } from './campaign-route.mjs';
import { missionCode, missionKey } from './mission-keys.mjs';
import { EXPEDITIONS } from './yard-expedition.mjs';
import { expeditionCommands, expeditionLabels, expeditionPanel, expeditionPilot } from './yard-expedition-guidance.mjs';
import { createExpeditionView } from './yard-expedition-view.mjs';
import { button, el, node } from './yard-ui.mjs';

const two = t => String(Math.floor(t)).padStart(2,'0');

function gauge() {
  const box = node('div'), name = node('span'), reading = node('b'), target = node('small');
  box.append(name,reading,target);
  el('expeditionMetrics').append(box);
  return ([label,value,unit,hint,warning]) => {
    name.textContent = label;
    reading.textContent = value+(unit?' '+unit:'');
    reading.className = warning ? 'warn' : '';
    target.textContent = hint;
  };
}

function expeditionHud(s,mission,run,back) {
  const f = s.flight, deck = el('flightDeck'), pads = el('expeditionControls');
  deck.classList.add('expedition');
  s.view.renderer.domElement.setAttribute('aria-label',mission.name+' expedition');
  const assist = button('Auto-fly',() => {
    s.auto = !s.auto;
    s.pause(false);
  });
  assist.id = 'expeditionAuto';
  const menu = button('Missions',back);
  menu.id = 'expeditionBack';
  el('flightTools').prepend(assist,menu);
  el('flightState').hidden = true;
  el('flightRetry').hidden = false;
  el('flightTitle').textContent = mission.name+' · '+f.blueprint.name;
  const meters = [gauge(),gauge(),gauge(),gauge()];
  const hint = el('expeditionHint'), pause = el('flightPause');
  const tag = node('small',s.options.liveCourse.label+' · '+run.equipment);
  tag.id = 'expeditionEquipment';
  el('flightName').append(tag);
  let next = 0, lastStage;
  return function update(now) {
    if (now && now<next && lastStage===f.stage) return;
    lastStage = f.stage;
    next = (now??0)+80;
    const {title,message,metrics,warning} = expeditionPanel(f);
    el('flightLabel').textContent = title;
    el('flightTime').textContent = two(f.elapsed/60)+':'+two(f.elapsed%60);
    pause.textContent = s.paused ? 'Resume' : 'Pause';
    pause.classList.toggle('primary',s.paused && !s.locked);
    pause.disabled = s.locked;
    menu.classList.toggle('primary',s.locked);
    assist.hidden = s.locked;
    assist.title = assist.textContent = s.auto ? 'Manual' : 'Auto-fly';
    assist.setAttribute('aria-label',assist.title);
    assist.setAttribute('aria-pressed',!!s.auto);
    hint.textContent = (s.paused && !s.locked ? 'Resume to fly · ' : s.auto && !s.locked ? 'Auto-fly · ' : '')+message;
    hint.className = f.success ? 'ready' : f.result ? 'error' : warning ? 'warn' : '';
    metrics.forEach((metric,i) => meters[i](metric));
    const labels = expeditionLabels(f);
    pads.hidden = s.locked || !Object.keys(labels).length;
    for (const pad of pads.children) {
      const code = pad.dataset.command;
      pad.hidden = !labels[code];
      if (pad.hidden) continue;
      const physical = missionCode(f.stage,code);
      if (pad.dataset.action!==labels[code] || pad.dataset.hold!==physical) {
        const key = missionKey(f.stage,code);
        pad.dataset.hold = physical;
        pad.dataset.action = labels[code];
        pad.title = labels[code]+' ('+key+')';
        pad.replaceChildren(node('kbd',key),labels[code]);
      }
      pad.disabled = s.paused;
      pad.classList.toggle('firing',s.controls.active(physical));
    }
  };
}

function presentExpedition(deck,liveCourse,back,retry) {
  const run=liveCourse.course;
  const mission=EXPEDITIONS.find(m=>m.id===run.flight.destination);
  const f = run.flight;
  const commands = expeditionCommands(run);
  return deck.start(f,{
    title:mission.name, paused:true, commands, createView:createExpeditionView,
    liveCourse, locked:()=>liveCourse.failed,
    createHud:s => expeditionHud(s,mission,run,back),
    step(s,input) {
      if (input.right || input.up || input.forward || input.brake) s.auto = false;
      const stage = f.stage;
      s.input = s.auto ? expeditionPilot(f) : input;
      run.step(s.input,input.tap ? 0 : undefined);
      if (stage!==f.stage) s.controls.clear();
    },
    retry,
    exit() {
      el('flightDeck').classList.remove('expedition');
      el('expeditionMetrics').replaceChildren();
      for (const id of ['expeditionEquipment','expeditionBack','expeditionAuto']) el(id).remove();
    },
  });
}

export function installExpeditions(trials) {
  trials.addGroup('Expeditions','Use Auto-fly on any leg. Proxima departs from Earth. Bring settlers and a landing kit from Mars or establish a colony on Proxima b.',
    EXPEDITIONS.flatMap(({id,name,objective,ship,starter,briefing}) => [
      {id:id+'-ship',mission:id,name,objective,detail:'Your ship',present:presentExpedition},
      {id,mission:id,name,objective,detail:'Your draft',draft:true,present:presentExpedition},
      {id:id+'-starter',mission:id,name:name+' · '+ship,detail:'Borrow · '+supportKW(id)+' kW',
        objective:briefing,loaner:starter,present:presentExpedition},
    ]));
}
