import { node, button } from './yard-ui.mjs';
import { calendar } from './universe-bearing.mjs';
import { DESTINATIONS, objective, kitAboard, previewOrder } from './universe-voyage.mjs';
import { SITES, WORLDS, KIT, prospects } from './universe-genesis.mjs';
import { atlas, starfield } from './universe-atlas.mjs';
import { duration, goods, project, snapshot, elapsed } from './universe-colony-plans.mjs';
import { courseButton, field, block, hint, order, stack, split, stock, tenderTitle, toggle, labeled } from './universe-colony-ui.mjs';
import { settlement } from './universe-districts.mjs';
import { cargo, freight } from './universe-logistics.mjs';

function prospect(ui) {
  const {app,s,g,render}=ui;
  const rocks=prospects(g,app.v.here);
  const chosen=rocks.find(r=>r.id===s.rock)??rocks[0];
  const chart=block('g-chart g-space',starfield());
  chart.dataset.rocks=rocks.length;
  rocks.forEach(({id,name,seams},index)=>{
    const b=toggle(name,chosen.id===id,()=>{s.rock=id;render();});
    b.dataset.rock=id;
    b.dataset.chartIndex=index;
    b.className='g-rock';
    b.replaceChildren(atlas(id),node('strong',name),node('span',seams?'Surveyed':'Uncharted'));
    chart.append(b);
  });
  const {id:rock,name,seams}=chosen;
  const side=stack(node('h3',DESTINATIONS[app.v.here]+' · Local survey'),node('strong',name,'g-title'));
  if (!seams) {
    side.append(node('p','Scan the asteroid to locate mineral seams. Each mining trip takes time and brings the yield back to the landing tender.'));
    const scan=order(ui,'Scan '+name,{op:'scan',rock},()=>render('Survey complete · Choose a seam to mine.'));
    scan.firstChild.dataset.scan=rock;
    side.append(scan);
  } else {
    seams.forEach(({name,months,remaining,yield:load},seam)=>{
      const cmd={op:'mine',rock,seam}, check=previewOrder(app.v,cmd);
      const mine=button('Mine '+name,()=>{
        const before=snapshot(g);
        if (app.act('genesis',{command:cmd})) render('Loaded '+goods(load)+' · '+elapsed(before,g));
      });
      mine.dataset.mine=seam;
      mine.disabled=!check.ok;
      mine.className='option';
      mine.append(node('small',goods(load)+'   /   '+duration(months)+'   /   '+remaining+(remaining===1?' trip left':' trips left')));
      mine.setAttribute('aria-label',mine.title+' · '+mine.lastChild.textContent);
      if (!g.colonies.mars && g.hold.ore<KIT.ore && load.ore && check.ok && !side.querySelector('.primary')) mine.classList.add('primary');
      side.append(mine);
      if (!check.ok) side.append(hint(check.reason,true));
    });
  }
  if (!g.colonies.mars && kitAboard(g)) {
    side.append(hint('Landing kit complete.'));
    if (app.v.here==='mars') side.append(button('Choose landing site',()=>ui.go('mars')));
    else side.append(courseButton(app,'mars'));
  } else if (!g.colonies.mars) {
    side.append(hint('Collect '+(KIT.ore-g.hold.ore)+' more ore to settle Mars.'));
  } else {
    side.append(button('Manage tender cargo',()=>ui.go('cargo'),'box'));
  }
  return split(chart,side);
}

function landing(ui,world) {
  const {app,s,g,render}=ui;
  const sites=SITES[world], chosen=s.site??Object.keys(sites)[0];
  const chart=block('g-chart g-terrain',atlas(world));
  const input=field('settlementName','Settlement name',s.name??sites[chosen].name);
  input.oninput=()=>s.name=input.value;
  Object.entries(sites).forEach(([key,site],i)=>{
    const b=toggle(site.name,key===chosen,()=>{
      s.site=key;
      render();
    });
    b.dataset.site=key;
    b.dataset.chartIndex=i;
    b.className='g-site';
    b.append(node('span','+'+goods(site.output)+' / mo'));
    b.setAttribute('aria-label',site.name+' · +'+goods(site.output)+' per month');
    chart.append(b);
  });
  const found=order(ui,'Found settlement',()=>({op:'found',site:chosen,name:input.value}),()=>{
    s.name=s.site=null;
    Object.assign(s,project(g,world));
    render(g.colonies[world].name+' founded · Build your first orbital factory.');
  },{inputs:[input]});
  const side=stack(node('h3',DESTINATIONS[world]+' · Landing site'),
    node('strong',sites[chosen].name,'g-title'),
    hint('+'+goods(sites[chosen].output)+' every month'),
    node('p','Choose a site on the map. The settlers and supplies shown below establish your hub and seed its warehouses.'),
    labeled('Name the settlement',input),found);
  if (!kitAboard(g)) side.append(button('Find more ore',()=>ui.go('survey')));
  return split(chart,side);
}

function clock(ui) {
  const {g,s,render,app}=ui;
  const bar=block('g-clock',node('time',calendar(g.month)));
  if (g.colonies.mars) {
    const group=block('g-period',node('span','Advance'));
    for (const months of [1,12,120,1200]) {
      const b=button('+'+duration(months),()=>{
        const before=snapshot(g);
        if (app.act('genesis',{command:{op:'advance',months}})) {
          if (s.page==='freight') s.from=before.positions;
          render(elapsed(before,g));
        }
      },null,'Advance all settlements by '+duration(months));
      b.dataset.months=months;
      group.append(b);
    }
    bar.append(group);
  }
  return bar;
}

function consoleView(app,body,data={}) {
  const {v}=app,{genesis:g,here}=v;
  if (v.transit || v.incident || v.flight.eva) {
    const next=objective(v);
    body.append(node('p',previewOrder(v,{op:'advance',months:1}).reason),
      button(next.title,()=>app.open(next.panel,next)));
    return;
  }
  const survey=prospects(g,here).length>0;
  const pages={};
  if (survey) pages.survey='Survey';
  for (const world of WORLDS) if (g.colonies[world] || world===here) pages[world]=DESTINATIONS[world];
  if (!Object.keys(pages).length) {
    const next=objective(v);
    body.append(node('p','Survey asteroids for ore and take a landing kit to Mars.'),
      courseButton(app,next.to),tenderTitle(g),stock(g));
    return;
  }
  const command=data.command??objective(v).command;
  const initial=command?.rock && survey?'survey':pages[here]?here:survey?'survey':pages.proxima?'proxima':'mars';
  const s={rock:command?.rock};
  const ui={app,g,s,render,go};
  function go(page) {
    s.page=page;
    if (g.colonies[page]) Object.assign(s,project(g,page));
    render();
    body.scrollTop=0;
  }
  function render(message) {
    const page=s.page;
    if (g.colonies.mars) Object.assign(pages,{cargo:'Cargo',freight:'Freight'});
    const nav=block('g-pages');
    for (const [key,title] of Object.entries(pages)) {
      const b=toggle(title,key===page,()=>go(key));
      b.dataset.genesis=key;
      nav.append(b);
    }
    body.replaceChildren(block('g-navigation',nav,clock(ui)));
    if (page==='freight') body.append(freight(ui));
    else if (page==='cargo') body.append(cargo(ui));
    else if (g.colonies[page]) body.append(settlement(ui,page));
    else {
      body.append(page==='survey'?prospect(ui):landing(ui,page),tenderTitle(g),stock(g));
    }
    s.from=null;
    if (message) app.notice(message,false,4600);
  }
  const start=pages[data.world]?data.world:initial;
  s.page=start;
  if (g.colonies[start]) {
    Object.assign(s,project(g,start));
    if (command?.op==='build' && start===here) Object.assign(s,{type:command.type,plot:command.plot});
    if (command?.op==='embark' && start===here) s.plot=12;
  }
  render();
}

/** Cities can register a 'surface' panel receiving {world} to visit the local settlement. */
export function installColonies(app) {
  app.panel('genesis','Genesis',(body,data)=>consoleView(app,body,data),{nav:true,wide:true,icon:'balance'});
}
