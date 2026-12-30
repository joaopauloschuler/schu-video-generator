import { STEP } from './yard-flight.mjs';
import { EARTH_RADIUS } from './yard-engineering.mjs';
import {
  createIonFlight, stepIonFlight, planIonInsertion, startIonInsertion, cancelIonInsertion,
  ION_RADIUS, ION_SPEED, ION_CIRCUMFERENCE, ION_PERIOD,
} from './yard-ion.mjs';
import { el } from './yard-ui.mjs';

const two = value => String(Math.floor(value)%60).padStart(2,'0');

function duration(seconds) {
  const t = Math.ceil(seconds);
  if (t>=86400) return Math.floor(t/86400)+'d '+two(t/3600%24)+'h';
  if (t>=7200) return Math.floor(t/3600)+'h '+two(t/60)+'m';
  return Math.floor(t/60)+'m '+two(t)+'s';
}

const period = 'Period '+duration(Math.round(ION_PERIOD));

function guidance(s) {
  const f = s.flight, { ion } = f;
  const auto = el('ionAuto'), hint = el('ionHint');
  const plan = ion.coast ? null : planIonInsertion(f);
  let progress = ion.speed/ION_SPEED;
  let phase, detail;
  if (f.result) {
    phase = 'Flight stopped';
    detail = 'Retry to restart';
    progress = 0;
  } else if (ion.verified) {
    phase = 'Orbit verified';
    detail = period;
    hint.textContent = 'One full orbit at 200 km · Drive and field off';
  } else if (ion.coast) {
    progress = ion.auto ? ion.coastArc/ION_CIRCUMFERENCE : 0;
    phase = ion.auto ? 'Verifying orbit' : 'Circular coast';
    detail = ion.auto ? duration((1-progress)*ION_PERIOD)+' left' : period;
    hint.textContent = 'Unpowered coast · Drive and field off';
  } else if (plan.error) {
    phase = 'Auto unavailable';
    detail = plan.error;
    hint.textContent = 'Manual controls available';
  } else {
    phase = ion.auto ? 'Auto burn' : s.throttle ? 'Manual burn' : 'Orbit plan';
    detail = duration(plan.burnS/(s.throttle || 1))+' · '+plan.xenonKg.toFixed(2)+' kg Xe';
    hint.textContent = !s.throttle ? 'Auto insert for one orbit · Full for manual thrust' :
      ion.warp===1 ? 'Burning at 1× · Choose 1 day/s to fast-forward' :
      'Time and xenon to cutoff · Field lift decreases as speed builds';
  }
  hint.hidden = s.locked || s.paused;
  if (el('ionPhase').textContent!==phase) el('ionPhase').textContent = phase;
  el('ionDetail').textContent = detail;
  el('ionProgress').textContent = !f.result && (ion.auto || s.throttle) ? Math.floor(100*progress)+'%' : '';
  el('ionArc').setAttribute('stroke-dashoffset',1-progress);
  el('ionMarker').setAttribute('transform','rotate('+360*progress+' 24 24)');
  el('ionPlan').classList.toggle('burning',!!s.throttle);
  el('ionPlan').classList.toggle('error',!!(f.result || plan?.error));
  auto.textContent = ion.auto ? 'Cancel' : ion.coast ? 'Verify orbit' : 'Auto insert';
  auto.hidden = ion.verified || !!f.result;
  auto.disabled = !ion.auto && !!plan?.error;
  auto.title = ion.auto ? 'Cancel and return to real time (X)' :
    ion.coast ? 'Check one orbit without thrust or lift' : 'Burn at full power, then verify one unpowered orbit';
  auto.classList.toggle('cancel',ion.auto);
  el('flightThrottle').disabled = el('ionFull').disabled = ion.auto || ion.coast;
  el('flightCut').disabled = ion.coast && !ion.auto;
  el('ionWarp').value = String(ion.warp);
}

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
  guidance(s);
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
      s.cut = () => {
        cancelIonInsertion(f);
        s.controls.cut();
        guidance(s);
      };
      el('ionAuto').onclick = () => {
        if (s.locked) return;
        if (f.ion.auto) return s.cut();
        try { startIonInsertion(f); }
        catch (error) { s.notice(error.message,true,6500); return; }
        s.controls.clear();
        s.setThrottle(1);
        guidance(s);
      };
    },
    step(s,input) {
      const { arc, warp } = f.ion;
      stepIonFlight(f,input.throttle,STEP*warp);
      if (f.ion.coast || f.result) s.controls.cut();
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
      el('flightThrottle').disabled = el('flightCut').disabled = false;
      warp.onchange = el('ionFull').onclick = el('ionAuto').onclick = null;
    },
  });
}
