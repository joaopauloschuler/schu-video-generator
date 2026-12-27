import { node, button, number } from './yard-ui.mjs';
import { createLibrary } from './yard-library.mjs';
import { DESTINATIONS, kitAboard } from './universe-voyage.mjs';
import {
  BERTHS, HOLD_LIMIT, MAX_FREIGHTERS, MAX_MONTH, RESOURCES, WORLDS,
  colonyReport, freighterReport, freighterStats, portFuel,
} from './universe-genesis.mjs';
import { duration, forecast, goods, position } from './universe-colony-plans.mjs';
import { block, courseButton, field, hint, labeled, order, picker, row, split, stack, stock, tenderTitle, toggle } from './universe-colony-ui.mjs';
import { atlas, starfield } from './universe-atlas.mjs';

const resources=RESOURCES.map(key=>[key,key==='parts'?'Parts · Components':key[0].toUpperCase()+key.slice(1)]);

export function cargo(ui) {
  const {app,g,render}=ui, world=app.v.here;
  const r=colonyReport(g,world);
  const tender=stack(tenderTitle(g),stock(g),
    hint('Room for '+BERTHS+' settlers and '+HOLD_LIMIT+' units of each resource.'));
  if (!r) {
    tender.append(hint('Transfer cargo and settlers from local orbit.'));
    for (const id of WORLDS) if (g.colonies[id]) tender.append(courseButton(app,id));
    return tender;
  }
  const colony=g.colonies[world];
  if (!g.colonies.proxima) {
    if (!kitAboard(g)) {
      tender.append(node('p','Embark loads the missing supplies and settlers for Proxima b in one trip. Leave at least six residents behind.'),
        order(ui,'Embark for Proxima',{op:'embark'},()=>render('Settlers and landing kit aboard.')));
    } else tender.append(courseButton(app,'proxima'));
  }
  const key=picker('cargoResource','Transfer',[['people','Settlers'],...resources],'ore');
  const quantity=field('cargoAmount','Units',1,HOLD_LIMIT);
  const inputs=[key,quantity];
  const transfer=op=>order(ui,op==='load'?'Load tender':'Unload here',()=>({
    op,...(key.value==='people'?{colonists:quantity.valueAsNumber}:{cargo:{[key.value]:quantity.valueAsNumber}}),
  }),()=>render('Transferred to '+(op==='load'?'landing tender':colony.name)+'.'),{inputs,primary:!!g.colonies.proxima && op==='load'});
  const storage=stack(node('h3',DESTINATIONS[world]+' · Warehouses'),
    node('strong',colony.name+' · '+number(colony.population)+' residents'),stock(g,r),
    hint('Numbers below the stock show monthly change before freight.'),
    row(labeled('Cargo',key),labeled('Units',quantity)),row(transfer('load'),transfer('unload')));
  return split(tender,storage);
}

const laneX=x=>(12+x*76)+'%';

function routeMap(ui) {
  const {g,s,render}=ui;
  const map=block('g-route g-space',starfield());
  for (const world of WORLDS) {
    const end=block('g-planet',atlas(world),node('strong',DESTINATIONS[world]));
    end.dataset.end=world;
    map.append(end);
  }
  const lanes=block('g-lanes');
  const list=stack();
  for (const ship of g.freighters) {
    const {id,name,home,flight}=ship;
    const {status,eta}=freighterReport(g,id);
    const active=s.shipId===id;
    const select=()=>{s.shipId=id;render();};
    const b=toggle('#'+id+'  '+name,active,select);
    b.dataset.freighter=id;
    b.className='g-vessel';
    const destination=flight?.amount?flight.to:home;
    b.append(node('small',status+' · '+DESTINATIONS[destination]+(eta?' in '+duration(eta-g.month):'')));
    list.append(b);
    const pin=toggle('#'+id,active,select);
    pin.className='g-pin';
    pin.title=name+' · '+status;
    const x=position(g,ship).x,prior=s.from?.find(p=>p.id===id);
    pin.style.left=laneX(x);
    if (prior && prior.x!==x && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      pin.animate([{left:laneX(prior.x)},{left:laneX(x)}],{duration:700,easing:'ease-out'});
    }
    lanes.append(block('g-lane',pin));
  }
  map.append(lanes);
  const create=toggle('New freighter · '+g.freighters.length+' / '+MAX_FREIGHTERS,!s.shipId,()=>{s.shipId=null;render();});
  if (g.freighters.length<MAX_FREIGHTERS && s.shipId) list.prepend(create);
  return stack(map,list);
}

function shipyard(ui) {
  const {app,g,s,render}=ui;
  const worlds=WORLDS.filter(key=>g.colonies[key]);
  const local=worlds.includes(app.v.here)?app.v.here:worlds[0];
  s.home??=local;
  const home=picker('freightHome','Assemble at',worlds.map(id=>[id,DESTINATIONS[id]]),s.home,value=>{
    s.home=value;render();
  });
  const library=s.library??=createLibrary();
  const options=[['Swift packet',null],['Flagship · '+app.v.flight.blueprint.name,app.v.flight.blueprint]];
  if (library.draft) options.push(['Draft · '+library.draft.name,library.draft]);
  for (const bp of library.list) options.push(['Shipyard · '+bp.name,bp]);
  const design=picker('freightDesign','Blueprint',options.map(([name],i)=>[i,name]),s.design??0,value=>{
    s.design=Number(value);render();
  });
  const blueprint=options[design.value][1];
  const box=stack(node('h3','Orbital assembly'),row(labeled('Build at',home)),stock(g,colonyReport(g,s.home)),labeled('Shipyard design',design));
  let stats;
  try { stats=freighterStats(blueprint); }
  catch (e) { box.append(hint(e.message,true));return box; }
  const name=field('freightName','Ship name',s.callSign??stats.name);
  name.oninput=()=>s.callSign=name.value;
  const months=g.accord==='exchange'?Math.ceil(stats.months/2):stats.months;
  box.append(hint(stats.capacity+' units · '+duration(months)+' per leg · '+portFuel(g,s.home,stats.fuel)+' fuel round trip'),
    labeled('Vessel name',name),node('strong','Cost · '+goods(stats.cost)),
    order(ui,'Build freighter',()=>({op:'ship',world:s.home,blueprint,name:name.value}),()=>{
      s.shipId=g.freighters.at(-1).id;
      s.callSign=null;
      render('Freighter ready · '+DESTINATIONS[s.home]);
    },{inputs:[name]}));
  if (!g.colonies.proxima) box.append(hint('Found a second settlement to open shipping routes.'));
  return box;
}

function manifest(ui,ship) {
  const {s,g,render}=ui,{name,id,home,flight,order:current,delivered}=ship;
  const to=WORLDS.find(id=>id!==home);
  const {capacity,months,fuel,reason,status,eta}=freighterReport(g,id);
  const box=stack(node('h3',DESTINATIONS[home]+' → '+DESTINATIONS[to]),node('strong',name,'g-subtitle'),
    hint(number(delivered)+' delivered · '+status+(eta?' · '+duration(eta-g.month)+' remaining':'')));
  if (flight?.amount) box.append(node('strong','In transit · '+flight.amount+' '+flight.resource));
  if (reason) box.append(hint(reason,true));
  if (current) {
    box.append(row(node('strong','Every trip · '+current.amount+' '+current.resource),
      order(ui,'Stop route',{op:'stop',id},()=>render(flight?'Order stopped. This trip will finish.':'Order stopped.'),{primary:false})));
  }
  if (g.colonies[to]) {
    const resource=picker('freightResource','Goods',resources,current?.resource??'parts');
    const amount=field('freightAmount','Units per trip',current?.amount??Math.min(32,capacity),capacity);
    const stocks=hint('');
    const update=()=>{
      const key=resource.value;
      stocks.textContent=DESTINATIONS[home]+' · '+g.colonies[home].stock[key]+' '+key+' to '+DESTINATIONS[to]+' · '+g.colonies[to].stock[key]+' stored';
    };
    resource.addEventListener('input',update);
    update();
    box.append(hint(capacity+' max · '+duration(months)+' each way · '+fuel+' fuel per round trip'),
      row(labeled('Goods',resource),labeled('Units',amount)),stocks,
      order(ui,current?'Update route':'Start recurring route',()=>({op:'order',id,to,resource:resource.value,amount:amount.valueAsNumber}),
        ()=>render('Route saved · Loads repeat when supplies and space allow.'),{
          inputs:[resource,amount],
          quote:({report})=>flight?'Applies after the current trip.':report.reason??'First delivery in '+duration(report.eta-g.month)+'.',
        }));
    if ((flight || current) && g.month+months*2<=MAX_MONTH) {
      const next=forecast(g,ship);
      box.append(hint('Forecast in '+duration(next.months)+' · '+next.units+' units delivered · '+next.status));
    }
  } else box.append(hint('Settle Proxima b to open this route.'));
  if (!flight) box.append(order(ui,'Retire freighter',{op:'retire',id},()=>{
    s.shipId=g.freighters[0]?.id??null;render('Freighter retired.');
  },{primary:false,confirm:'Retire '+name+'? No materials will be refunded.'}));
  return box;
}

export function freight(ui) {
  const {s,g}=ui;
  if (s.shipId===undefined || g.freighters.length===MAX_FREIGHTERS && !s.shipId) s.shipId=g.freighters[0]?.id;
  const ship=g.freighters.find(v=>v.id===s.shipId);
  return split(routeMap(ui),ship?manifest(ui,ship):shipyard(ui));
}
