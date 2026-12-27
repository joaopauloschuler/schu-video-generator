import { node, button, number } from './yard-ui.mjs';
import { kitAboard, DESTINATIONS, previewOrder } from './universe-voyage.mjs';
import {
  ACCORDS, BUILDINGS, DEPOT_LIMIT, GREEN, PLOTS, PHASES, SITES, SETTLERS,
  colonyReport, plotOutput,
} from './universe-genesis.mjs';
import { atlas, miniature, starfield } from './universe-atlas.mjs';
import { duration, freePlot, goods, project, signed } from './universe-colony-plans.mjs';
import { block, courseButton, field, hint, order, picker, row, split, stack, stock, toggle } from './universe-colony-ui.mjs';

function plots(ui,world) {
  const {g,s,render}=ui, colony=g.colonies[world];
  const land=block('g-plots',atlas(world));
  const orbit=block('g-orbit g-space',starfield(),node('span','Orbit'));
  for (const {id,orbit:space,bonus} of PLOTS) {
    const current=colony.buildings.find(b=>b.plot===id);
    const marker=bonus?Object.keys(BUILDINGS[bonus].output)[0]:null;
    const label=(space?'Orbit '+(id-24):'Plot '+(id+1))+' · '+(current?.name??(bonus?BUILDINGS[bonus].name+' bonus':'Free'));
    const b=toggle(label,s.plot===id,()=>{
      s.plot=id;
      if (!current) {
        if (space) s.type='factory';
        else s.type=bonus??(s.type==='factory'?'habitat':s.type);
      }
      render();
    });
    b.dataset.plot=id;
    b.replaceChildren();
    if (current) {
      b.className='g-built';
      b.append(miniature(current.type));
    } else if (marker) {
      b.className='g-rich';
      b.textContent='+'+marker;
    } else b.textContent='+';
    (space?orbit:land).append(b);
  }
  return block('g-map',orbit,land);
}

function effect(type,plot) {
  const spec=BUILDINGS[type];
  const effects=[signed(spec.power)+' power'];
  if (spec.beds) effects.push('+'+spec.beds+' beds');
  if (spec.output) effects.push('+'+goods(plotOutput(type,plot))+' / mo');
  if (spec.input) effects.push('Uses '+goods(spec.input)+' / mo');
  if (spec.effect) effects.push(spec.effect);
  return hint(effects.join(' · '));
}

function inspect(ui,world) {
  const {s,g,render}=ui, colony=g.colonies[world], plot=PLOTS[s.plot];
  const current=colony.buildings.find(b=>b.plot===plot.id);
  const side=stack(node('h3',(plot.orbit?'Orbital berth '+(plot.id-24):'Surface plot '+(plot.id+1))));
  if (current) {
    const {type,name}=current;
    side.append(node('strong',name,'g-subtitle'),effect(type,plot.id));
    const hub=type==='hub';
    const rename=node('details');
    const fieldName=field('newName','New name',hub?colony.name:name);
    rename.append(node('summary',hub?'Rename settlement':'Rename structure'),row(fieldName,
      order(ui,'Rename',()=>({op:'rename',world,plot:hub?undefined:plot.id,name:fieldName.value}),()=>render('Name updated.'),{inputs:[fieldName],primary:false})));
    side.append(rename);
    if (!hub) side.append(order(ui,'Dismantle',{op:'dismantle',world,plot:plot.id},()=>{
      s.type=type;render(name+' dismantled.');
    },{primary:false,confirm:'Dismantle '+name+'? Construction costs will not be refunded.'}));
    if (type==='factory') side.append(button('Assemble freighter',()=>{s.home=world;s.shipId=null;ui.go('freight');}));
    return side;
  }
  const list=Object.entries(BUILDINGS).filter(([type])=>type!=='hub');
  const select=picker('structure','Structure',list.map(([type,spec])=>[type,spec.name]),s.type,type=>{
    if (!!BUILDINGS[type].orbit!==plot.orbit) {
      const moved=freePlot(colony,type);
      if (moved==null) {
        ui.app.notice('No available '+(plot.orbit?'surface plots.':'orbital berths.'),true);
        select.value=s.type;
        return;
      }
      s.plot=moved;
    }
    s.type=type;
    render();
  });
  const spec=BUILDINGS[s.type];
  side.append(select);
  if (plot.bonus) side.append(hint('+50% yield for '+BUILDINGS[plot.bonus].name+' here (rounded up).'));
  side.append(effect(s.type,s.plot),node('strong','Cost · '+goods(spec.cost)));
  const command={op:'build',type:s.type,plot:s.plot,world};
  const priority=ui.app.v.here===world && !g.colonies.proxima && (kitAboard(g) || previewOrder(ui.app.v,{op:'embark'}).ok);
  side.append(order(ui,'Build '+spec.name,command,()=>{
    Object.assign(s,project(g,world));
    render(spec.name+' online · '+colony.name);
  },{primary:!priority}));
  return side;
}

function biosphere(r) {
  const percent=r.progress===GREEN?100:Math.floor(r.progress*100/GREEN);
  const track=block('g-phases');
  for (const [index,phase] of PHASES.entries()) {
    const milestone=node('span');
    milestone.title=phase.name+' · +'+phase.beds+' beds'+(phase.at?' · '+goods(phase.output)+' / mo':'');
    if (index<=r.phase) milestone.className='g-complete';
    track.append(milestone);
  }
  const bar=node('progress');
  bar.max=GREEN;
  bar.value=r.progress;
  bar.setAttribute('aria-label','Terraforming');
  track.prepend(bar);
  const message=!r.nextStage?'Terraforming complete · +360 beds':
    !r.counts.climate && !r.climate?'Terraform with a climate array, mirrors or a Dyson beam.':
    r.blocked.length?'Array needs '+r.blocked.join(' and ')+' · +'+r.climate+' / mo':
    r.nextStage+' in ~'+duration(r.monthsToStage)+' at this rate';
  return block('g-climate',node('strong',r.stage+' · '+percent+'%'),track,hint(message,r.blocked.length>0));
}

function logistics(ui,world,r) {
  const {app,g,render}=ui;
  const box=stack();
  if (world==='proxima' && r.counts.observatory && app.hasPanel('radio')) {
    const radio=button(app.v.upgrades.ember?'Radio log':'Signal detected · Tune array',()=>app.open('radio'),'pulse');
    radio.id='arraySignal';
    box.append(radio);
  }
  if (app.v.here===world && !g.colonies.proxima) {
    if (kitAboard(g)) box.append(courseButton(app,'proxima'));
    else if (previewOrder(app.v,{op:'embark'}).ok) {
      box.append(order(ui,'Embark '+SETTLERS+' settlers for Proxima',{op:'embark'},()=>render('Landing kit and settlers aboard.')));
    } else if (r.counts.factory) {
      box.append(hint('Advance a year to stock the landing kit. Check Cargo for shortages.'));
    }
  }
  return box;
}

export function settlement(ui,world) {
  const {app,g}=ui;
  const colony=g.colonies[world], r=colonyReport(g,world);
  const local=world===app.v.here;
  const title=stack(node('strong',colony.name,'g-title'),hint(SITES[world][colony.site].name+' · '+(local?'Local':'Remote')));
  const head=block('g-colony',title,block('g-facts',
    node('strong',number(r.population)+' / '+number(r.beds)+' beds'),
    hint(signed(r.change)+' people / mo',r.change<0),
    node('strong',r.freePower+' / '+r.power+' power free'),
    hint(number(r.districts)+(r.districts===1?' district':' districts'))));
  if (local && app.hasPanel('surface')) {
    const visit=button('Visit city',()=>app.open('surface',{world}),'eye');
    visit.dataset.visit=world;
    head.append(visit);
  } else if (!local) {
    head.append(button('Fly to '+DESTINATIONS[world],()=>app.open('navigation',{to:world})));
  }
  const works=block('g-works');
  const port=button('Station & elevator',()=>app.open('port',{world}),'balance');
  port.dataset.port=world;
  const stellar=button('Comets, mirrors & swarm',()=>app.open('stellar',{world}),'focus');
  stellar.dataset.stellar=world;
  works.append(port,stellar);
  if (r.stellar.next) works.append(hint('Engineering milestone in '+duration(r.stellar.next-g.month)));
  if (r.port.next) works.append(hint('Next module in '+duration(r.port.next-g.month)));
  else if (r.port.core) works.append(hint(r.port.modules.length+' online · +'+r.port.beds+' beds · +'+r.port.power+' power'));
  const panel=stack(head,works,stock(g,r));
  const details=node('details');
  details.append(node('summary','Warehouses · '+DEPOT_LIMIT+' each · Monthly change before freight'),
    node('p','Consumes '+r.need+' food and '+r.need+' oxygen each month. '+r.runs+' of '+(r.counts.factory??0)+' factories running. Site produces +'+goods(SITES[world][colony.site].output)+' / mo.'),
    node('p','Growth needs beds, food and oxygen. A year of stored surplus also supports new residents. Factories pause when ore or storage runs out.'));
  if (goods(r.incoming)) details.append(node('p','Inbound · '+goods(r.incoming)));
  if (g.accord!=='none') details.append(node('p',ACCORDS[g.accord].effect));
  panel.append(details);
  if (r.shortages.length) panel.append(hint('Residents at risk · Supply '+r.shortages.join(' and ')+'.',true));
  else if (r.population===r.beds && !r.change) panel.append(hint('Housing full · Build a habitat to grow.'));
  const map=stack(plots(ui,world),hint('Select a plot to build or inspect. Marked sites boost output.'));
  const side=stack(logistics(ui,world,r),inspect(ui,world),biosphere(r));
  panel.append(split(map,side));
  return panel;
}
