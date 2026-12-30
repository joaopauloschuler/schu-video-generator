import { button,node } from './yard-ui.mjs';
import { forestControls } from './universe-forest-controls.mjs';
import { calendar } from './universe-bearing.mjs';
import { STOPS,garage,range } from './universe-surface.mjs';
import { BOARD_RANGE,bearing,checkGround,guideRover,switchSeat } from './universe-rover.mjs';

function write(el,text) {
  if (el.textContent!==text) el.textContent=text;
}
function label(el,text,help=text) {
  if (el.textContent===text) return;
  write(el,text);
  el.title=help;
  el.setAttribute('aria-label',help);
}

export function roverControls(app,visit,hud,tools,foot,hint,setView) {
  const stop=node('select');
  stop.id='roverStop';
  stop.setAttribute('aria-label','Trail destination');
  for (const [id,s] of Object.entries(STOPS)) stop.add(new Option(s.name,id));
  stop.onchange=()=>{
    const c=visit.pose;
    delete c.watch;
    c.stop=stop.value;
    c.message='';
    if (c.route.length) guideRover(c);
    stop.blur();
  };
  const readout=node('div','','tripInfo');
  const date=node('div','','overline'),speed=node('strong'),weather=node('span'),notice=node('span');
  readout.append(date,speed,weather,notice);
  hud.querySelector('.cityHead').prepend(readout);
  const row=node('div','','tripActions');
  const guide=button('Guide',()=>{
    if (app.blocked) return;
    const c=visit.pose;
    if (c.route.length) c.route=[];
    else guideRover(c);
    update();
  },null,'Drive to the selected destination');
  guide.className='primary';
  guide.id='roverGuide';
  const seat=button('',()=>{
    if (app.blocked) return;
    switchSeat(visit.pose,visit.view.field,visit.plan);
    app.clear();
    app.save();
    update();
  });
  seat.id='roverExit';
  row.append(guide,seat);
  const home=button('City',()=>{
    if (app.blocked) return;
    setView('street');
    const dock=garage(visit.plan);
    Object.assign(visit.pose,{x:dock.x,z:dock.z+6,yaw:0,pitch:-.1});
  },'undo','Return to the north gate');
  home.id='roverHome';
  home.hidden=app.glassLake;
  const month=button('+1 mo',()=>{
    if (!app.blocked) app.act('genesis',{command:{op:'advance',months:1}});
  },null,'Change seasons by advancing all settlements one month');
  month.id='roverMonth';
  const time=node('div','','tripTime cityGroup');
  time.append(month,home);
  foot.append(time);
  tools.append(stop,row);
  const forest=forestControls(app,visit,tools,readout);
  const doors=visit.interact;
  visit.interact=()=>{
    if (visit.pose.stop) { update(); seat.click(); }
    else doors();
  };
  function refresh() {
    if (visit.pose.stop) checkGround(visit.pose,visit.view.field,visit.plan);
  }
  function update() {
    const c=visit.pose;
    if (hud.hasAttribute('data-trip')!==!!c.stop) hud.toggleAttribute('data-trip',!!c.stop);
    forest.update();
    if (!c.stop) return;
    const {field}=visit.view;
    const h=field.height(c.x,c.z);
    const air=field.air(c.x,h,c.z);
    const walking=!!c.parked,auto=c.route.length>0;
    const to=walking?c.parked:STOPS[c.stop];
    const distance=range(c,to);
    const angle=c.yaw+(walking?0:c.orbit)-bearing(c,to);
    const arrow='↑↗→↘↓↙←↖'[(Math.round(angle*4/Math.PI)%8+8)%8];
    if (hud.dataset.view!==c.view) hud.dataset.view=c.view;
    if (stop.value!==c.stop) stop.value=c.stop;
    stop.hidden=guide.hidden=walking;
    seat.disabled=walking && distance>BOARD_RANGE;
    label(seat,walking?'Board':'Get out',walking?'Board the rover within 5 m (E)':'Park and explore on foot (E)');
    label(guide,auto?'Stop guide':'Guide',auto?'Stop automatic driving':'Drive to the selected destination');
    write(date,calendar(visit.plan.month)+' · '+air.season);
    write(speed,walking?'On foot':Math.round(Math.abs(c.speed)*3.6)+' km/h');
    write(weather,air.weather+' · '+Math.round(air.temperatureK-273.15)+' °C · '+(field.wet(c.x,c.z)?'Low grip':field.frozen?'Lake frozen':'Lake open'));
    write(notice,c.message || (arrow+' '+Math.round(distance)+' m'+(walking?' to rover':auto?' · Guiding':'')));
    write(hint,c.watch?'Next (N) · Photo (C) · Move or drag to leave close view':walking?'WASD to walk · Drag to look · E to board':'W / S drive and brake · A / D steer · Drag to look · E to park');
  }
  function grove() {
    setView('rover');
    visit.pose.stop='grove';
    guideRover(visit.pose);
    update();
  }
  return {refresh,update,grove,detach:forest.detach};
}
