import { CATALOG, SCALES, isSailplane, sockets } from './yard-blueprint.mjs';
import { createDraft } from './yard-draft.mjs';
import { isRoundTripDesign } from './yard-roundtrip.mjs';
import { createLibrary } from './yard-library.mjs';
import { canInspect, createHangar } from './yard-hangar.mjs';
import { populateCatalog } from './yard-catalog-view.mjs';
import { showPart, showReport } from './yard-dashboard.mjs';
import { bindShelf } from './yard-shelf.mjs';
import { bindPointers, bindKeys } from './yard-input.mjs';
import { el, icon, label, number, torqueLegend } from './yard-ui.mjs';

function pressed(id,value) {
  el(id).setAttribute('aria-pressed',String(value));
}

export function createWorkbench() {
  const main = el('workbench'), canvas = el('hangar');
  const library = createLibrary(), draft = createDraft(library);
  const h = createHangar(canvas,draft.bp);
  let active = true, inspecting = false, symmetry = false, balance = false;
  let drawn = draft.bp, shownReport, target, timer;
  const shelf = bindShelf({ draft, library, refresh, change, notice });
  const tabs = [...document.querySelectorAll('button[data-sheet]')];
  const axes = [...document.querySelectorAll('[data-axis]')];
  for (const item of document.querySelectorAll('[data-icon]')) item.prepend(icon(item.dataset.icon));
  for (const close of document.querySelectorAll('[data-close]')) close.onclick = () => close.closest('dialog').close();
  for (const scale of SCALES) el('scale').add(new Option(scale+'×',scale));
  for (let i=0; i<=9; i++) el('stage').add(new Option(i ? 'Release '+i : '0 · Keep',i));

  function notice(message, error = false, duration = 3400) {
    clearTimeout(timer);
    const item = el('notice');
    item.textContent = message;
    item.className = error ? 'error' : '';
    item.hidden = !message;
    if (message && duration) timer = setTimeout(() => { item.hidden = true; },duration);
  }

  function sheet(key) {
    main.dataset.sheet = key;
    for (const tab of tabs) tab.setAttribute('aria-pressed',String(key === tab.dataset.sheet));
  }

  function report(data = draft.report) {
    shownReport = data;
    showReport(data,draft.options.mode,data !== draft.report);
    el('thrustLegend').hidden = !data.thrustN;
    el('liftLegend').hidden = !data.wing;
    el('torqueLegend').textContent = torqueLegend(data);
    if (balance) h.overlay(data);
  }

  function preview(at, force = false) {
    if (!force && (!at && !target || at && at.join() === target?.join())) return;
    target = at;
    el('socket').value = at?.join() || '';
    el('place').disabled = !at;
    const lifted = draft.section?.lifted;
    if (!at && !lifted) {
      h.ghost(null);
      report();
      return notice('');
    }
    const result = draft.preview(at ?? draft.selected.at,symmetry);
    h.ghost(result.part,!result.error);
    report(result.report);
    if (lifted && result.error) el('place').disabled = true;
    if (!at) return notice('');
    if (result.error) return notice(result.error,true,0);
    const r = result.report;
    const state = r.errors[0] || r.warnings[0] || 'Ready';
    notice('XYZ '+at.join(' ')+ ' · '+number(r.massKg)+' kg · '+number(r.cost)+' cr · '+state, !!r.errors.length,0);
  }

  function sectionAction() {
    el('toggleSection').textContent = draft.section.ids.includes(el('sectionBlock').value) ? 'Remove' : 'Include';
  }

  function showSection(group) {
    const { parts, choices, ids, lifted } = group;
    el('sectionCount').textContent = parts.length+(parts.length === 1 ? ' block' : ' blocks')+
      (lifted ? ' lifted · Pivot '+group.id : ' selected');
    const hint = !lifted ? 'Tap neighbours to include or remove them. The amber block is the pivot.' :
      group.sockets.length ? 'Tap a cyan + or choose a cell for the pivot.' : 'No free fit. Rotate or change the pivot.';
    el('sectionHint').textContent = hint+' Symmetry paused.';
    el('liftSection').hidden = lifted;
    el('sectionChoices').hidden = lifted || !choices.length;
    if (!lifted) {
      const list = el('sectionBlock'), previous = list.value;
      list.replaceChildren(...choices.map(p => new Option(
        (ids.includes(p.id) ? '✓ ' : '+ ')+CATALOG[p.type].name+' · '+p.id,p.id)));
      if (choices.some(p => p.id === previous)) list.value = previous;
      sectionAction();
    }
  }

  function populateEdit(part) {
    const { bp, placing, section } = draft;
    const choosing = section && !section.lifted;
    el('edit').classList.toggle('moving',!!section);
    el('installed').replaceChildren(...(section?.parts ?? bp.parts).map(block =>
      new Option(CATALOG[block.type].name+' · '+block.id,block.id)));
    el('installed').value = part.id ?? '';
    el('installed').setAttribute('aria-label',choosing ? 'Section pivot' : 'Select installed part');
    el('installed').hidden = placing === 'add' || !!section?.lifted;
    el('cancel').hidden = !!placing;
    el('pivotLabel').hidden = !choosing;
    el('sectionTool').hidden = el('adjustSection').hidden = !section;
    el('stop').hidden = !placing;
    el('stop').textContent = section ? 'Cancel section move' : 'Cancel placement';
    el('moveSection').hidden = !!placing;
    el('partInfo').hidden = !!section;
    el('editFields').hidden = !!choosing;
    el('look').hidden = el('modify').hidden = !!placing;
    el('placement').hidden = !placing || !!choosing;
    if (section) showSection(section);
    else showPart(part,bp.root);
    if (placing && !choosing) {
      const keys = new Set((section?.sockets ?? sockets(bp)).map(s => s.at.join()));
      el('socket').replaceChildren(new Option('Choose cell',''),...[...keys].map(key => new Option(key.replaceAll(',','  '),key)));
      el('place').disabled = true;
      el('place').textContent = section ? 'Attach' : placing === 'move' ? 'Move' : 'Place';
    }
    label(el('inspect'),inspecting ? 'Return' : canInspect(part.type) ? 'Inside' : 'Inspect');
    el('focus').disabled = inspecting;
    el('root').hidden = part.id === bp.root || !CATALOG[part.type].control;
    el('stage').disabled = el('remove').disabled = part.id === bp.root;
    el('scale').value = part.scale;
    el('stage').value = part.stage;
    axes.forEach((button,i) => {
      const axis = button.dataset.axis.toUpperCase();
      button.title = 'Rotate around '+axis+' (Shift to reverse)';
      label(button,axis+' '+(section?.rotation ?? part.rotation)[i]+'°');
    });
  }

  function render() {
    const { bp, part, placing, section } = draft;
    const lifted = section?.lifted ? section : undefined;
    const visible = lifted?.remainder ?? bp;
    if (visible !== drawn) {
      h.setBlueprint(visible);
      drawn = visible;
    }
    const wing = placing && !section && CATALOG[part.type].pressure ? part : null;
    h.placement(!!placing && (!section || !!lifted),lifted,wing);
    h.select(draft.selected?.id ?? null,lifted ? null : section);
    el('legend').hidden = inspecting || !balance;
    el('count').textContent = bp.parts.length;
    el('undo').disabled = !draft.canUndo;
    el('redo').disabled = !draft.canRedo;
    el('balance').disabled = inspecting;
    el('symmetry').disabled = inspecting || !!section;
    pressed('symmetry',symmetry && !section);
    el('yardCinema').disabled = !!lifted;
    el('mode').value = draft.options.mode;
    el('environment').value = draft.options.environment;
    el('checkEnvironment').textContent = draft.options.environment==='air' ? 'Air checks' : 'Orbit checks';
    el('ionTrial').hidden = !bp.parts.some(p => p.type==='ion') || !draft.report.contra;
    el('roundTripLaunch').hidden = !isRoundTripDesign(bp);
    el('spaceTrial').hidden = !isSailplane(bp) ||
      !(draft.report.solar || draft.report.thermalReactor) || !draft.report.contra;
    const inside = draft.selected ?? bp.parts.find(block => block.id === bp.root);
    const view = canInspect(inside.type) ? 'Interior' : 'Inspect';
    label(el('interior'),inspecting ? 'Back to ship' : placing ? 'Cancel' : view);
    el('interior').title = inspecting || placing ? 'Return to ship (Esc)' : 'Inspect '+CATALOG[inside.type].name+' (I)';
    el('hint').textContent = inspecting ? CATALOG[inside.type].name :
      section && !lifted ? 'Tap to adjust section' :
      placing ? 'Tap a cyan + to attach' : 'Drag to orbit · Tap a part to edit';
    canvas.classList.toggle('placing',!!placing);
    if (part) populateEdit(part);
    preview(null,true);
    shelf.sync();
  }

  function leaveInterior() {
    if (inspecting) h.inspect(null);
    inspecting = false;
  }

  function refresh() {
    leaveInterior();
    sheet('parts');
    render();
    h.frame();
  }

  function select(id) {
    if (draft.section) return editSection(() => draft.toggleSection(id));
    leaveInterior();
    draft.select(id);
    sheet('edit');
    render();
    el('edit').scrollTop = 0;
  }

  function editSection(action) {
    try {
      action();
      leaveInterior();
      sheet('edit');
      render();
      el('edit').scrollTop = 0;
    } catch (error) {
      notice(error.message,true);
    }
  }

  function cancel() {
    if (!inspecting) draft.cancel();
    leaveInterior();
    sheet(draft.selected ? 'edit' : 'parts');
    render();
    notice('');
  }

  function change(action) {
    const at = target;
    leaveInterior();
    try {
      draft.change(action,symmetry);
      if (!draft.part && main.dataset.sheet === 'edit') {
        if (action.op === 'undo' || action.op === 'redo') draft.select(draft.bp.root);
        else sheet('parts');
      }
      render();
      if (at && draft.placing) preview(at);
      else if (action.op !== 'rename') notice('');
    } catch (error) {
      render();
      notice(error.message,true);
    }
  }

  function showTool() {
    sheet('edit');
    el('edit').scrollTop = 0;
    notice('Select a cyan + or choose a grid cell.');
  }

  function begin(type, dragging = false) {
    leaveInterior();
    draft.start(type);
    if (!dragging) sheet('edit');
    render();
    el('edit').scrollTop = 0;
    notice(CATALOG[type].name+' · Choose a cyan +');
  }

  function commit(at) {
    try {
      const section = draft.section;
      draft.place(at,symmetry);
      select(draft.selected.id);
      notice(section ? 'Section attached' : CATALOG[draft.part.type].name+' attached');
    } catch (error) {
      sheet('edit');
      notice(error.message,true);
    }
  }

  function inspect() {
    if (draft.placing || inspecting) return cancel();
    if (!draft.selected) draft.select(draft.bp.root);
    inspecting = true;
    h.inspect(draft.selected.id);
    render();
  }

  const rotate = (axis,turns) => change({op:'rotate',axis,turns});
  for (const tab of tabs) tab.onclick = () => {
    const key = tab.dataset.sheet;
    if (key === 'edit' && !draft.part) select(draft.bp.root);
    else {
      if (key === 'parts') {
        leaveInterior();
        draft.select();
        render();
        notice('');
      }
      sheet(key);
    }
  };
  el('installed').onchange = event => draft.section ?
    editSection(() => draft.pivot(event.target.value)) : select(event.target.value);
  el('moveSection').onclick = () => editSection(() => draft.moveSection());
  el('sectionBlock').onchange = sectionAction;
  el('toggleSection').onclick = () => select(el('sectionBlock').value);
  el('liftSection').onclick = () => editSection(() => draft.liftSection());
  el('adjustSection').onclick = () => editSection(() => draft.adjustSection());
  el('cancel').onclick = el('stop').onclick = cancel;
  el('move').onclick = () => {
    leaveInterior();
    draft.move();
    render();
    showTool();
  };
  el('place').onclick = () => { if (target) commit(target); };
  el('socket').onchange = event => {
    const key = event.target.value;
    preview(key ? key.split(',').map(Number) : null);
  };
  el('inspect').onclick = el('interior').onclick = inspect;
  el('focus').onclick = () => h.focus(draft.selected.id);
  for (const op of ['undo','redo','mirror','root']) el(op).onclick = () => change({ op });
  el('remove').onclick = () => change({ op:'delete' });
  el('scale').onchange = e => change({ op:'resize', scale:Number(e.target.value) });
  el('stage').onchange = e => change({ op:'stage', stage:Number(e.target.value) });
  for (const button of axes) button.onclick = e => rotate(button.dataset.axis,e.shiftKey ? -1 : 1);
  el('symmetry').onclick = () => {
    symmetry = !symmetry;
    pressed('symmetry',symmetry);
    if (target) {
      const at = target;
      preview(null);
      preview(at);
    } else notice(symmetry ? 'Symmetry on · Matching sides edit together' : 'Symmetry off');
  };
  el('balance').onclick = () => {
    balance = !balance;
    pressed('balance',balance);
    h.overlay(balance ? shownReport : null);
    el('legend').hidden = !balance;
  };
  el('help').onclick = () => el('guide').showModal();
  el('frame').onclick = () => { preview(null); h.frame(); };
  el('in').onclick = () => h.zoom(1.25);
  el('out').onclick = () => h.zoom(.8);
  function configure(options) {
    const at = target;
    draft.configure(options);
    render();
    if (at) preview(at);
  }
  for (const key of ['mode','environment']) el(key).onchange = e => configure({[key]:e.target.value});
  const enabled = () => active && !main.hidden && !main.inert;
  bindPointers({ h, draft, active:enabled, begin, select, preview, commit, showTool, cancel });
  bindKeys({ draft, active:enabled, rotate, cancel, commit, target:() => target });
  populateCatalog(h,begin);
  sheet('parts');
  render();
  el('loading').hidden = true;
  main.dataset.ready = 'true';

  return {
    h, canvas, library, main, notice, configure, open:shelf.open,
    get bp() { return draft.bp; },
    get placing() { return draft.placing; },
    get options() { return draft.options; },
    get report() { return draft.report; },
    get active() { return active; },
    setActive(value) {
      active = value;
      h.setActive(value);
    },
  };
}
