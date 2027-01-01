import { voyageFleet } from './yard-voyage-fleet.mjs';
import { inspectFlight } from './yard-flight.mjs';
import { approachPilot, convoy, incoming } from './yard-convoy.mjs';
import { approachPanel } from './yard-approach.mjs';
import { outfit } from './yard-outfit.mjs';
import { button, el, node, number } from './yard-ui.mjs';
import { ask } from './yard-shelf.mjs';

function state(ship,fleet) {
  const { mount,target,flight } = ship;
  if (mount) return mount.kind==='dock' ? 'Docked' : 'Stowed';
  if (flight.eva) return 'EVA';
  if (target) return 'Approaching '+fleet.get(target.targetId).name;
  if (incoming(fleet,ship)) return 'Receiving a ship';
  return flight.result || 'Free flight';
}

function instruments(ship) {
  const f = ship.flight, report = inspectFlight(f);
  const damaged = Object.values(f.health).filter(value => value<1).length;
  const grid = node('div','','vessel-stats');
  const cells = [
    ['Mass',number(report.massKg)+' kg'], ['Fuel',number(report.fuelKg,1)+' kg'],
    ['Mounted',number(report.loadKg)+' kg'], ['Blocks',f.blueprint.parts.length],
    ['Damaged',damaged], ['Flight time',number(f.elapsed)+' s'],
  ];
  for (const [key,value] of cells) {
    const cell = node('div');
    cell.append(node('small',key),node('b',value));
    grid.append(cell);
  }
  return grid;
}

/** Install the persistent fleet in the hangar and on the shared flight deck. */
export function installOrbit(yard,deck) {
  const {session} = yard;
  const fleet = voyageFleet(session);
  const modal = el('fleetDialog'), details = el('vesselDetails'), status = el('fleetStatus');
  let selected, refitting, refreshFlight;
  const controls = { fleet,yard,action,fly,refresh };

  function notice(text,error=false) {
    if (deck.active) return deck.active.notice(text,error);
    if (!modal.open) return yard.notice(text,error);
    status.textContent = text;
    status.className = error ? 'error' : 'ready';
  }

  function action(id,text,callback,icon) {
    const item = button(text,async () => {
      try { await callback(); }
      catch (error) {
        if (fleet.failed && modal.open) show();
        notice(error.message,true);
      }
    },icon);
    if (id) item.id = id;
    return item;
  }

  function refresh(ship,message='') {
    yard.refreshVoyage?.();
    if (deck.active) refreshFlight();
    else show(ship);
    if (message) notice(message);
  }

  function fly(ship,carrier=null) {
    fleet.guard();
    if (deck.active && !deck.active.options.fleet) throw new Error('Return to the hangar first.');
    if (ship.mount?.kind==='cargo') throw new Error('Launch the craft from its carrier first.');
    const pilot = approachPilot(fleet,ship);
    if (pilot && pilot!==ship) throw new Error('End the approach before taking control.');
    modal.close();
    details.replaceChildren();
    deck.exit();
    selected = ship;
    const group = convoy(fleet,ship,carrier);
    let run;
    const { flight } = ship;
    const formation = group.nearby().length>0;
    let reading, nextUpdate=0, target, thrust;

    function populate(s) {
      const { panel } = s;
      panel.classList.remove('approaching');
      panel.replaceChildren();
      target = ship.target;
      reading = null;
      const manage = action('manageFleet','Manage fleet',() => { deck.exit(); show(ship); },'folder');
      if (target) {
        const cancel = () => {
          try { fleet.cancel(ship.id); }
          catch (error) { s.notice(error.message,true,0); return; }
          group.assist(false);
          s.setView('chase');
          populate(s);
          s.showContext(false);
          s.notice('Approach ended');
        };
        reading = approachPanel(s,ship,fleet.get(target.targetId),group,manage,cancel);
        reading(fleet.guidance(ship.id));
        nextUpdate=0;
      } else {
        panel.append(node('h3',ship.location),manage);
        outfit(panel,ship,controls);
      }
      panel.scrollTop = 0;
    }

    const active = deck.start(flight,{
      title:ship.name, label:'Fleet', context:'Fleet', paused:!!ship.mount,
      view:formation ? 'formation' : 'chase', locked:() => !!ship.mount || run?.failed || fleet.failed,
      start(s) {
        run=s.options.fleet=fleet.begin(group.checkpoint);
        s.panel.classList.add('orbit-panel');
        refreshFlight = () => populate(s);
        populate(s);
        if (flight.eva || (!ship.target && !ship.mount && !fleet.children(ship.id).length)) s.showContext(false);
      },
      step:group.step,
      nearby:group.nearby,
      action(s,name) {
        group.checkpoint();
        if (['stage','eva','board','repair'].includes(name)) populate(s);
      },
      frame(s) {
        if (run.failed || fleet.failed) return;
        if (target!==ship.target) populate(s);
        if (!reading) return;
        if (flight.elapsed>=nextUpdate) {
          nextUpdate=flight.elapsed+.08;
          const info = fleet.guidance(ship.id);
          reading(info);
          thrust=info.controls;
        }
        if (group.assisted) s.input=thrust;
      },
      exit(s) {
        fleet.end();
        s.panel.classList.remove('orbit-panel','approaching');
        refreshFlight = null;
      },
    });
    if (carrier) active.notice('Released from '+carrier.name+' · Brake to stop drift');
  }

  async function openRefit(ship) {
    if (!await yard.open(ship.flight.blueprint)) return;
    refitting = ship;
    yard.configure({ environment:'orbit', mode:ship.flight.mode });
    modal.close();
    yard.notice('Refitting '+ship.name+' · Return to Fleet to apply changes.',false,6500);
  }

  function vessel(ship) {
    const { id,flight } = ship;
    const summary = node('section','','vessel-summary');
    const tools = node('section','','vessel-operations');
    const pilot = approachPilot(fleet,ship);
    summary.append(node('strong',ship.name),node('p',ship.location+' · '+flight.mode),
      node('p',state(ship,fleet),'ready'),instruments(ship));
    const issue = fleet.issue();
    if (issue) {
      tools.append(node('p',issue,'warn'));
      details.replaceChildren(summary,tools);
      return;
    }
    if (pilot && pilot!==ship) {
      tools.append(node('h3',ship.mount ? 'Approach in progress' : 'Incoming'),node('strong',pilot.name),
        action('flyArrival','Pilot visitor',() => fly(pilot),'focus'),
        action('stopArrival','End approach',() => {
          fleet.cancel(pilot.id);
          show(ship);
        }));
    } else {
      if (!ship.mount) {
        const resume = action('resumeFleet',flight.result ? 'Inspect' : ship.target ? 'Resume approach' : 'Fly vessel',() => fly(ship),'up');
        resume.className = 'primary';
        tools.append(resume);
      }
      outfit(tools,ship,controls);
    }
    const clear = !ship.mount && !fleet.children(id).length;
    if (clear && !pilot && !flight.eva && flight.environment==='orbit') {
      const reason=fleet.transferIssue(ship);
      if (reason) summary.append(node('p',reason));
      else summary.append(action('makeFlagship','Make flagship',async ()=>{
        const owner=session.voyage;
        const message='Take command of “'+ship.name+'” and park “'+owner.flight.blueprint.name+
          '” in Fleet. Both ships keep their stores and damage. Crew take new stations or support the ship remotely.';
        if (!await ask('Switch voyage ships?',message,'Make flagship')) return;
        const parked=fleet.exchange(id,owner);
        if (refitting===ship) refitting=null;
        refresh(parked,ship.name+' is now your flagship. Close Fleet and choose Universe or Continue.');
      },'orbit'));
      if (ship===refitting && yard.bp.id===flight.blueprint.id) {
        const apply = action('applyRefit','Apply refit · 1 month',() => {
          fleet.refit(id,yard.bp);
          refitting = null;
          refresh(ship,'Refit complete · '+ship.name);
        },'tools');
        apply.className = 'primary';
        summary.append(apply,node('p','Fit the current draft to this vessel. Matching blocks keep fuel and damage.'));
      } else summary.append(action('refit','Refit in editor',() => openRefit(ship),'tools'));
    }
    summary.append(action('renameVessel','Rename',async () => {
      const name = await ask('Rename vessel',ship.name,'Rename',ship.name);
      if (name!==false) show(fleet.rename(id,name));
    },'pen'));
    if (clear && !pilot && !flight.eva) {
      const retire = action('retire','Retire vessel',async () => {
        if (!await ask('Retire this vessel?','Permanently remove “'+ship.name+'” and its flight record.','Retire')) return;
        fleet.retire(id);
        if (ship===refitting) refitting = null;
        show();
      },'trash');
      retire.className = 'danger';
      summary.append(retire);
    }
    details.replaceChildren(summary,tools);
  }

  function show(ship=selected) {
    if (deck.active) return;
    const list = fleet.list;
    selected = list.includes(ship) ? ship : list[0];
    const roster = el('vesselList');
    roster.replaceChildren(...list.map(entry => {
      const item = action('',entry.name,() => show(entry));
      item.dataset.vessel = entry.id;
      item.setAttribute('aria-pressed',entry===selected);
      item.append(node('small',state(entry,fleet)+' · '+entry.location));
      return item;
    }));
    const picker = el('vesselPicker');
    picker.replaceChildren(...list.map(entry => new Option(entry.name+' · '+state(entry,fleet),entry.id)));
    if (selected) {
      picker.value = selected.id;
      vessel(selected);
    } else details.replaceChildren();
    el('fleetCount').textContent = 'Vessels · '+list.length;
    el('fleetRoster').hidden = !selected;
    el('fleetDraft').textContent = yard.bp.name;
    el('fleetMode').textContent = el('mode').selectedOptions[0].textContent;
    const current=session.voyage, issue=fleet.issue();
    const info=el('fleetSaved');
    info.textContent=issue || 'Flagship · '+current.flight.blueprint.name+
      ' · Choose a free orbital ship to switch. Commission adds a new vessel in one month.';
    info.className=issue ? 'warn' : '';
    if (!fleet.blocked() && current.operations.active) {
      info.append(' ',action('parkForFleet','Park '+current.operations.active.id,()=>{
        fleet.park(current);
        refresh(ship);
      }));
    }
    commission.disabled=!!issue;
    for (const item of el('fleetStarts').children) item.disabled=!!issue;
    status.textContent = '';
    if (!modal.open) modal.showModal();
    roster.querySelector('[aria-pressed=true]')?.scrollIntoView({block:'nearest'});
  }

  el('vesselPicker').onchange = e => show(fleet.get(e.target.value));
  const open = action('fleet','Fleet',() => show(),'folder');
  open.setAttribute('aria-haspopup','dialog');
  el('yardActions').prepend(open);
  const commission = action('commission','Commission',() => {
    const ship = fleet.launch(yard.bp,yard.options);
    refresh(ship,'Commissioned '+ship.name);
  },'plus');
  commission.className = 'primary';
  el('commissionRow').append(commission);
  for (const [kind,title,hint] of [
    ['station','Station approach','Tug and station at 12 m · 1 month'],
    ['carrier','Loaded carrier','Carrier with a stowed tug · 1 month'],
  ]) {
    const start = action('',title,() => fly(fleet.start(kind,yard.options.mode)));
    start.dataset.fleetStart = kind;
    start.append(node('small',hint));
    el('fleetStarts').append(start);
  }
  window.addEventListener('storage',()=>{ if (modal.open && session.store.issue()) show(); });
  return fleet;
}
