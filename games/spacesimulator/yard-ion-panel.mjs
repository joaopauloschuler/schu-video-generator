import { STEP } from './yard-flight.mjs';
import { EARTH_RADIUS } from './yard-engineering.mjs';
import { createIonFlight, stepIonFlight, ION_RADIUS, ION_SPEED } from './yard-ion.mjs';
import { el } from './yard-ui.mjs';

const two = value => String(Math.floor(value)%60).padStart(2,'0');

function metrics(s,report) {
  const { elapsed, ion, readings } = s.flight;
  el('flightLabel').textContent = 'Ion flight';
  el('flightTime').textContent = Math.floor(elapsed/86400)+'d '+two(elapsed/3600%24)+':'+two(elapsed/60)+':'+two(elapsed);
  el('flightSpeed').textContent = ion.speed.toFixed(ion.speed<1 ? 3 : 2)+' m/s';
  el('ionGoal').textContent = ION_SPEED.toFixed(2)+' m/s';
  el('ionThrust').textContent = (readings?.thrustN ?? 0).toFixed(2)+' N';
  el('ionXenon').textContent = report.propellant.xenon.toFixed(2)+' kg';
  el('ionDays').textContent = (elapsed/86400).toFixed(3)+' d';
  el('ionLift').textContent = ion.coast ? 'Off' : (100*report.contra.relief).toFixed(1)+'%';
  el('flightDrive').inert = ion.coast;
  const hint = el('ionHint');
  hint.hidden = s.locked || s.paused;
  hint.textContent = ion.coast ? 'Circular coast · Drive and field off' :
    !s.throttle ? 'Altitude held · Set throttle and choose time warp' :
    ion.warp===1 ? 'Burning at 1× · Choose 1 day/s to fast-forward' :
    'Ion burn · Field lift decreases as speed builds';
}

/** Start a disposable trial, preserving the blueprint and ordinary flight clock. */
export function launchIonFlight(deck,bp,options) {
  const f = createIonFlight(bp,options);
  const warp = el('ionWarp');
  let visualTime = 0, groundTrack = 0;
  return deck.start(f,{
    label:'Ion flight', replay:false, metrics,
    start(s) {
      el('flightDeck').classList.add('ion');
      warp.value = String(f.ion.warp);
      warp.onchange = () => { f.ion.warp = Number(warp.value); };
      el('ionFull').onclick = () => s.setThrottle(1);
    },
    step(s,input) {
      const { arc, warp } = f.ion;
      stepIonFlight(f,input.throttle,STEP*warp);
      if (f.ion.coast || f.result) s.cut();
      // Keep camera, plume and clouds readable even at many orbits per second.
      visualTime += STEP;
      groundTrack += (f.ion.arc-arc)*EARTH_RADIUS/ION_RADIUS*Math.min(1,4/warp);
    },
    displayFlight() {
      return { ...f, elapsed:visualTime, position:[0,f.position[1],-groundTrack] };
    },
    retry() { deck.exit(); launchIonFlight(deck,bp,options); },
    exit() {
      el('flightDeck').classList.remove('ion');
      el('flightDrive').inert = false;
      warp.onchange = el('ionFull').onclick = null;
    },
  });
}
