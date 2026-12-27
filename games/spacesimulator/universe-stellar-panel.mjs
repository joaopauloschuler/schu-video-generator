import { button,node,number } from './yard-ui.mjs';
import { calendar } from './universe-bearing.mjs';
import { DESTINATIONS } from './universe-voyage.mjs';
import { colonyReport,forecastGenesis,GREEN } from './universe-genesis.mjs';
import { BAND_MONTHS,BAND_POWER,BEAMS,MIRROR_HEAT,RING_SHADE,TARGETS,WORKS,stellarQuote } from './universe-stellar.mjs';
import { block,hint,labeled,order,picker,stack,toggle } from './universe-colony-ui.mjs';
import { duration,goods,elapsed,snapshot } from './universe-colony-plans.mjs';
import { cameraTools } from './universe-project-orbit.mjs';
import { stellarView } from './universe-stellar-view.mjs';

function benefits(spec,green) {
  const effects=[];
  if (spec.output) effects.push('+'+goods(spec.output)+' / mo');
  if (spec.climate && !green) effects.push('+'+spec.climate+' terraforming / mo');
  if (spec.warming) effects.push('+'+spec.warming+' K');
  return effects.join(' · ');
}

function controls(detail,plan,change,month,green) {
  const {type,course,beams,target}=plan;
  if (beams) {
    detail.append(hint('Each band adds '+BAND_POWER+' power. Assign its beam now or reroute it anytime.'));
    const options=Object.entries(BEAMS).map(([id,spec])=>[id,spec.name+' · '+benefits(spec,green)]);
    beams.forEach((key,i)=>{
      const id='stellarBeam'+i;
      const pickerNode=picker(id,'Band '+(i+1),options,key,value=>{
        const next=[...beams];
        next[i]=value;
        change({beams:next},'#'+id);
      });
      const left=(plan.start??month)+BAND_MONTHS*(i+1)-month;
      const label=labeled('Band '+(i+1)+' · '+(left>0?'+'+duration(left):'Online'),pickerNode);
      label.className='stellar-band';
      label.style.borderColor='#'+BEAMS[key].color.toString(16);
      detail.append(label);
    });
  } else if (target) {
    const group=block('stellar-switch');
    for (const [key,spec] of Object.entries(TARGETS)) {
      const b=toggle(spec.name,target===key,()=>change({target:key},'[data-target='+key+']'));
      b.dataset.target=key;
      group.append(b);
    }
    detail.append(hint('Aim sunlight for +'+MIRROR_HEAT+' K at one site. Retarget anytime.'),group,
      node('strong',benefits(TARGETS[target],green)||'Lake heating'));
  } else {
    const ring=type==='ring';
    detail.append(hint(ring?'Break up a comet in orbit. Harvest its ice and cool the surface by '+RING_SHADE+' K.':
      'Guide a comet into Glass Lake to irrigate the settlement.'),node('strong',benefits(WORKS[type])));
    if (plan.start==null) {
      const group=block('stellar-switch');
      for (const [key,name] of [['coast','Gravity assist'],['burn','Fast burn']]) {
        const b=toggle(name,course===key,()=>change({course:key},'[data-course='+key+']'));
        b.dataset.course=key;
        group.append(b);
      }
      detail.append(group,hint('Fast burn halves travel time for 48 extra fuel.'));
    } else if (!plan.online) detail.append(hint(course==='burn'?'Fast burn · Course locked':'Gravity assist · Course locked'));
  }
}

function panel(app,body,{world}={}) {
  const {v}=app,g=v.genesis,colony=g.colonies[world];
  if (!colony || v.incident || v.transit || v.flight.eva) {
    body.append(button('Back to Genesis',()=>app.open('genesis')));
    return;
  }
  const viewport=block('port-viewport'),board=block('port-board');
  viewport.tabIndex=0;
  viewport.setAttribute('aria-label','Engineering model. Drag or use arrows to rotate. Scroll to zoom.');
  const view=stellarView(app,world,viewport);
  const legend=node('span','','port-legend');
  viewport.append(legend,cameraTools(view,'Motion'));
  const back=button('Genesis',()=>app.open('genesis',{world}),'undo');
  back.id='stellarBack';
  const home=stack(node('h3',DESTINATIONS[world]),node('strong',colony.name,'g-subtitle'));
  const stock=node('span','','port-stock'),clock=node('time');
  const tabs=block('stellar-tabs'),detail=stack(),period=block('port-period');
  const status=hint('');
  status.setAttribute('role','status');
  board.append(block('port-heading',home,back),stock,tabs,detail,block('port-time',clock,period),status);
  body.append(viewport,board);
  const drafts={
    reservoir:{course:'coast'},ring:{course:'coast'},mirror:{target:'lake'},swarm:{beams:Object.keys(BEAMS)},
  };
  const jobs=colonyReport(g,world).stellar.jobs;
  let type=jobs.find(j=>!j.online)?.type??'reservoir';
  for (const [id,{name}] of Object.entries(WORKS)) {
    const b=toggle(name,false,()=>{
      type=id;
      status.textContent='';
      render();
    });
    b.dataset.project=id;
    tabs.append(b);
  }
  function advance(months) {
    const before=snapshot(g);
    if (!app.act('genesis',{command:{op:'advance',months}})) return;
    status.textContent=elapsed(before,g);
    render();
  }
  for (const months of [1,12,120]) {
    const b=button('+'+duration(months),()=>advance(months),null,'Advance all settlements by '+duration(months));
    b.dataset.months=months;
    period.append(b);
  }
  function render() {
    const report=colonyReport(g,world),{stellar}=report;
    const job=stellar[type],plan=job??{type,...drafts[type]};
    const state=!job?'Preview':job.online?'Online':Math.floor(job.progress*100)+'%';
    const name=WORKS[type].name;
    const comets=stellar.jobs.filter(j=>j.course);
    const comet=plan.course && (job?comets.indexOf(job):comets.length)===0?'Iona':'Kite';
    const title=plan.course?'Comet '+comet:type==='swarm'?(world==='mars'?'Sun':'Proxima Centauri'):TARGETS[plan.target].name;
    legend.textContent=title+' · '+state;
    clock.textContent=calendar(g.month);
    stock.textContent=['ore','parts','fuel'].map(key=>number(colony.stock[key])+' '+key).join(' · ');
    for (const b of tabs.children) {
      b.setAttribute('aria-pressed',String(b.dataset.project===type));
      const stage=stellar[b.dataset.project];
      b.dataset.state=stage?.online?'online':stage?'building':'';
      b.setAttribute('aria-label',b.title+' · '+(b.dataset.state||'preview'));
    }
    function change(settings,focus) {
      if (!job) Object.assign(drafts[type],settings);
      else {
        if (!app.act('genesis',{command:{op:'retune',type,world,...settings}})) return;
        status.textContent=name+' retuned.';
      }
      render();
      detail.querySelector(focus)?.focus({preventScroll:true});
    }
    detail.replaceChildren(block('port-summary',node('strong',name),node('b',state)));
    controls(detail,plan,change,g.month,report.progress===GREEN);
    if (!job) {
      const {months,cost}=stellarQuote(plan);
      const action=plan.course?'Redirect '+comet:'Build '+name;
      detail.append(node('strong',goods(cost)+' · '+duration(months)),
        order({app},action,{op:'stellar',world,...plan},()=>{
          status.textContent=name+' started · '+goods(cost)+' spent.';
          render();
          detail.querySelector('#stellarFinish')?.focus({preventScroll:true});
        },{quote:receipt=>'Online '+calendar(receipt.end)}));
      if (type==='swarm' && !report.port.core?.online) {
        detail.append(button('Station & elevator',()=>app.open('port',{world}),'balance'));
      }
    } else if (!job.online) {
      const meter=node('progress');
      meter.max=1;
      meter.value=job.progress;
      meter.setAttribute('aria-label',name+' progress');
      const months=job.end-g.month;
      const skip=button('Advance to completion · +'+duration(months),()=>advance(months));
      skip.id='stellarFinish';
      skip.className='primary';
      const future=colonyReport(forecastGenesis(g,months),world);
      const forecast=calendar(job.end)+' · '+future.stage+' · '+number(future.population)+' residents';
      detail.append(meter,hint('Forecast · '+forecast),skip,hint('All settlements advance.'));
    } else {
      const progress=report.progress===GREEN?'Terraforming complete':report.progress+' / '+GREEN+' · +'+report.climate+' / mo';
      detail.append(hint(report.stage+' · '+progress));
    }
    view.update(report,plan);
  }
  render();
  app.panelDraw=view.draw;
  return ()=>{delete app.panelDraw;view.dispose();};
}

export function installStellar(app) {
  app.panel('stellar','Planetary engineering',(body,data)=>panel(app,body,data));
}
