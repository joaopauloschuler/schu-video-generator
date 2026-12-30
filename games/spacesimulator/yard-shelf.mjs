import { exportBlueprint, importBlueprint, MAX_JSON_LENGTH, newBlueprint, starter } from './yard-blueprint.mjs';
import { button, download, el, node } from './yard-ui.mjs';

export function ask(question, detail, action, name = '') {
  const dialog = el('decision'), input = el('newName');
  el('question').textContent = question;
  el('explanation').textContent = detail;
  el('accept').className = name ? 'primary' : 'danger';
  el('accept').textContent = action;
  input.value = name;
  input.disabled = input.hidden = !name;
  dialog.returnValue = '';
  dialog.querySelector('form').onsubmit = e => {
    e.preventDefault();
    dialog.close('accept');
  };
  dialog.showModal();
  if (name) input.select();
  return new Promise(resolve => {
    dialog.onclose = () => resolve(dialog.returnValue === 'accept' ? (name ? input.value : true) : false);
  });
}

/** Bind the device library. Ask before replacing the one autosave slot. */
export function bindShelf({ draft, library, refresh, change, notice }) {
  const modal = el('blueprints'), status = el('libraryNotice'), title = el('name');
  const storageWarning = 'Session only. Export a file to keep your work.';
  const report = (message, error = false) => {
    status.textContent = message;
    status.className = error ? 'error' : '';
  };

  function sync() {
    title.value = draft.bp.name;
    el('storage').textContent = !library.saved ? storageWarning : draft.named ? 'Saved to library' : 'Draft autosaved';
    el('storage').className = library.saved ? '' : 'warn';
  }

  async function open(next, pristine = false, settings) {
    if (draft.dirty && !await ask('Replace current draft?', 'Your changes to “'+draft.bp.name+'” will be lost. Cancel to save or export first.', 'Discard changes')) return false;
    const bp = typeof next === 'function' ? next() : next;
    draft.open(bp,pristine);
    if (settings) draft.configure(settings);
    modal.close();
    refresh();
    notice('Opened '+bp.name);
    return true;
  }

  function action(fn, message) {
    return async () => {
      try {
        if ((await fn()) === false) return;
        sync();
        if (modal.open) render(message);
      } catch (error) { report(error.message,true); }
    };
  }

  function render(message = '') {
    const entries = library.list.map(bp => {
      const active = bp.id === draft.bp.id;
      const card = node('div','','library-item');
      const openSaved = button(bp.name,action(() => open(bp)));
      openSaved.append(node('small',bp.parts.length+' parts'+(active ? ' · Current design' : '')));
      const duplicate = action(() => library.copy(bp.id),'Copy saved.');
      const rename = action(async () => {
        const name = await ask('Rename blueprint',bp.name,'Rename',bp.name);
        if (name === false) return false;
        library.rename(bp.id,name);
        if (active) change({ op:'rename', name });
      },'Blueprint renamed.');
      const remove = action(async () => {
        const message = 'Remove “'+bp.name+'” from your library?'+(active ? ' Your current draft stays open.' : '');
        if (!await ask('Delete saved blueprint?',message,'Delete')) return false;
        library.delete(bp.id);
        if (active) library.saveDraft(draft.bp);
      },'Saved design deleted.');
      card.append(openSaved,button('',duplicate,'copy','Duplicate '+bp.name),
        button('',rename,'pen','Rename '+bp.name),button('',remove,'trash','Delete '+bp.name));
      return card;
    });
    el('saved').replaceChildren(...(entries.length ? entries : [node('p','Use Save to keep a named copy of this draft.')]));
    report(library.saved ? message || 'Export downloads the open draft as a JSON blueprint.' : storageWarning,!library.saved);
  }

  for (const key of ['blank','tug','station','explorer','falcon','carrier','cirrus','albatross','dragonfly','condor','blackSwan','ionSwan']) {
    const blank = key === 'blank';
    const make = () => blank ? newBlueprint() : starter(key);
    const settings = key === 'cirrus' || key === 'falcon' ? {environment:'air'} : undefined;
    const item = button(blank ? 'Blank · Pilot capsule' : make().name,action(() => open(make,true,settings)),blank ? 'plus' : 'box');
    item.dataset.starter = key;
    el('starters').append(item);
  }
  title.onchange = () => change({ op:'rename',name:title.value });
  title.onkeydown = event => {
    if (event.key === 'Escape') title.value = draft.bp.name;
    if (event.key === 'Enter' || event.key === 'Escape') title.blur();
  };
  el('library').onclick = () => {
    render();
    modal.showModal();
  };
  el('save').onclick = () => {
    try {
      draft.save();
      sync();
      notice(library.saved ? 'Saved to library' : storageWarning,!library.saved);
    } catch (error) { notice(error.message,true); }
  };
  el('export').onclick = () => {
    try {
      download(new Blob([exportBlueprint(draft.bp)],{type:'application/json'}),draft.bp.name,'json');
      report('Downloading “'+draft.bp.name+'” as JSON.');
    } catch (error) { report(error.message,true); }
  };
  const files = el('importFile');
  el('import').onclick = () => files.click();
  files.onchange = action(async () => {
    const file = files.files[0];
    files.value = '';
    if (!file) return false;
    if (file.size > MAX_JSON_LENGTH * 4) throw new Error('Choose a blueprint under 128K characters.');
    const text = await file.text();
    if (!modal.open) return false;
    if (draft.dirty) importBlueprint(text); // Check the file before asking about the draft.
    return open(() => library.import(text));
  });
  window.addEventListener('beforeunload',e => {
    if (!library.saved) { e.preventDefault(); e.returnValue = true; }
  });
  return { sync, open };
}
