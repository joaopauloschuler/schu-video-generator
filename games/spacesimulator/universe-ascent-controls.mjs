import { button,el,node,number } from './yard-ui.mjs';
import { guideAscent,launchPose,ORBIT,PAD } from './universe-ascent.mjs';
import { range,VENT } from './universe-surface.mjs';

function write(tag,text) {
  if (tag.textContent!==text) tag.textContent=text;
}

function lever(id,title,help,change) {
  const label=node('label',title),output=node('b'),slider=node('input');
  Object.assign(slider,{type:'range',id,min:0,max:100,value:'0',title:help});
  slider.setAttribute('aria-label',help);
  slider.oninput=()=>change(slider.valueAsNumber/100);
  slider.onpointerup=()=>slider.blur();
  label.append(output,slider);
  return {label,slider,update(value) {
    const n=Math.round(value*100);
    write(output,n+'%');
    if (n!==slider.valueAsNumber) slider.value=String(n);
  }};
}

export function ascentControls(app,visit,hud,tools,foot,hint,setView) {
  const descend=button('Land',()=>{
    app.open('surface',{world:app.v.here,descend:true});
  },'down','Fly down to the city');
  descend.id='descend';
  el('where').append(descend);
  function available() {
    const {v}=app;
    descend.hidden=!v.genesis.colonies[v.here]||!!(v.transit||v.incident||v.flight.eva);
  }
  for (const event of ['action','arrival','mode','repaired','board']) app.on(event,available);
  available();
  const readout=node('div','','launchInfo');
  const name=node('div','','overline'),alt=node('strong'),status=node('span'),fieldInfo=node('span');
  readout.append(name,alt,status,fieldInfo);
  hud.querySelector('.cityHead').prepend(readout);
  const swap=button('Try Cirrus',()=>{
    if (!app.blocked && visit.pose.parkedOnPad) visit.pose=launchPose(!visit.pose.loan);
  },null,'Switch between your ship and the Cirrus antigravity skiff on the pad');
  swap.id='launchCraft';
  const hangar=button('Hangar',()=>{
    if (app.blocked) return;
    setView('street');
    Object.assign(visit.pose,{x:PAD.x,z:14.89,yaw:0,pitch:.136,room:'hangar'});
  },null,'Return to the hangar');
  hangar.id='launchHangar';
  tools.append(swap,hangar);
  const action=node('div','','launchActions');
  const guides={};
  for (const [id,text,help] of [
    ['hover','Hover','Hold altitude or lift off to 72 m (G)'],
    ['vent','Hot vent','Fly to the steam vent and hold above it'],
    ['land','Land','Return and land on the launch pad (L)'],
    ['orbit','Orbit','Auto launch to orbit (O)'],
  ]) {
    const b=button(text,()=>{
      if (app.blocked) return;
      const c=visit.pose;
      guideAscent(c,c.guide===id?null:id);
    },id==='orbit'?'up':null,help);
    b.id='launch'+id[0].toUpperCase()+id.slice(1);
    guides[id]=b;
    action.append(b);
  }
  guides.orbit.className='primary';
  const levers=node('div','','launchLevers');
  function manual(key,value) {
    if (app.blocked) return;
    const c=visit.pose;
    if (c.guide) guideAscent(c,null);
    c[key]=value;
  }
  const throttle=lever('launchThrottle','Throttle','Rise with thrust (+ / −) or cut (X)',n=>manual('throttle',n));
  const field=lever('launchField','Field','Contraentropic Device strength ([ / ])',n=>manual('field',n));
  levers.append(throttle.label,field.label);
  foot.append(levers,action);
  document.addEventListener('keydown',e=>{
    if (app.mode!=='surface'||visit.pose.view!=='flight'||app.blocked||e.defaultPrevented||
        e.altKey||e.metaKey||e.ctrlKey||e.isComposing||e.target.closest('input,select,dialog,textarea,[contenteditable]')) return;
    const guide={KeyG:'hover',KeyO:'orbit',KeyL:'land'}[e.code];
    const level={Equal:throttle,Minus:throttle,BracketRight:field,BracketLeft:field}[e.code];
    if (guide && !e.repeat) guides[guide].click();
    if (level && !level.label.hidden) {
      const s=level.slider;
      if (e.code==='Equal'||e.code==='BracketRight') s.stepUp(5);
      else s.stepDown(5);
      s.dispatchEvent(new Event('input'));
    }
    if (e.code==='KeyX') manual('throttle',0);
    if (guide||level||e.code==='KeyX') e.preventDefault();
  });
  app.on('step',()=>{
    if (app.mode!=='surface') return;
    const c=visit.pose;
    if (c.view==='flight' && c.y===ORBIT && !c.loan) {
      app.v.flight.readings=null;
      el('home').click();
      visit.leave();
      app.save();
      app.notice('Orbit reached · '+app.v.genesis.colonies[app.v.here].name+' beacon in cyan');
    }
  });
  function update() {
    const c=visit.pose;
    if (c.view!=='flight') return;
    const f=c.loan??app.v.flight;
    const device=f.field!==undefined;
    const r=c.readings?.contra;
    const air=c.air??visit.view.field.air(c.x,c.y,c.z);
    const idle=c.parkedOnPad;
    const place=c.y===ORBIT?'Orbit':c.y>1050?'Transfer':c.y>290?'Clouds':idle?'Pad':
      range(c,VENT)<9?'Steam vent':c.y<=c.floor?'Clearance hold':'Flight';
    const tow=Math.abs(c.tow??0)>.05;
    const mode=c.guide?guides[c.guide].textContent:'Manual';
    const fuel=Object.values(f.fuelKg).reduce((n,m)=>n+m,0);
    swap.hidden=hangar.hidden=!idle;
    write(swap,c.loan?'My ship':'Try Cirrus');
    write(name,f.blueprint.name.split(' • ')[0]+' · '+place+' · '+mode);
    write(alt,number(c.y)+' m   '+(c.vy>=0?'↑':'↓')+' '+number(Math.abs(c.vy),1)+' m/s');
    write(status,(c.y>=2800?'Vacuum':Math.round(air.temperatureK-273.15)+' °C')+' · '+
      number(fuel,1)+' kg fuel'+(tow?' · Tender':''));
    write(fieldInfo,device?number(r?.heatDrawKW??0,1)+' kW heat → '+number(r?.outputKW??0,1)+
      ' kW · '+number((r?.relief??0)*100)+'% lift':idle?'Try Cirrus for antigravity':
        number((c.readings?.thrustN??0)/1000,1)+' kN thrust · '+number(f.heat*100)+'% heat');
    write(hint,idle?'Raise throttle or use Hover to launch · Orbit flies automatically':
      'W / S fly · A / D turn · Drag to look · + / − throttle · X cut · G hover · L land');
    for (const [id,b] of Object.entries(guides)) {
      if (b.getAttribute('aria-pressed')!==String(id===c.guide)) b.setAttribute('aria-pressed',String(id===c.guide));
    }
    guides.land.disabled=idle;
    guides.orbit.disabled=c.y===ORBIT;
    throttle.update(c.guide?c.power??0:c.throttle);
    field.label.hidden=!device;
    if (device) field.update(c.guide?r?.level??0:c.field);
  }
  return {update};
}
