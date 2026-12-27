import { button,node,number } from './yard-ui.mjs';
import { calendar } from './universe-bearing.mjs';
import { DESTINATIONS } from './universe-voyage.mjs';
import { AXLE,ANCHOR,PORT_MODULES,SPOKES,colonyReport } from './universe-genesis.mjs';
import { block,hint,order,picker,stack,toggle } from './universe-colony-ui.mjs';
import { duration,goods } from './universe-colony-plans.mjs';
import { linkedSolar } from './universe-ports.mjs';
import { portView } from './universe-port-view.mjs';
import { elevatorEntry } from './universe-elevator-controls.mjs';

const spokes=Array.from({length:SPOKES},(_,i)=>i);
const anchors=Array.from({length:4},(_,i)=>ANCHOR+i);
const berth=slot=>slot===AXLE?'Axis':slot>=ANCHOR?'Anchor '+(slot-ANCHOR+1):'Spoke '+(slot+1);

function effect(spec,linked) {
  const benefits=[];
  if (spec.power) benefits.push('+'+spec.power+' power');
  if (spec.beds) benefits.push('+'+spec.beds+' beds');
  if (spec.output) {
    const output={...spec.output};
    if (linked) for (const key in output) output[key]*=2;
    benefits.push('+'+goods(output)+' / mo',linked?'Solar link ×2':'Place beside a solar wing for double output.');
  }
  if (spec.fuel) benefits.push('Save '+spec.fuel+' fuel per home freight run (minimum 1)');
  return hint(benefits.join(' · '));
}

function cameraTools(view) {
  const spin=toggle('Spin',view.spinning,()=>spin.setAttribute('aria-pressed',String(view.spin())));
  spin.title='Toggle station rotation in this view';
  return block('port-camera',spin,
    button('',()=>view.magnify(1.23),'plus','Zoom in'),
    button('',()=>view.magnify(1/1.23),'minus','Zoom out'),
    button('',view.home,'focus','Reset view (Home)'));
}

function panel(app,body,{world}={}) {
  const {v}=app,g=v.genesis,colony=g.colonies[world];
  if (!colony || v.incident || v.transit || v.flight.eva) {
    body.append(button('Back to Genesis',()=>app.open('genesis')));
    return;
  }
  const viewport=block('port-viewport');
  viewport.tabIndex=0;
  viewport.setAttribute('aria-label','Station model. Drag or use arrows to rotate. Scroll to zoom.');
  const view=portView(app,world,viewport);
  const board=block('port-board');
  const pins=block('port-pins'),legend=node('span','','port-legend');
  viewport.append(pins,legend,cameraTools(view));
  body.append(viewport,board);
  const jump=button('Genesis',()=>app.open('genesis',{world}),'undo');
  jump.id='portBack';
  const home=stack(node('h3',DESTINATIONS[world]+' · Orbital works'),node('strong',colony.name,'g-subtitle'));
  const heading=block('port-heading',home,jump);
  const stock=node('span','','port-stock'),clock=node('time');
  const controls=block('port-catalog'),detail=block('g-stack'),period=block('port-period');
  const status=node('span','','g-hint');
  status.setAttribute('role','status');
  board.append(heading,stock,controls,detail,block('port-time',clock,period),status);
  let {port}=colonyReport(g,world);
  let slot=port.modules.find(job=>!job.online)?.slot??AXLE;
  const occupant=i=>port.modules.find(job=>job.slot===i);
  let type=occupant(slot)?.type??'core';
  function select(i) {
    slot=i;
    type=occupant(i)?.type??(slot>=ANCHOR?'elevator':type==='core'||type==='elevator'?'habitat':type);
    render();
  }
  for (const [key,spec] of Object.entries(PORT_MODULES)) {
    const choose=toggle(spec.name,false,()=>{
      type=key;
      if (key==='core') slot=AXLE;
      else if (key==='elevator') slot=port.elevator?.slot??ANCHOR;
      else if (slot>=AXLE || occupant(slot)) {
        slot=spokes.find(i=>!occupant(i))??port.modules.find(m=>m.type===key).slot;
      }
      render();
    });
    choose.dataset.module=key;
    controls.append(choose);
  }
  function advance(months) {
    const previous=port;
    if (!app.act('genesis',{command:{op:'advance',months}})) return;
    port=colonyReport(g,world).port;
    const opened=port.modules.filter(m=>m.online && !previous.modules.find(j=>j.slot===m.slot).online);
    status.textContent=opened.length?'Online · '+opened.map(m=>PORT_MODULES[m.type].name).join(', '):
      'Advanced all settlements by '+duration(months)+'.';
    render();
  }
  for (const n of [1,12,120]) {
    const b=button('+'+duration(n),()=>advance(n),null,'Advance all settlements by '+duration(n));
    b.dataset.months=n;
    period.append(b);
  }
  function render() {
    const report=colonyReport(g,world);
    port=report.port;
    const job=occupant(slot),spec=PORT_MODULES[type],proposed=!job;
    stock.textContent=number(colony.stock.ore)+' ore · '+number(colony.stock.parts)+' parts · '+report.freePower+' free power';
    clock.textContent=calendar(g.month);
    const choices=slot>=ANCHOR?(port.elevator?[slot]:anchors):spokes;
    for (const b of controls.children) {
      const k=b.dataset.module;
      b.setAttribute('aria-pressed',String(k===type));
      b.disabled=k!=='core' && (!port.core?.online || k!=='elevator' && !spokes.some(i=>!occupant(i)) &&
        !port.modules.some(m=>m.type===k));
    }
    const options=choices.map(i=>[i,berth(i)+' · '+(occupant(i)?PORT_MODULES[occupant(i).type].name:'Empty')]);
    const marks=port.core?.online?options.map(([i,label])=>{
      const pin=toggle(occupant(i)?String(i<AXLE?i+1:i-ANCHOR+1):'+',slot===i,()=>select(i));
      pin.dataset.slot=i;
      pin.title=label;
      pin.setAttribute('aria-label',label);
      return pin;
    }):[];
    pins.replaceChildren(...marks);
    const state=proposed?'Preview':job.online?'Online':Math.floor(100*job.progress)+'% built';
    legend.textContent=state+' · '+spec.name;
    const description=block('port-summary',node('strong',spec.name),node('b',state));
    const onlineAt=job?Math.max(g.month,job.end):g.month+spec.months;
    detail.replaceChildren(description,effect(spec,linkedSolar(colony,slot,onlineAt)));
    if (type==='solar') detail.append(hint('Doubles monthly output from adjacent habitats and docks.'));
    if (slot!==AXLE) {
      const selectSite=picker('portSlot','Mounting point',options,slot,value=>{
        select(Number(value));
        detail.querySelector('select').focus({preventScroll:true});
      });
      detail.append(selectSite);
    }
    if (proposed) {
      const quote=goods(spec.cost)+' · '+duration(spec.months);
      detail.append(node('strong',quote),
        order({app},'Build '+spec.name,{op:'port',world,type,slot},()=>{
          status.textContent=spec.name+' started · '+goods(spec.cost)+' spent.';
          render();
        },{quote:receipt=>'Opens '+calendar(receipt.end)}));
    } else if (!job.online) {
      const progress=node('progress');
      progress.max=1;
      progress.value=job.progress;
      progress.setAttribute('aria-label',spec.name+' construction');
      const months=job.end-g.month;
      const skip=button('Advance to opening · +'+duration(months),()=>advance(months));
      skip.id='portFinish';
      skip.className='primary';
      detail.append(progress,hint('Opens '+calendar(job.end)+' · All settlements advance.'),skip);
    } else if (slot>=ANCHOR && world===v.here) {
      detail.append(elevatorEntry(app,world));
    }
    if (type==='core') detail.append(hint(job?.online?
      'Select a + on the ring or choose a module. Build multiple spokes at once.':
      'Complete the ring to unlock eight spokes and a fixed elevator anchor.'));
    if (job && slot<SPOKES) {
      detail.append(order({app},'Remove spoke',{op:'removeSpoke',world,slot},()=>{
        status.textContent='Spoke removed.';
        render();
      },{primary:false,confirm:'Remove '+spec.name+'? Construction costs will not be refunded.'}));
    }
    if (port.next && job?.end!==port.next) {
      const next=port.modules.find(m=>m.end===port.next);
      detail.append(button(PORT_MODULES[next.type].name+' · '+duration(next.end-g.month)+' left',()=>select(next.slot)));
    }
    view.update(port,proposed?{type,slot}:null,slot,marks);
  }
  render();
  app.panelDraw=view.draw;
  return ()=>{ delete app.panelDraw; view.dispose(); };
}

export function installPorts(app) {
  app.panel('port','Station & elevator',(body,data)=>panel(app,body,data));
}
