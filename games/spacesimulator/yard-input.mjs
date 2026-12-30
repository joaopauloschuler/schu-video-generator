import { el } from './yard-ui.mjs';

const moved = (start, event) => Math.hypot(event.clientX-start.clientX,event.clientY-start.clientY)>6;

/** Drag from the palette, or tap to arm the same tool for the next socket. */
export function bindPointers({ h, active, draft, begin, select, preview, commit, showTool, cancel }) {
  const catalog = el('catalog'), canvas = el('hangar');
  let drag, tap, ignoreClick = false;
  catalog.onpointerdown = event => {
    const tile = event.target.closest('[data-type]');
    if (!active() || !tile || event.button !== 0 || !event.isPrimary) return;
    ignoreClick = false;
    drag = { start:event, tile };
    tile.setPointerCapture(event.pointerId);
  };
  catalog.addEventListener('click', event => {
    if (ignoreClick && event.detail) {
      event.stopPropagation();
      event.preventDefault();
    }
    ignoreClick = false;
  },true);
  catalog.onpointermove = event => {
    if (!active() || !drag || drag.start.pointerId !== event.pointerId) return;
    if (!drag.placing && moved(drag.start,event)) {
      drag.placing = true;
      begin(drag.tile.dataset.type,true);
      drag.tile.classList.add('dragging');
    }
    if (drag.placing && draft.placing === 'add') preview(h.pick(event.clientX,event.clientY)?.at);
  };
  function stop(event) {
    if (!drag || drag.start.pointerId !== event.pointerId) return;
    const { tile, placing } = drag;
    drag = null;
    if (!placing) return;
    tile.classList.remove('dragging');
    ignoreClick = true;
    // Escape or Undo can end placement while the tile still holds the pointer.
    if (draft.placing !== 'add') return;
    if (event.type !== 'pointerup' || !active()) return cancel();
    const hit = h.pick(event.clientX,event.clientY);
    if (hit?.at) commit(hit.at);
    else showTool();
  }
  catalog.onpointerup = catalog.onpointercancel = catalog.onlostpointercapture = stop;
  catalog.oncontextmenu = event => event.preventDefault();

  canvas.onpointerdown = event => {
    tap = active() && event.isPrimary && event.button === 0 ? event : null;
  };
  canvas.onpointermove = event => {
    if (!active()) return;
    if (tap && moved(tap,event)) tap = null;
    if (!draft.placing) return;
    if (event.buttons && !tap) return preview(null);
    preview(h.pick(event.clientX,event.clientY)?.at);
  };
  canvas.onpointerup = event => {
    if (!tap || tap.pointerId !== event.pointerId || moved(tap,event) || !active()) return;
    tap = null;
    const hit = h.pick(event.clientX,event.clientY);
    if (hit?.at) commit(hit.at);
    else if (draft.section && !draft.section.lifted) {
      if (hit) select(hit.id);
    } else if (draft.placing) showTool();
    else if (hit) select(hit.id);
  };
  canvas.onpointercancel = () => { tap = null; preview(null); };
  canvas.onpointerleave = () => preview(null);
  h.controls.addEventListener('start', () => preview(null));
}

export function bindKeys({ active, draft, rotate, cancel, commit, target }) {
  document.addEventListener('keydown',event => {
    if (!active() || event.defaultPrevented || event.isComposing || event.altKey ||
      document.querySelector('dialog[open]')) return;
    const key = event.key.toLowerCase();
    const modified = event.ctrlKey || event.metaKey;
    if (!modified && event.target.closest('select') &&
        !(draft?.section && ['escape','x','y','z','enter'].includes(key))) return;
    if (event.target.closest('input, textarea, [contenteditable]') && !(modified && key === 's')) return;
    if (key === 'enter' && !modified && draft.placing && target() && !event.target.closest('button,a')) {
      event.preventDefault();
      if (!event.repeat) commit(target());
      return;
    }
    const action = modified ? { z:event.shiftKey ? 'redo' : 'undo', y:'redo', s:'save' }[key] : {
      home:'frame','-':'out','+':'in','=':'in','?':'help',i:'interior',s:'symmetry',b:'balance',
      m:'move',f:'focus',delete:'remove',
    }[key];
    if (action) {
      if (['move','focus','remove'].includes(action) && (!draft.selected || draft.placing)) return;
      event.preventDefault();
      if (event.repeat) return;
      if (action === 'save' && event.target === el('name')) event.target.blur();
      el(action).click();
    } else if (!modified && !event.repeat) {
      if (key === 'escape') cancel();
      if (draft.part && ['x','y','z'].includes(key)) rotate(key,event.shiftKey ? -1 : 1);
    }
  });
}
