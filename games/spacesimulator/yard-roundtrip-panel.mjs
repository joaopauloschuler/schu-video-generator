import { starter } from './yard-blueprint.mjs';
import { EARTH_RADIUS, ION_ALTITUDE, ION_RADIUS, ION_SPEED } from './yard-earth.mjs';
import { createFlight, inspectFlight, STEP } from './yard-flight.mjs';
import { ION_PERIOD } from './yard-ion.mjs';
import { advanceRoundTrip, cancelRoundTrip, startRoundTrip, stationFix } from './yard-roundtrip.mjs';
import { button, el, node, number } from './yard-ui.mjs';

const range = m => m<1000 ? number(m,1)+' m' : number(m/1000,m<10000 ? 1 : 0)+' km';
const remaining = seconds => seconds>=86400 ? number(seconds/86400,1)+' d' :
  seconds>=3600 ? number(seconds/3600,1)+' h' : Math.ceil(seconds/60)+' min';
const approach = trip => trip.phase==='insertion' && trip.warp===60;

// Use speed, altitude and the coast clock to fill each leg of the route.
export function tripGuidance(f,trip) {
  const altitude = f.position[1]/ION_ALTITUDE, speed = -f.velocity[2]/ION_SPEED;
  switch (trip.phase) {
    case 'climb': return ['Field climb','Level off at 200 km',.15*altitude];
    case 'insertion': return approach(trip) ?
      ['Meridian approach','Match orbital speed · '+Math.ceil(trip.remainingS)+' s to cutoff',.4] :
      ['Ion insertion','Accelerate to '+number(ION_SPEED)+' m/s · '+remaining(trip.remainingS)+' left',.15+.25*speed];
    case 'rendezvous': return ['Meridian rendezvous','Coast alongside · Drive and field off',.4+.05*trip.coastS/300];
    case 'orbit': return ['Unpowered orbit',trip.orbitComplete ? 'Orbit complete · Line up for home' :
      'Coast one lap · '+Math.floor(100*trip.coastS/ION_PERIOD)+'%',.45+.1*trip.coastS/trip.turnAtS];
    case 'turn': return ['Retrograde turn','Point against the flight path',.55];
    case 'braking': return ['Deorbit burn','Brake over Runway 36 · '+remaining(trip.remainingS)+' left',.57+.25*(1-speed)];
    case 'descent': return ['Field descent','Return to the atmosphere at 100 km',.82+.15*(1-altitude)];
    case 'reentry': return ['Reentry','Recover heat · Slow for Runway 36',.82+.15*(1-altitude)];
    case 'landing': return ['Final approach','Settle onto the wheels at 0.5 m/s',.97+.03*(1-f.position[1]/500)];
    case 'landed': return ['Round trip complete','Landed on Runway 36 · '+number(trip.recoveredKJ)+' kJ recovered',1];
  }
}

/** Keep pilot time and weather motion smooth without changing any navigation coordinates. */
export function tripDisplay(f,trip) {
  let time = f.elapsed, skyZ = f.position[2], last = f.elapsed, z = skyZ, arc = 0;
  let station, centre, fixTime;
  function advance() {
    time += STEP;
    skyZ -= (trip.arcM-arc)*EARTH_RADIUS/ION_RADIUS*Math.min(1,2/trip.warp);
    arc = trip.arcM;
    z = f.position[2];
    last = f.elapsed;
  }
  function displayFlight() {
    // After a takeover continue from here at the normal flight rate.
    return {...f, elapsed:time+(f.elapsed-last), skyZ:skyZ+(f.position[2]-z)};
  }
  function nearby() {
    // Keep tracking the same visitor when the pilot takes over during the pass.
    if (trip.phase==='cancelled' && station && fixTime!==f.elapsed && trip.station.rangeM<=250) {
      trip.station = stationFix(f,trip);
      fixTime = f.elapsed;
    }
    if (!trip.station || trip.station.rangeM>250 ||
        !(approach(trip) || ['rendezvous','orbit','turn','cancelled'].includes(trip.phase))) return [];
    if (!station) {
      station = createFlight(starter('station'));
      centre = inspectFlight(station).com;
    }
    station.elapsed = time+(f.elapsed-last);
    station.position = trip.station.offset.map((offset,i) => f.position[i]+offset-centre[i]);
    return [{id:'meridian',flight:station}];
  }
  return { advance, displayFlight, nearby };
}

function defaultLook({controls}) {
  return Math.abs(controls.getAzimuthalAngle())<1e-6 && Math.abs(controls.getPolarAngle()-Math.PI/2)<1e-6 &&
    Math.abs(controls.getDistance()-1)<1e-6;
}

/** Guide the existing Earth test. A pilot command releases it before that same command is sampled. */
export function roundTripPanel(s) {
  const {flight:f,controls} = s;
  const panel = node('section','','trip-panel');
  const head = node('div','','row');
  const phase = node('strong','Meridian round trip','ready');
  phase.id = 'roundTripPhase';
  const warp = node('b');
  head.append(phase,warp,button('',() => s.showContext(false),'close','Close flight path'));
  const objective = node('p','Climb to 200 km, meet Meridian and land back on Runway 36.');
  const progress = node('progress');
  progress.setAttribute('aria-label','Round trip progress');
  const instruments = node('dl');
  function meter(name) {
    const value = node('dd');
    instruments.append(node('dt',name),value);
    return value;
  }
  const elapsed = meter('Elapsed'), distance = meter('Orbital arc'), fuel = meter('Xenon');
  const station = meter('Meridian'), relative = meter('Relative');
  const launch = button('Fly round trip',start,'orbit');
  launch.id = 'roundTripStart';
  launch.className = 'primary';
  const abort = button('Take control · X',s.cut);
  abort.id = 'roundTripAbort';
  progress.hidden = instruments.hidden = abort.hidden = true;
  panel.append(head,progress,objective,instruments,launch,abort);
  s.panel.append(panel);
  s.startRoundTrip = start;
  s.showContext(true);
  s.notice('');
  let display, closest, inFormation = false, automaticView = false;

  function start() {
    if (s.locked || s.trip?.active) return;
    try { s.trip = startRoundTrip(f); }
    catch (error) { s.notice(error.message,true,6000); return; }
    controls.clear();
    controls.cut();
    controls.assist = true;
    controls.onManual = () => {
      cancelRoundTrip(f,s.trip);
      finish();
    };
    display = tripDisplay(f,s.trip);
    s.options.displayFlight = display.displayFlight;
    s.options.nearby = display.nearby;
    launch.hidden = true;
    progress.hidden = instruments.hidden = abort.hidden = false;
    s.input = {};
    s.notice('');
    s.showContext(true);
    metrics(inspectFlight(f));
  }
  function finish() {
    controls.onManual = null;
    s.input.throttle = 0;
    if (s.trip.phase==='landed') {
      abort.hidden = true;
      s.notice('');
      station.previousElementSibling.textContent = 'Closest pass';
      s.showContext(true);
    } else {
      panel.hidden = true;
      s.showContext(false);
      s.notice(s.trip.error || 'Manual control · 1× · Throttle cut',!!s.trip.error,5000);
    }
  }
  function step() {
    const {trip,view} = s;
    advanceRoundTrip(f,trip,STEP);
    display.advance();
    s.input.throttle = trip.throttle;
    if (trip.rendezvous && (!closest || trip.station.rangeM<closest.rangeM)) closest = trip.station;
    if (!trip.active) return finish();
    const encounter = approach(trip) || trip.phase==='rendezvous' || trip.phase==='orbit';
    if (inFormation===encounter) return;
    inFormation = encounter;
    if (encounter) automaticView = view.view==='chase' && defaultLook(view);
    if (automaticView && (encounter || (view.view==='formation' && defaultLook(view)))) {
      s.setView(encounter ? 'formation' : 'chase');
      s.notice(encounter ? 'Meridian in sight · Formation camera' : 'Orbit complete · Turning for home');
    }
  }
  function metrics(report) {
    const {trip} = s;
    if (!trip) {
      if (!panel.hidden && (!f.grounded || f.result)) {
        panel.hidden = true;
        s.showContext(false);
      }
      return;
    }
    if (trip.phase==='cancelled') return;
    const [label,next,value] = tripGuidance(f,trip);
    phase.textContent = label;
    objective.textContent = next;
    progress.value = value;
    warp.textContent = number(trip.warp)+'×';
    elapsed.textContent = (f.elapsed/86400).toFixed(3)+' d';
    distance.textContent = range(trip.arcM);
    fuel.textContent = number(report.propellant.xenon,2)+' kg';
    const fix = trip.active ? trip.station : closest;
    station.textContent = fix ? range(fix.rangeM) : '—';
    relative.textContent = fix ? number(fix.speedMS,fix.speedMS<1 ? 3 : 1)+' m/s' : '—';
    if (s.panel.hidden && trip.active && !s.paused) {
      const state = el('flightState');
      state.textContent = label+' · '+warp.textContent+' · '+next;
      state.hidden = false;
    }
  }
  return { step, metrics };
}
