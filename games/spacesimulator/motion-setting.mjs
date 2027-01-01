// A display preference shared across games, independent of any voyage or save.
const key = 'schu-motion-blur';

export function motionSetting(buttons=document.querySelectorAll('[data-motion-blur]'),
  reduced=matchMedia('(prefers-reduced-motion: reduce)'),storage=()=>localStorage) {
  let enabled = false;
  try { enabled = !reduced.matches && storage().getItem(key)==='1'; }
  catch { /* Private browsing can deny access. */ }

  function show(value) {
    enabled = value;
    for (const button of buttons) {
      button.hidden = false;
      button.setAttribute('aria-label','Motion blur');
      button.setAttribute('aria-pressed',String(enabled));
      button.textContent = 'Motion blur · '+(enabled ? 'On' : 'Off');
    }
  }
  for (const button of buttons) button.onclick = () => {
    show(!enabled);
    try { storage().setItem(key,enabled ? '1' : '0'); }
    catch { /* Keep the choice for this page. */ }
  };
  reduced.addEventListener('change',e => { if (e.matches) show(false); });
  show(enabled);
  return () => enabled;
}
