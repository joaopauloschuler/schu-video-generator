import { Quaternion } from '../../src/vidgen/data/three/three.core.js';
import { EARTH_RADIUS } from './yard-earth.mjs';

const SECONDS = 30;
const FPS = 30;

// Share only the frozen design. The simulation changes tanks, damage, EVA
// coordinates and mission fields in place, including after the clock stops.
function copyFlight({blueprint,...state}) {
  return {blueprint,...structuredClone(state)};
}

function pose(a,b,t) {
  if (!b || a.blueprint!==b.blueprint || a.destination) return a;
  const blend = (x,y) => x.map((n,i) => n+(y[i]-n)*t);
  const f = {
    ...a, elapsed:a.elapsed+(b.elapsed-a.elapsed)*t,
    position:blend(a.position,b.position),
    quaternion:new Quaternion(...a.quaternion).slerp(new Quaternion(...b.quaternion),t).toArray(),
  };
  if (a.sweep!==undefined) f.sweep = a.sweep+(b.sweep-a.sweep)*t;
  if (a.eva && b.eva) f.eva = {...a.eva,position:blend(a.eva.position,b.eva.position)};
  // Across the antipode the shortest-arc chart changes sign. Continue the
  // same bearing through π instead of sweeping the replay back over London.
  if (a.site && Math.hypot(a.position[0]-b.position[0],a.position[2]-b.position[2])>Math.PI*EARTH_RADIUS) {
    const [x,y,z] = b.position;
    const k = 1-2*Math.PI*EARTH_RADIUS/Math.hypot(x,z);
    f.position = blend(a.position,[x*k,y,z*k]);
  }
  return f;
}

/** Keep a rolling clip in pilot seconds. Seeking never steps the simulation. */
export function flightTape(session) {
  const frames = [];
  function record(force=false) {
    const {input,selected,options,scenery} = session;
    const flight = options.displayFlight?.(session) ?? session.flight;
    const previous = frames.at(-1)?.flight;
    const time = flight.elapsed;
    if (previous) {
      const delta = time-previous.elapsed;
      if (!force && delta<1/FPS-1e-8 && previous.blueprint===flight.blueprint &&
          !!previous.eva===!!flight.eva && previous.stage===flight.stage && previous.result===flight.result) return;
      if (!delta) frames.pop();
    }
    const nearby = (options.nearby?.(session) ?? []).map(({id,flight,controls}) =>
      ({id,flight:copyFlight(flight),controls:structuredClone(controls)}));
    frames.push({
      flight:copyFlight(flight), input:structuredClone(input), selected, nearby,
      scenery:scenery?.snapshot(),
    });
    while (frames.length>SECONDS*FPS+1 || time-frames[0].flight.elapsed>SECONDS+1e-8) frames.shift();
  }

  function at(seconds) {
    const time = frames[0].flight.elapsed+Math.max(0,seconds);
    const i = frames.findIndex(frame => frame.flight.elapsed>time+1e-8);
    if (i<0) return frames.at(-1);
    const a = frames[i-1], b = frames[i];
    const t = (time-a.flight.elapsed)/(b.flight.elapsed-a.flight.elapsed);
    if (t<=0 || a.flight.destination) return a;
    const nearby = a.nearby.map(entry => ({
      ...entry,flight:pose(entry.flight,b.nearby.find(ship => ship.id===entry.id)?.flight,t),
    }));
    return {...a,flight:pose(a.flight,b.flight,t),nearby};
  }

  record();
  return {
    record,at,
    get duration() { return frames.at(-1).flight.elapsed-frames[0].flight.elapsed; },
  };
}
