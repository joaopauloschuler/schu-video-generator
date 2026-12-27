import { button,el,node,number } from './yard-ui.mjs';
import { stats } from './yard-blueprint.mjs';
import { route } from './universe-hull.mjs';
import { hullOf } from './universe-voyage.mjs';

const compass = ([x,y,z]) => x ? (x>0?'Starboard':'Port') : y ? (y>0?'Up':'Down') : z>0?'Aft':'Forward';

function destination(app,room,detail,reachable=true) {
  const control=button(room.name,() => app.aboard.go(room.id));
  control.dataset.room=room.id;
  control.dataset.roomType=room.type;
  control.className='option';
  control.append(node('small',detail));
  control.setAttribute('aria-label',room.name+' · '+detail);
  control.disabled=!reachable;
  return control;
}

function directory(app,body) {
  const {v}=app, hull=hullOf(v), p=v.player;
  const current=hull.byId.get(p.room), decks=hull.decks;
  const header=node('p','Choose a room to follow the handrails. Move or brake to take over.');
  const buttons=node('div','','directory');
  const closed=new Set(v.closed);
  const select=node('select');
  select.setAttribute('aria-label','Deck');
  for (const d of decks) {
    const name='Deck '+d.number+(d.number===current.deck?' · Here':'')+'   /   '+d.ids.length+' modules';
    select.add(new Option(name,d.number,false,d.number===current.deck));
  }
  function render() {
    buttons.replaceChildren();
    const d=decks[Number(select.value)-1];
    for (const id of d.ids) {
      const room=hull.byId.get(id);
      const path=route(hull,p.room,id,{closed});
      const where=id===p.room ? 'Here' : path.length ? (path.length-1)+' doors' : 'Sealed';
      const [x,,z]=room.part.at;
      const position=[x<0?'Port '+(-x):x>0?'Stbd '+x:'Center',z<0?'Fwd '+(-z):'Aft '+z];
      const title=[where,...position];
      if (v.flight.health[id]<1) title.push('Damaged');
      if (room.hatch) title.push(room.hatch.kind+' hatch');
      const control=destination(app,room,title.join(' · '),!!path.length);
      if (id===p.room) control.setAttribute('aria-current','location');
      buttons.append(control);
    }
  }
  select.onchange=render;
  render();
  body.append(header,select,buttons);
}

function station(app,body) {
  const {v}=app, hull=hullOf(v), p=v.player;
  const room=hull.byId.get(p.room), spec=stats(room.part);
  const summary=node('dl');
  function stat(title,value) {
    summary.append(node('dt',title),node('dd',value));
  }
  const f=v.flight, id=room.id;
  stat('Integrity',Math.round(f.health[id]*100)+'%');
  if (spec.crew) stat('Berths',spec.crew);
  if (spec.powerKW) stat('Power demand',number(spec.powerKW,1)+' kW');
  if (spec.outputKW) stat('Rated output',number(spec.outputKW,1)+' kW');
  if (spec.fuelKg) stat('Fuel remaining',number(f.fuelKg[id],1)+' kg');
  if (spec.thrustN) stat('Rated thrust',number(spec.thrustN)+' N');
  if (spec.coolingKW) stat('Cooling',number(spec.coolingKW,1)+' kW');
  if (spec.payloadKg) stat('Payload capacity',number(spec.payloadKg)+' kg');
  if (spec.batteryKWh) stat('Storage capacity',number(spec.batteryKWh,1)+' kWh');
  stat('Dry mass',number(spec.massKg,1)+' kg');
  body.append(node('h3','Deck '+room.deck+' · '+spec.group),node('strong',room.name),summary);
  if (f.health[id]<1 && !p.ring) {
    body.append(button('Repair '+room.name,() => {
      if (app.act('repair',{id})) app.open('module');
    },'tools'));
  }
  if (room.type==='ring') body.append(button(p.ring?'Return to hub':'Ride to gravity deck',() => {
    app.close();
    el('spin').click();
  },'turn'));
  if (room.hatch && app.hasPanel('eva') && !p.ring) {
    body.append(button('EVA · '+compass(room.hatch.normal)+' hatch',() => app.open('eva',{id}),'up'));
  }
  if ((room.type==='science' || spec.control) && app.hasPanel('radio') && v.genesis.colonies.proxima) {
    body.append(button('Proxima radio array',()=>app.open('radio'),'pulse'));
  }
  if ((room.type==='science' || room.id===hull.root) && app.hasPanel('journal')) {
    body.append(button('Field journal · Research',()=>app.open('journal'),'pulse'));
  }
  if (spec.control) body.append(button('Plot course',() => app.open('navigation')));
  if (app.hasPanel('genesis') && ['science','cargo','greenhouse','habitat'].includes(room.type)) {
    body.append(button('Colony operations',() => app.open('genesis')));
  }
  if (app.hasPanel('crew')) body.append(button('Crew assignments',() => app.open('crew',{id})));
  if (room.doors.length) {
    const adjacent=node('div','','directory');
    for (const d of room.doors) {
      const open=!v.closed.includes(d.id);
      adjacent.append(destination(app,hull.byId.get(d.to),compass(d.normal)+(open?'':' · Sealed'),open));
    }
    body.append(node('h3','Connecting doors'),adjacent);
  }
  body.append(button('All rooms',() => app.open('rooms'),'box'));
}

export function installDirectory(app) {
  app.panel('rooms','Deck guide',body => directory(app,body));
  app.panel('module','Module systems',body => station(app,body));
}
