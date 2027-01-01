import { flightKeys as k } from './flight-keys.mjs';
import { bindFlightField, bindHold, mountPilotDeck, showPilotSettings } from './pilot-deck.mjs';
import { el } from './yard-ui.mjs';

/** Share Shipyard's deck. Only steering and brakes remain on the unpowered return. */
export function missionDeck(current, refresh, press, release) {
  const base = el('flightBase');
  mountPilotDeck({
    setThrottle(value) { current()?.setThrottle(value, performance.now()); refresh(); },
    cut: () => press(null, k.cut),
    toggleAssist() { current()?.toggleAssist(performance.now()); refresh(); },
    toggleTranslation: () => press(null, k.translate),
  });
  bindFlightField(el('flightThrottle'));
  const pads = [...base.querySelectorAll('[data-hold]')];
  for (const pad of pads) bindHold(pad, press, release);

  function show(mode) {
    base.hidden = !mode;
    if (!mode) return;
    const { pilot } = current();
    const powered = pilot.enabled(k.increase);
    base.classList.toggle('unpowered', !powered);
    el('flightDrive').hidden = el('flightMove').hidden = !powered;
    el('flightAssist').hidden = !pilot.enabled(k.bankLeft);
    const label = mode === 'orbit' ? 'Align' : 'Level';
    const level = el('flightLevel');
    level.querySelector('span').textContent = label;
    level.title = label + ' (Space)';
    level.setAttribute('aria-label', level.title);
    for (const pad of pads) pad.hidden = !pilot.enabled(pad.dataset.hold);
  }

  function update() {
    const { pilot } = current();
    if (!pilot.mode) return;
    showPilotSettings(pilot);
    for (const pad of pads) pad.classList.toggle('firing', pilot.active(pad.dataset.hold));
  }

  return { base, show, update };
}
