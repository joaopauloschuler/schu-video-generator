import { isSailplane } from './yard-blueprint.mjs';
import { trialFlight, inspectFlight, stepFlight } from './yard-flight.mjs';
import { riseField, RUNWAY_Z } from './yard-glide.mjs';

// Distances run north from the threshold. Allow time to react to the 65 m cue
// and let the different wing loadings produce different landing points.
export const RINGS = [
  { distance:300, height:47, radius:31 },
  { distance:515, height:39, radius:30 },
];
export const ZONE = { start:680, end:1850, halfWidth:20 };
// Leave enough height to clear the second ring even after the climb fully stops.
const MIN_HOVER = 85;

function throughRing(ring,before,after) {
  const t = (RUNWAY_Z-ring.distance-before[2])/(after[2]-before[2]);
  const at = i => before[i]+(after[i]-before[i])*t;
  return Math.hypot(at(0),at(1)-ring.height)<=ring.radius;
}

/** A single attempt. The instructor can only use the same three field presets as the pilot. */
export function startSoaring(bp,options={}) {
  if (!isSailplane(bp)) throw new Error('Choose a sailplane draft without thrusters or borrow a sailplane below.');
  const flight = trialFlight(bp,{source:options.source,mode:options.mode,environment:'air'});
  if (flight.chute) throw new Error('Silent Flight requires a stowed parachute.');
  const report = inspectFlight({...flight,field:1});
  if (!report.liftM2) throw new Error('Repair the sailplane wings before flying.');
  if (!(report.contra?.relief>1)) {
    throw new Error('Fit enough field lift for takeoff or borrow a sailplane.');
  }
  const run = {
    flight, step, rise:riseField(report), target:65, ready:false, gateIndex:0, released:null,
    get lowHover() { return flight.field==='hover' && flight.position[1]<MIN_HOVER && Math.abs(flight.velocity[1])<.4; },
    get distance() { return RUNWAY_Z-flight.position[2]; },
    get gate() { return RINGS[run.gateIndex]; },
  };

  function pilot() {
    if (run.ready || run.released!==null) return {field:0};
    const hold = flight.position[1]>=run.target || flight.field==='hover' && !run.lowHover;
    return {field:hold ? 'hover' : run.rise};
  }

  function score(before) {
    const {field,position,velocity,readings} = flight;
    const [x,height] = position;
    if (flight.result==='Crashed') return;
    if (flight.chute || !isSailplane(flight.blueprint)) return 'Wings required';
    if (run.released===null) {
      if (height>135) return 'Climbed too high';
      if (field===0 && run.ready) run.released = flight.elapsed;
      else {
        if (run.distance>=run.gate.distance || flight.result || field===0 && velocity[1]) return 'Hover missed';
        // An early Hover leaves less momentum for the next climb. Raise the
        // cue so the pilot can recover even after levelling above 65 m.
        if (run.lowHover && height>=50) run.target = MIN_HOVER;
        run.ready = field==='hover' && height>=MIN_HOVER && Math.hypot(...velocity)<.4 && readings.contra?.liftN>0;
        return;
      }
    }
    // Check every tick from release through touchdown, including between gates.
    if (field!==0 || readings.contra?.liftN || readings.thrustN || readings.rcsN) return 'Power restored';
    if (run.gate && run.distance>=run.gate.distance) {
      if (!throughRing(run.gate,before,position)) return 'Missed gate '+(run.gateIndex+1);
      run.gateIndex++;
    }
    if (run.distance>ZONE.end) return 'Beyond landing zone';
    if (flight.result==='Landed') {
      if (run.gate || run.distance<ZONE.start) return 'Landed short';
      if (Math.abs(x)>ZONE.halfWidth) return 'Off the runway';
    }
  }

  function step(input={},auto=false) {
    if (flight.result) return;
    const before = flight.position;
    const controls = auto ? pilot() : input;
    // Score the landing point before a wheel roll could cross a gate or zone boundary.
    stepFlight(flight,{...controls,stopOnContact:true});
    flight.result = score(before) ?? flight.result;
    return controls;
  }
  return run;
}
