import { node, button } from './yard-ui.mjs';
import { hullOf, shipStatus } from './universe-voyage.mjs';
import { roomLabel, duty, accessible, exitPlan } from './universe-response.mjs';

export function alarm(v) {
  const s=shipStatus(v), fault=v.incident;
  if (!fault) return '';
  if (s.blackout) return 'Blackout · Emergency lighting';
  const count=s.vacuum.size, total=hullOf(v).rooms.length;
  return (s.isolated?'Contained':'Pressure loss')+' · '+count+'/'+total+' in vacuum';
}

function row(...items) {
  const wrap=node('div','','row');
  wrap.append(...items);
  return wrap;
}
function control(id,text,run,icon) {
  return Object.assign(button(text,run,icon),{id});
}

export function lockLink(app,body,preferred) {
  const {v}=app;
  if (v.transit) return;
  if (v.flight.eva) {
    body.append(button('Return to EVA controls',() => app.close(),'undo'));
    return;
  }
  const exit=exitPlan(v,preferred);
  if (!exit) {
    body.append(node('p','No working hatch. Repair a hatch inside or send an engineer.'));
    return;
  }
  const room=hullOf(v).byId.get(exit.id);
  if (!accessible(v,exit.id)) {
    body.append(node('p','Reopen bulkheads for hatch access.'));
    return;
  }
  const at=!v.player.seated && !v.player.ring && v.player.room===room.id;
  const info=exit.kind==='airlock' ? room.name : room.name+' · '+exit.kind+' hatch';
  const action=control(at?'cycleLock':'visitHatch',at?'Cycle out for EVA':'Walk to hatch',() => {
    if (at) app.eva.cycle();
    else app.aboard.go(room.id,false,() => app.eva.faceHatch());
  },'up');
  action.append(node('small',info+' · D'+room.deck));
  action.className='lockLink';
  body.append(action);
}

function repairOptions(app,body,room) {
  const {v}=app, {incident,flight:f,player:p}=v, id=room.id;
  const crew=v.crew.find(c => c.job==='repair' && c.target===id);
  const leak=incident?.kind==='breach';
  body.append(node('h3',(incident?.drill?'Drill · ':'')+(incident ? leak?'Hull breach':'Electrical failure':'Damage')),
    node('strong',roomLabel(room)+' · '+Math.floor(f.health[id]*100)+'% integrity'));
  const report=node('p','','alarmReport');
  if (incident) body.append(report);
  if (leak && room.doors.length) {
    const open=v.closed.length>0;
    const seal=control(open?'unseal':'isolate',open?'Reopen bulkheads':'Isolate leak',() => {
      if (app.act(open?'open':'isolate')) app.open('crew',{id});
    },'box');
    if (!open) seal.className='primary';
    body.append(seal);
  }
  const visit=control('visitFault','Go to damage',() => app.aboard.go(id,false,app.crew.faceFault),'eye');
  const dispatch=control('dispatch','Send Ana',() => {
    if (app.act('assign',{crew:'ana',job:'repair',id})) {
      app.pause(false);
      app.open('crew',{id});
    }
  },'tools');
  if (crew?.id==='ana') dispatch.hidden=true;
  const canVisit=accessible(v,id);
  if (!f.eva && !canVisit) body.append(node('p','Bulkheads sealed. Crew can patch through the door. Reopen to walk in.'));
  visit.hidden=!!f.eva || !canVisit;
  if (!p.seated && !p.ring && !f.eva && p.room===id) {
    visit.textContent='Repair here';
    visit.setAttribute('aria-label',visit.textContent);
    visit.onclick=() => { if (app.act('repair',{id})) app.close(); };
  }
  if (!leak || v.closed.length || !room.doors.length) (dispatch.hidden?visit:dispatch).className='primary';
  if (!visit.hidden || !dispatch.hidden) body.append(row(dispatch,visit));
  const progress=node('p');
  if (crew) body.append(progress);
  return () => {
    if (incident) {
      const status=shipStatus(v);
      report.textContent=alarm(v)+(status.helm?' · Helm online':' · Manual helm offline');
    }
    if (crew) progress.textContent=crew.name+' · '+duty(v,crew);
  };
}

function officer(app,body,c,preferred) {
  const {v}=app, hull=hullOf(v);
  const item=node('section','','officer');
  item.dataset.crew=c.id;
  const name=node('strong',c.name);
  name.append(node('small',c.role+(c.remote?' · Remote unit':'')));
  const status=node('p'), job=node('small');
  const locate=button('Find',() => app.crew.locate(c),'focus','Find '+c.name);
  locate.dataset.locate=c.id;
  locate.hidden=!!v.flight.eva;
  const select=node('select');
  select.dataset.job=c.id;
  select.setAttribute('aria-label','New assignment for '+c.name);
  const add=(title,job)=>select.add(new Option(title,job));
  add('Choose duty…','');
  add('Patrol ship','patrol');
  add('Take helm','helm');
  for (const r of hull.rooms) if (v.flight.health[r.id]<1) add('Repair · '+roomLabel(r),'repair/'+r.id);
  for (const r of hull.rooms) add('Post · '+roomLabel(r),'station/'+r.id);
  if (preferred) select.value='station/'+preferred;
  const assign=button('Assign',() => {
    const [job,id]=select.value.split('/');
    if (app.act('assign',{crew:c.id,job,id})) {
      app.pause(false);
      app.open('crew');
      app.notice(c.name+' · '+duty(v,c));
    }
  });
  assign.dataset.assign=c.id;
  select.onchange=() => assign.disabled=!select.value;
  select.onchange();
  item.append(name,locate,status,job,select,assign);
  body.append(item);
  return () => {
    const room=hull.byId.get(c.room);
    const next=c.next?' → '+hull.byId.get(c.next).name:'';
    status.textContent=roomLabel(room)+next;
    job.textContent=duty(v,c);
  };
}

export function crewPanel(app,body,data) {
  const {v}=app, hull=hullOf(v), updates=[];
  const damaged=hull.rooms.filter(r=>v.flight.health[r.id]<1);
  const room=damaged.find(r=>r.id===(v.incident?.id ?? data?.id)) ?? damaged[0];
  if (room) updates.push(repairOptions(app,body,room));
  if (!v.incident && !v.transit && !v.flight.eva) {
    body.append(node('h3','Emergency drills'),node('p','Drills damage a module and suspend departures until repaired.'));
    function drill(kind,title) {
      const b=button(title,() => {
        if (app.act('drill',{kind})) {
          app.pause(false);
          app.open('crew');
        }
      });
      b.dataset.drill=kind;
      return b;
    }
    body.append(row(drill('breach','Hull breach'),drill('blackout','Blackout')));
  }
  lockLink(app,body);
  body.append(node('h3','On watch'));
  for (const c of v.crew) updates.push(officer(app,body,c,data?.id && !v.incident ? data.id:null));
  let tick=-1;
  const transit=v.transit;
  function update() {
    const time=Math.floor(v.flight.elapsed*5);
    if (time===tick) return;
    tick=time;
    if (v.transit!==transit || (room && v.flight.health[room.id]===1)) {
      app.open('crew');
      if (room && v.flight.health[room.id]===1) app.notice('Crew restored '+room.name);
      return;
    }
    for (const update of updates) update();
  }
  update();
  return app.on('frame',update);
}
