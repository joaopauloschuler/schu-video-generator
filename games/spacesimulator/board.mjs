const byId = id => document.getElementById(id);

export function element(tag, text, style) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (style) node.className = style;
  return node;
}

/** Keep the three independent board panels and their button states in sync. */
export function boardModes(render) {
  const tabs = document.querySelectorAll('.board-modes button');
  function select(mode) {
    for (const tab of tabs) {
      const id = tab.getAttribute('aria-controls');
      tab.setAttribute('aria-pressed', id === mode);
      byId(id).hidden = id !== mode;
    }
    render(mode);
    byId('board').scrollTop = 0;
  }
  for (const tab of tabs) tab.onclick = () => select(tab.getAttribute('aria-controls'));
  return select;
}

/** Require a separate action before replacing a saved route. */
export function restartConfirmation(mode, confirmId, start) {
  const restart = byId('restart' + mode);
  const confirm = byId(confirmId);
  const keep = byId('keep' + mode);
  restart.onclick = () => {
    restart.hidden = true;
    confirm.hidden = false;
    keep.focus();
    confirm.scrollIntoView({ block: 'nearest' });
  };
  keep.onclick = () => {
    restart.hidden = false;
    confirm.hidden = true;
    restart.focus();
  };
  byId('replace' + mode).onclick = start;
  return label => {
    confirm.hidden = true;
    restart.hidden = !label;
    restart.textContent = label;
  };
}
