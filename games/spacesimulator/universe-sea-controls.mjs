import { button,node } from './yard-ui.mjs';
import { checkGround } from './universe-rover.mjs';
import { forestStudy } from './universe-forest.mjs';
import { discovery,evolution,PIGMENTS } from './universe-journal.mjs';
import { canDive,distanceToGate,divePose,guideDive,inReach,seaHabitat,sendLight } from './universe-sea.mjs';
import { seaView } from './universe-sea-view.mjs';

function write(tag,text) {
  if (tag.textContent===text) return;
  tag.textContent=text;
  if (tag.tagName==='BUTTON') {
    tag.title=text;
    tag.setAttribute('aria-label',text);
  }
}

export function seaControls(app,visit,hud,tools,foot,hint,setView) {
  let view,unmount;
  const dive=button('Dive',()=>{
    if (!app.blocked && canDive(visit.pose)) setView('sea');
  },'down','Launch the submersible (B)');
  dive.className='primary';
  dive.id='seaDive';
  hud.querySelector('.tripInfo').append(dive);
  const title=node('div','','overline'),goal=node('strong'),depth=node('span'),status=node('span');
  const info=node('div','','seaInfo'),actions=node('div','','seaActions');
  info.append(title,goal,depth,status);
  hud.querySelector('.cityHead').prepend(info);
  const back=button('Shore',()=>{
    if (!app.blocked) setView('shore');
  },'up','Return to shore (B)');
  back.id='seaReturn';
  const guide=button('Guide',()=>{
    if (!app.blocked) guideDive(visit.pose);
  });
  guide.id='seaGuide';
  function nearby() {
    const c=visit.pose;
    return view.frame.subjects.filter(s=>{
      const d=s.position.distanceTo(c);
      return d<s.reach-1 && d>s.radius*1.15;
    });
  }
  const next=button('Wildlife',()=>{
    if (app.blocked || !view) return;
    const c=visit.pose,list=nearby();
    c.watch=list[list.indexOf(c.watch)+1];
    if (c.watch) c.guide=false;
    update();
  });
  next.id='seaNext';
  actions.append(back,guide,next);
  tools.append(actions);

  const dialog=node('div','','seaDialog'),prompt=node('strong'),row=node('div','','seaReply');
  prompt.setAttribute('role','status');
  dialog.append(prompt,row);
  foot.append(dialog);
  function send(pulses) {
    const c=visit.pose;
    if (app.blocked || c.view!=='sea' || !inReach(c)) return;
    delete c.watch;
    const result=sendLight(c,pulses);
    if (result==='greet' && app.act('greeting',{dive:c,pulses})) c.litAt=c.seconds;
    visit.recorder?.sample();
    update();
  }
  for (let i=1;i<=5;i++) {
    const b=button(String(i),()=>send(i),null,'Send '+i+(i===1?' flash':' flashes'));
    b.dataset.pulses=i;
    row.append(b);
  }
  document.addEventListener('keydown',e=>{
    if (app.mode!=='surface' || app.blocked || e.repeat || e.defaultPrevented || e.altKey || e.metaKey ||
        e.ctrlKey || e.isComposing || e.target.closest('input,textarea,select,[contenteditable],dialog')) return;
    const active=visit.pose.view==='sea';
    if (e.code==='KeyB') (active?back:dive).click();
    if (!active) return;
    if (e.code==='KeyG') guide.click();
    if (e.code==='KeyN') next.click();
    if (/^Digit[1-5]$/.test(e.code)) send(Number(e.code.at(-1)));
  });
  function habitat() {
    return seaHabitat(visit.plan,visit.view.field,visit.view.forest.response);
  }
  function enter() {
    const shore=visit.pose;
    return divePose(shore,habitat(),app.v.greetings[visit.plan.world]);
  }
  function detach() {
    unmount?.();
    unmount=null;
    view?.dispose();
    view=null;
    hud.removeAttribute('data-lit');
  }
  function refresh() {
    const c=visit.pose;
    if (c.view!=='sea') return;
    detach();
    delete c.watch;
    checkGround(c.shore,visit.view.field,visit.plan);
    c.sea=habitat();
    c.matched=c.miss=0;
  }
  function update() {
    const c=visit.pose;
    dive.hidden=!canDive(c);
    if (c.view!=='sea') return;
    const {sea}=c;
    if (!view) {
      view=seaView(app,visit.view,sea);
      unmount=app.survey.mount({host:actions,frame:()=>view.frame,leave:visit.leave});
    }
    const greeted=app.v.greetings[sea.world];
    const studied=discovery(app.v,sea.lineage)?.studied;
    const close=inReach(c);
    if (hud.hasAttribute('data-lit')!==!!greeted) hud.toggleAttribute('data-lit',!!greeted);
    write(title,'Glass Lake · '+(sea.frozen?'Below ice':'Open water'));
    write(goal,close?greeted?'Pearl city':'Lamp court':c.guide?'Following lights':'Return to the lamps');
    write(depth,Math.round(-c.y)+' m deep · '+(close?(sea.districtCount+3)*2+' spires':Math.ceil(distanceToGate(c))+' m to court'));
    const age=greeted && Math.floor((sea.month-greeted.month)/12);
    let detail='Guide to the lights · Wildlife for a close view';
    if (close) detail=greeted?(age?'Remembered for '+age+(age===1?' year.':' years.'):'The city repeats your greeting.'):'A swimmer tends the lamps.';
    if (studied && greeted) {
      const first=evolution(sea.lineage,greeted.month,greeted.pressure);
      detail=PIGMENTS[first.pigment]+' gate · '+PIGMENTS[sea.traits.pigment]+' shells';
    }
    write(status,c.watch?c.watch.stage+' · '+c.watch.behavior:detail);
    write(hint,'W / S thrust · A / D turn · Drag to dive · G guide · N wildlife · C photo');
    const list=nearby();
    next.disabled=!list.length && !c.watch;
    write(next,!c.watch?'Wildlife':c.watch===list.at(-1)?'Wide view':'Next');
    write(guide,c.guide?'Stop guide':close?'Center':'Guide');
    guide.classList.toggle('primary',!close && !c.guide);
    dialog.hidden=!close;
    if (!close) return;
    const n=sea.response;
    const count=forestStudy(app.v,sea.world)?String(n):'● '.repeat(n).trim();
    let challenge=c.miss?(c.miss<n?'Too few':'Too many')+' · Try '+n:'Match the lit pearls · '+count;
    if (c.matched) challenge='They copied you. Pick a greeting.';
    if (greeted) challenge='Greeting '+greeted.pulses+' · Send another pattern';
    write(prompt,challenge);
  }
  return {enter,refresh,detach,update,draw:aspect=>view.draw(visit.pose,aspect)};
}
