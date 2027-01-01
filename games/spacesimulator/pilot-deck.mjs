import { flightKeys as k, keyLabel, steering, movement } from './flight-keys.mjs';
import { button, el, node } from './yard-ui.mjs';

function addPad(container, [code,label,translation]) {
  const key = keyLabel(code);
  const pad = button(label,null,null,label+' ('+key+')');
  pad.dataset.hold = code;
  if (translation) {
    pad.dataset.steer = label;
    pad.dataset.translate = translation;
  }
  pad.prepend(node('kbd',key));
  container.append(pad);
}

/** Both cockpits use the same six flight keys. Universe puts R/F on the same pad. */
export function addSteering(container, vertical=false) {
  steering.forEach((entry,index) => {
    addPad(container,entry);
    if (vertical && index%3===2) addPad(container,movement[index]);
  });
}

export function showTranslation(toggle,container,translate) {
  if (toggle.getAttribute('aria-pressed')===String(translate)) return;
  toggle.setAttribute('aria-pressed',translate);
  for (const pad of container.querySelectorAll('[data-steer]')) {
    const text = translate ? pad.dataset.translate : pad.dataset.steer;
    pad.lastChild.textContent = text;
    pad.title = text+' ('+keyLabel(pad.dataset.hold)+')';
    pad.setAttribute('aria-label',pad.title);
  }
}

export function bindHold(pad,press,release) {
  const code = () => pad.dataset.hold ?? pad.dataset.code ?? pad.dataset.command;
  pad.onpointerdown = e => {
    if (e.button !== 0 || pad.disabled) return;
    e.preventDefault();
    pad.setPointerCapture(e.pointerId);
    press(e.pointerId,code());
  };
  pad.onpointerup = pad.onpointercancel = pad.onlostpointercapture = e => release(e.pointerId);
  pad.oncontextmenu = e => e.preventDefault();
  pad.onclick = e => { if (!e.detail && !pad.disabled) press(null,code()); };
}

/** Populate the shared Shipyard pads around each flight's additional actions. */
export function mountPilotDeck({setThrottle,cut,toggleAssist,toggleTranslation}, eva=false) {
  const move = el('flightMove');
  const toggle = button('Translate',toggleTranslation,null,'Switch WASD between steering and thrusters (Z)');
  toggle.id = 'flightTranslate';
  toggle.setAttribute('aria-label','Translate (Z)');
  toggle.prepend(node('kbd',keyLabel(k.translate)));
  move.append(toggle);
  for (const entry of movement) {
    if (eva || entry[0]===k.up || entry[0]===k.down) addPad(move,entry);
  }
  addSteering(el('flightTurn'));

  const drive = el('flightDrive');
  drive.insertAdjacentHTML('afterbegin',
    '<label for="flightThrottle">Throttle <b id="flightPercent"></b></label>' +
    '<input type="range" min="0" max="100" id="flightThrottle" title="Main throttle (+ / −)">');
  el('flightThrottle').oninput = e => setThrottle(e.target.valueAsNumber/100);
  const cutoff = button('Cut',cut,null,'Cut throttle (X)');
  cutoff.id = 'flightCut';
  drive.append(cutoff);
  const assist = button('Assist',toggleAssist,null,'Damp rotation when controls are released');
  assist.id = 'flightAssist';
  const brake = button('Brake',null,null,'Hold to brake (B)');
  brake.id = 'flightBrake';
  brake.dataset.hold = k.brake;
  el('flightActions').prepend(assist,brake);
}

export function showPilotSettings({throttle,translate,assist}) {
  const percent = Math.round(100*throttle);
  const label = el('flightPercent');
  if (label.textContent!==percent+'%') label.textContent = percent+'%';
  el('flightThrottle').value = percent;
  showTranslation(el('flightTranslate'),el('flightTurn'),translate);
  el('flightAssist').setAttribute('aria-pressed',assist);
}

/** Return pointer users to the flight keys after adjusting a native widget. */
export function bindFlightField(field) {
  let pointer=false;
  field.addEventListener('pointerdown',() => { pointer=true; });
  field.addEventListener('keydown',() => { pointer=false; });
  field.addEventListener('change',() => { if (pointer) field.blur(); });
  field.addEventListener('blur',() => { pointer=false; });
  if (field.type==='range') {
    const finish = () => { if (pointer) field.blur(); };
    field.addEventListener('pointerup',finish);
    field.addEventListener('pointercancel',finish);
  }
}
