import { button,node } from './yard-ui.mjs';
import { CONCOURSE, doorway } from './universe-city-life.mjs';
import { atElevator } from './universe-elevator.mjs';
import { garage,range } from './universe-surface.mjs';
import { colonyReport } from './universe-genesis.mjs';

function cafe(app,body) {
  const {genesis:g,here}=app.v;
  const r=colonyReport(g,here);
  const local=g.colonies[here];
  body.append(node('h3',local.name+' · Kitchen shift'),
    node('p','Over a hot drink, the grower shows you this month’s harvest. The settlement produces '+r.output.food+
      ' food per month. Every unit feeds twelve residents.'),
    node('strong','How much food do we need for all '+r.population+' residents this month?'));
  const result=node('p');
  result.setAttribute('role','status');
  const answers=node('div','','cityQuiz');
  const choices=[r.need,r.need+1,Math.max(0,r.need-1)];
  const count=(g.month+r.population)%3;
  for (let i=0;i<3;i++) {
    const n=choices[(i+count)%3];
    answers.append(button(n+(n===1?' unit':' units'),()=>{
      if (n!==r.need) {
        result.textContent=n<r.need?'Some tables would go hungry. Try again.':'That leaves extra portions. Try a smaller order.';
        return;
      }
      const surplus=r.output.food-r.need;
      const note=surplus<0?'We need '+(-surplus)+' more per month. Build hydroponics or send food.':
        surplus?'We can spare '+surplus+' per month for storage or export.':'Our harvest just covers demand.';
      result.textContent='Exactly. '+note+' The depot holds '+local.stock.food+' food now.';
      answers.replaceChildren(button('Check supplies',()=>app.open('genesis',{world:here}),'box'));
    }));
  }
  body.append(answers,result);
}

export function cityDoors(app,visit,focus,setView) {
  app.panel('cafe','Orbit café',body=>cafe(app,body));
  const row=node('div','','cityDoors');
  const lift=button('Lift to street',()=>{
    if (app.blocked) return;
    setView('street');
    Object.assign(visit.pose,{x:10.34,z:22.97,yaw:.89,pitch:.025,
      lift:matchMedia('(prefers-reduced-motion: reduce)').matches?0:2.7});
    focus.value='';
    update();
  },'down','Lift to street (E)');
  lift.id='cityLift';
  const exit=button('Step outside',()=>{
    if (app.blocked) return;
    const place=CONCOURSE.find(d=>d.id===visit.pose.room);
    if (place) face(place);
  },'undo');
  exit.id='cityExit';
  const atGate=c=>c.view==='street'&&!c.lift&&!c.room&&range(c,garage(visit.plan))<8;
  const action=button('',()=>{
    if (app.blocked) return;
    const c=visit.pose,place=doorway(c);
    if (atElevator(c,visit.plan)) setView('elevator');
    else if (atGate(c)) setView('rover');
    else if (place) {
      Object.assign(c,{room:place.id,x:place.x,z:14.89,yaw:0,pitch:place.id==='hangar'?.136:0});
      focus.value=place.id;
      app.controls.clear();
      update();
    } else if (c.room==='lab') app.open('journal');
    else if (c.room==='cafe') app.open('cafe');
    else if (c.room==='hangar') visit.board();
  });
  action.id='cityAction';
  action.className=lift.className='primary';
  row.append(lift,action,exit);
  function face(place) {
    setView('street');
    Object.assign(visit.pose,{x:place.x,z:22.97,yaw:0,pitch:.123});
    focus.value=place.id;
    update();
  }
  function update() {
    const c=visit.pose,d=doorway(c);
    const text=atElevator(c,visit.plan)?'Ride elevator':atGate(c)?'Drive rover':d?'Enter '+d.title:c.room==='lab'?'Study sightings':c.room==='cafe'?'Join the grower':
      c.room==='hangar'?'Board ship':'';
    if (text!==action.textContent) {
      action.textContent=text;
      action.title=text+' (E)';
      action.setAttribute('aria-label',action.title);
    }
    lift.hidden=c.view!=='deck';
    exit.hidden=!c.room;
    action.hidden=!text;
    row.hidden=lift.hidden && action.hidden && exit.hidden;
    if (focus.value==='elevator' && !atElevator(c,visit.plan)) focus.value='';
    if (!c.room && focus.value && CONCOURSE.some(p=>p.id===focus.value) && d?.id!==focus.value) focus.value='';
  }
  visit.interact=()=>{
    update();
    if (!lift.hidden) lift.click();
    else if (!action.hidden) action.click();
  };
  return {row,update,face};
}
