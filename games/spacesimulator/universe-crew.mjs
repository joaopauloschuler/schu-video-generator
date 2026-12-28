import * as THREE from 'three';
import { button, el, node } from './yard-ui.mjs';
import { hullOf } from './universe-voyage.mjs';
import { resolveHatch } from './yard-flight.mjs';
import { face } from './universe-walk.mjs';
import { installEVA } from './universe-eva.mjs';
import { officers } from './universe-officers.mjs';
import { emergencyLights, alarmEffect } from './universe-alarm.mjs';
import { alarm, crewPanel } from './universe-crew-panel.mjs';

function deckActions(app) {
  const bar=node('div','','watchBar');
  const report=button('',()=>app.open('crew'),'pulse','Emergency response');
  const summary=node('span');
  report.append(summary);
  report.id='alarm';
  const repair=button('Repair',()=>{
    const {v}=app;
    if (!app.blocked) app.act('repair',{id:v.player.room});
  },'tools');
  repair.id='patch';
  const cycle=button('Cycle out · EVA',()=>{ if (!app.blocked) app.eva.cycle(); },'up');
  cycle.id='cycle';
  bar.append(report,repair,cycle);
  let room,health,working;
  function update(v) {
    const p=v.player, current=hullOf(v).byId.get(p.room);
    if (room!==current || health!==v.flight.health[p.room]) {
      room=current;
      health=v.flight.health[p.room];
      working=room.hatch && resolveHatch(v.flight,p.room)?.id===room.id;
    }
    const busy=app.aboard.guiding || p.ring;
    cycle.hidden=!working || busy || !!v.transit;
    cycle.disabled=app.eva.cycling;
    const label=cycle.lastChild;
    const text=app.eva.cycling?'Cycling…':'Cycle out · EVA';
    if (label.textContent!==text) label.textContent=text;
    repair.hidden=health>=1 || busy || app.eva.cycling;
    report.hidden=!v.incident;
    bar.hidden=report.hidden && repair.hidden && cycle.hidden;
    if (!report.hidden) {
      const text=alarm(v);
      if (summary.textContent!==text) summary.textContent=text;
    }
    repair.classList.toggle('primary',!repair.hidden);
    if (!bar.isConnected) el('aboardHUD').querySelector('.compass').append(bar);
  }
  return {update};
}

export function installCrew(app) {
  let inside,leak;
  const bar=deckActions(app);
  const station=app.panel('crew','Crew',(body,data)=>crewPanel(app,body,data),
    {nav:true,icon:'tools',freeze:false});
  const outside=alarmEffect(app.view.scene,true);
  function faceFault() {
    const {v}=app;
    if (v.incident?.id===v.player.room) face(v.player,new THREE.Vector3(.47,.023,-.56).normalize().toArray());
  }
  function outfit(view) {
    if (!inside) {
      inside=officers(view,hullOf(app.v),app.v.crew);
      leak=alarmEffect(view.deck);
    }
  }
  function locate(c) {
    const follow=()=>{
      const p=app.v.player;
      if ((c.next ?? c.room)!==p.room) {
        app.aboard.go(c.next ?? c.room,false,follow);
        return;
      }
      outfit(app.aboard.view);
      inside.update(app.v);
      const here=hullOf(app.v).byId.get(p.room);
      const gaze=inside.actors.get(c.id).rig.position.clone();
      gaze.y+=c.remote?0:.234;
      gaze.sub(new THREE.Vector3(...here.center)).sub(new THREE.Vector3(...p.offset));
      face(p,gaze.normalize().toArray());
    };
    app.aboard.go(c.next ?? c.room,false,follow);
  }
  app.crew={station,locate,faceFault};
  app.aboard.decorate=view=>{
    const {v}=app, hull=hullOf(v);
    outfit(view);
    inside.update(v);
    leak.update(v,hull);
    emergencyLights(view,v);
    bar.update(v);
    app.eva.animate(view);
  };
  app.on('frame',()=>{
    const {v}=app, active=['flight','aboard','eva'].includes(app.mode);
    const fault=active && !!v.incident;
    if (station.classList.contains('alert')!==fault) station.classList.toggle('alert',fault);
    outside.update(v,hullOf(v),active);
  });
  app.on('mode',mode=>{
    station.hidden=!['flight','aboard','eva'].includes(mode);
    if (inside) {
      inside.dispose();
      leak.dispose();
      inside=leak=null;
    }
  });
  app.on('action',({op,fields,result})=>{
    if (op==='repair') app.notice(result+' · '+hullOf(app.v).byId.get(fields.id).name);
  });
  app.on('repaired',fault=>app.notice('Crew restored '+hullOf(app.v).byId.get(fault.id).name+' · All doors open'));
  installEVA(app);
}
