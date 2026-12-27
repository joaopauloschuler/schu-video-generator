import { button,node } from './yard-ui.mjs';
import { ANCHOR } from './universe-ports.mjs';
import { TRAVEL,TERMINAL,atElevator,elevatorPose,stepElevator } from './universe-elevator.mjs';

function write(tag,text) {
  if (tag.textContent===text) return;
  tag.textContent=text;
  if (tag.tagName==='BUTTON') {
    tag.title=text;
    tag.setAttribute('aria-label',text);
  }
}

export function elevatorEntry(app,world) {
  if (app.mode==='surface' && app.city.pose.view==='elevator') {
    return button('Return to elevator',app.close,'undo');
  }
  return button('Ride elevator',()=>app.open('surface',{world,elevator:true}),'up');
}

export function elevatorControls(app,visit,hud,tools,foot,hint,focus,setView,doors) {
  const reduce=matchMedia('(prefers-reduced-motion: reduce)');
  const start=button('Ride elevator',()=>setView('elevator'),'up','Ride the space elevator');
  start.dataset.cityView='elevator';
  const watch=button('',watchPort);
  watch.id='watchPort';
  tools.append(start,watch);
  const info=node('div','','elevatorInfo'),name=node('div','','overline'),status=node('strong'),detail=node('span');
  status.setAttribute('role','status');
  info.append(name,status,detail);
  hud.querySelector('.cityHead').prepend(info);
  const look=node('select');
  look.id='elevatorLook';
  look.setAttribute('aria-label','Elevator window');
  for (const [id,title] of [['auto','Track ride'],['planet','Planet'],['port','Spin ring']]) look.add(new Option(title,id));
  look.onchange=()=>{
    Object.assign(visit.pose,{look:look.value,yaw:0,pitch:0,zoom:1});
    look.blur();
  };
  tools.append(look);
  const row=node('div','','elevatorActions');
  function action(id,title,run) {
    const b=button(title,()=>{
      if (app.blocked || app.mode!=='surface' || visit.pose.view!=='elevator' || b.hidden) return;
      run(visit.pose);
      if (app.mode==='surface' && !app.blocked) update();
    });
    b.id='elevator'+id;
    row.append(b);
    return b;
  }
  const hold=action('Hold','Hold',c=>{c.held=!c.held;});
  const skip=action('Skip','Skip ride',c=>{
    c.held=false;
    stepElevator(c,TRAVEL);
  });
  const works=action('Works','Port works',()=>app.open('port',{world:visit.plan.world}));
  const ride=action('Ride','Descend',c=>{
    if (!c.direction) Object.assign(c,{look:'auto',yaw:0,pitch:0,zoom:1});
    c.held=false;
    c.direction=c.direction<0?1:-1;
    if (reduce.matches) stepElevator(c,TRAVEL);
  });
  const board=action('Board','Board ship',()=>{
    visit.leave();
    app.aboard.enter();
  });
  board.className='primary';
  foot.append(row);
  const interact=visit.interact;
  visit.interact=()=>{
    if (visit.pose.view!=='elevator') interact();
    else if (visit.pose.direction) hold.click();
    else board.click();
  };
  function watchPort() {
    if (app.blocked) return;
    setView('skyline');
    Object.assign(visit.pose,{yaw:.76,pitch:.186,zoom:.5});
    focus.value='port';
  }
  function terminal() {
    setView('street');
    Object.assign(visit.pose,{x:-22.93,z:TERMINAL.z,yaw:-Math.PI/2,pitch:.22});
    focus.value='elevator';
    doors.update();
  }
  function refresh(port) {
    const {core,elevator}=port;
    start.hidden=!elevator?.online;
    watch.hidden=!core || !!elevator?.online;
    if (!core) return;
    focus.add(new Option('Watch orbital works','port'));
    if (elevator?.online) focus.add(new Option('West gate · Elevator','elevator'));
    const project=elevator??core;
    write(watch,project.online?'Watch port':(elevator?'Elevator':'Ring')+' · '+Math.floor(project.progress*100)+'%');
  }
  function update() {
    const c=visit.pose;
    if (visit.plan?.report.port.elevator?.online) {
      const atGate=atElevator(c,visit.plan);
      if (start.hidden!==atGate) start.hidden=atGate;
    }
    if (c.view!=='elevator') return;
    if (!c.direction && !c.seconds) return terminal();
    const {port}=visit.plan.report;
    const docked=!c.direction;
    hold.hidden=skip.hidden=docked;
    works.hidden=board.hidden=!docked;
    write(ride,c.direction<0?'Ascend':'Descend');
    write(hold,c.held?'Resume':'Hold');
    if (look.value!==c.look) look.value=c.look;
    write(name,app.v.genesis.colonies[visit.plan.world].name+' · Anchor '+(port.elevator.slot-ANCHOR+1));
    write(status,docked?'Orbital berth':c.held?'Holding':c.direction<0?'Descending':'Ascending');
    write(detail,docked?app.v.flight.blueprint.name.split(' • ')[0]:
      Math.ceil(c.direction>0?TRAVEL-c.seconds:c.seconds)+' s to '+(c.direction>0?'port':'city'));
    write(hint,'Drag or use arrows to look · E to '+(docked?'board ship':c.held?'resume':'hold')+' · F to hide controls');
  }
  return {refresh,update,terminal,watchPort,pose:()=>elevatorPose(visit.plan,reduce.matches)};
}
