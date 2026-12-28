import { createEditor, edit, isSailplane, rotated, starter, validateBlueprint } from './yard-blueprint.mjs';
import { analyze } from './yard-flight.mjs';

function sameDesign(a, b) {
  return a === b || JSON.stringify(a) === JSON.stringify(b);
}

/** Current immutable design, selection and a reversible placement tool. */
export function createDraft(library) {
  let history = createEditor(library.draft ?? starter());
  let selected = null, pending = null, origin = null, report;
  let options = { mode:'creative', environment:isSailplane(history.blueprint) ? 'air' : 'orbit' };
  const current = () => history.blueprint;
  const byId = id => current().parts.find(part => part.id === id);

  function update() {
    if (!byId(selected)) selected = null;
    report = analyze(current(), options);
    library.saveDraft(current());
  }

  function open(bp, pristine = false) {
    history = createEditor(validateBlueprint(bp));
    if (isSailplane(current())) options.environment = 'air';
    origin = pristine ? current() : null;
    selected = pending = null;
    update();
  }

  function select(id = null) {
    if (id && !byId(id)) throw new Error('Choose an installed part.');
    selected = id;
    pending = null;
  }

  function command(at, mirror) {
    if (!pending) throw new Error('Select a part to place.');
    return { ...pending, at, mirror };
  }

  const savedDesign = () => library.list.find(bp => bp.id === current().id);
  if (!library.draft) origin = current();
  // Recognize a restored, untouched starter even after a browser refresh.
  else if (!savedDesign()) {
    const initial = starter();
    if (sameDesign({ ...initial, id:current().id }, current())) origin = current();
  }
  update();

  return {
    get bp() { return current(); },
    get options() { return { ...options }; },
    get report() { return report; },
    get named() { return sameDesign(savedDesign(), current()); },
    get dirty() { return !sameDesign(savedDesign() ?? origin, current()); },
    get canUndo() { return history.canUndo; },
    get canRedo() { return history.canRedo; },
    get selected() { return byId(selected); },
    get placing() { return pending?.op; },
    get part() { return pending?.op === 'add' ? pending : byId(selected); },
    open, select,
    save() {
      library.save(current());
      origin = null;
    },
    configure(next) {
      options = { ...options, ...next };
      report = analyze(current(), options);
    },
    start(type) {
      selected = null;
      pending = { op:'add', type, scale:1, stage:0, rotation:[0,0,0] };
    },
    move() {
      if (!selected) throw new Error('Choose an installed part to move.');
      pending = { op:'move', id:selected };
    },
    cancel() {
      if (pending) pending = null;
      else selected = null;
    },
    preview(at, mirror) {
      const part = { ...this.part, at };
      try {
        const bp = edit(current(), command(at, mirror));
        return { part, report:analyze(bp, options) };
      } catch (error) {
        return { part, error:error.message };
      }
    },
    place(at, mirror) {
      const index = current().parts.length;
      const next = history.apply(command(at, mirror));
      if (pending.op === 'add') selected = next.parts[index].id;
      pending = null;
      update();
    },
    change(action, mirror = false) {
      const { op } = action;
      if (op === 'undo' || op === 'redo') {
        pending = null;
        history[op]();
      } else if (op !== 'rename' && pending?.op === 'add') {
        if (op === 'rotate') pending.rotation = rotated(pending, action.axis, action.turns);
        else if (op === 'resize') pending.scale = action.scale;
        else if (op === 'stage') pending.stage = action.stage;
        else throw new Error('Place the part first.');
        return;
      } else {
        history.apply({ ...action, id:selected, mirror });
      }
      update();
    },
  };
}
