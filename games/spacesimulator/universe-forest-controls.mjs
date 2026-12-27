import { button,node } from './yard-ui.mjs';
import { forestStudy } from './universe-forest.mjs';
import { range,STOPS } from './universe-surface.mjs';

function write(el,text) {
  if (el.textContent!==text) el.textContent=text;
}

export function forestControls(app,visit,tools,readout) {
  const info=node('span','','wildNotes');
  const bar=node('div','','wildTools');
  const next=button('Wildlife',()=>{
    if (app.blocked || bar.hidden) return;
    const c=visit.pose,list=nearby();
    c.watch=list[list.indexOf(c.watch)+1];
  },null,'Frame the next organism (N)');
  next.id='wildNext';
  next.className='primary';
  bar.append(next);
  tools.append(bar);
  readout.append(info);
  let unmount;
  function nearby() {
    const c=visit.pose;
    return visit.view.forest.subjects.filter(s=>range(c,s)<s.reach-3);
  }
  function frame() {
    const {camera,rover,forest}=visit.view;
    return {
      camera,obstacles:[rover.root],subjects:forest.subjects,target:visit.pose.watch,
      obstructed:forest.obstructed,guide:'Wildlife to aim',hint:'Try another subject with N or move a few steps.',
    };
  }
  function detach() {
    if (bar.hidden) return;
    unmount?.();
    unmount=null;
    info.hidden=bar.hidden=true;
  }
  visit.watch=()=>next.click();
  detach();
  return {detach,update() {
    const c=visit.pose;
    if (!c.stop || c.route.length || Math.abs(c.speed)>.4 || !nearby().length) return detach();
    const forest=visit.view.forest;
    if (c.watch && !forest.subjects.includes(c.watch)) {
      c.watch=nearby().find(s=>s.lineage===c.watch.lineage && s.stage===c.watch.stage);
    }
    if (!unmount) unmount=app.survey.mount({host:bar,leave:visit.leave,frame});
    info.hidden=bar.hidden=false;
    const studied=forestStudy(app.v,visit.plan.world);
    const lake=range(c,STOPS.lake)<32;
    const observation=c.watch?c.watch.stage+' · '+(c.watch.behavior??c.watch.kind):
      lake?'Lights under the lake':forest.population+' harpbacks · '+(forest.migration?'Lakeside herd':'Upland herd');
    const lead=studied?forest.response+(forest.response===1?' flash':' flashes')+' · Glass Lake':
      lake?'A reply from below':'Lights lead to Glass Lake';
    write(info,observation+'\n'+lead);
    write(next,!c.watch?'Wildlife':nearby().at(-1)===c.watch?'Wide view':'Next');
    const title=next.textContent==='Wide view'?'Return to wide view (N)':'Frame the next organism (N)';
    if (next.title!==title) {next.title=title;next.setAttribute('aria-label',title);}
  }};
}
