import { clamp } from 'vidgen/music-time';
import { distance } from 'vidgen/planet-surface';
import { drive, navigation, stop } from './mars-explorer-rover.mjs';

/** Place gates at equal intervals around the settlement road, facing oncoming traffic. */
function course(town) {
  let length = 0;
  const road = town.loop.slice(1).map(([endX,endZ],index) => {
    const [x,z] = town.loop[index];
    const dx = endX-x, dz = endZ-z, span = Math.hypot(dx,dz);
    length += span;
    return {x,z,dx:dx/span,dz:dz/span,start:length-span,end:length};
  });
  function at(metres) {
    const {x,z,dx,dz,start} = road.find(s => s.end >= metres) ?? road.at(-1);
    return {x:x+(metres-start)*dx,z:z+(metres-start)*dz,dx,dz};
  }
  const gates = Array.from({length:16},(_,i) => {
    const metres = length*(i+1)/16;
    const p = at(metres);
    return {...p,metres,up:town.pose(p.x,p.z).up};
  });
  return {town,road,gates,at};
}

export function localCircuit(rover) {
  if (!rover || rover.airtime || rover.rate !== 1 || rover.returning) return;
  return rover.world.settlements?.find(t => distance(t.up,rover.up,rover.world.radius) <= 400);
}

/** Keep personal bests independent of the expedition, including after a launch. */
export function timeTrials(storage,world) {
  const records = new Map();
  const key = town => 'schu.'+world.id+'-explorer.lap.'+town.site.id;
  function prepare(town) {
    let best = records.get(town.site.id);
    try {
      const time = Number(storage().getItem(key(town)));
      if (time > 0 && Number.isFinite(time)) best = Math.min(best ?? Infinity,time);
    } catch { /* Keep racing without device storage. */ }
    return {...course(town),next:0,seconds:0,best,assist:true};
  }
  return {
    start(rover) {
      const town = localCircuit(rover);
      if (!town) return;
      stop(rover);
      Object.assign(rover,town.pose(town.loop[0][0],-8),{racer:true});
      return prepare(town);
    },
    restore(rover,save) {
      const town = world.settlements?.find(t => t.site.id === save?.id);
      if (!town || !rover?.racer || !Number.isFinite(save.seconds) || save.seconds < 0) return;
      const race = prepare(town);
      if (!Number.isInteger(save.next) || save.next < 0 || save.next > race.gates.length) return;
      return {...race,seconds:save.seconds,next:save.next,assist:!!save.assist};
    },
    step(race,rover,lander,dt,stick = {}) {
      if (!race.seconds && !stick.forward && !rover.speed) return;
      while (dt > 1e-10 && race.next < race.gates.length) {
        const slice = Math.min(dt,1/30);
        const before = race.town.local(rover.up);
        const steering = race.assist && !stick.right ? guided(race,rover,before,stick) : stick;
        drive(rover,lander,slice,steering);
        const after = race.town.local(rover.up);
        const u = crossing(race.gates[race.next],before,after);
        if (u !== null) race.next++;
        const finish = race.next === race.gates.length;
        race.seconds += slice*(finish ? u : 1);
        dt -= slice;
        if (!finish) continue;
        stop(rover);
        race.record = !race.best || race.seconds < race.best;
        if (race.record) {
          race.best = race.seconds;
          records.set(race.town.site.id,race.best);
          try { storage().setItem(key(race.town),String(race.best)); } catch { /* Session only. */ }
        }
      }
    },
  };
}

function crossing({x,z,dx,dz},a,b) {
  if (!a || !b) return null;
  const along = p => (p.x-x)*dx+(p.z-z)*dz;
  const start = along(a), end = along(b);
  if (start >= 0 || end < 0) return null;
  const u = -start/(end-start);
  return Math.abs((a.x+(b.x-a.x)*u-x)*dz-(a.z+(b.z-a.z)*u-z)*dx) <= 9 ? u : null;
}

// Steer toward a point on the road ahead. Manual driving can beat the assisted speed.
function guided(race,rover,position,stick) {
  if (!position) return stick;
  let nearest = Infinity, progress = 0;
  for (const {x,z,dx,dz,start,end} of race.road) {
    const a = position.x-x, b = position.z-z;
    const t = clamp(a*dx+b*dz,0,end-start);
    const range = Math.hypot(a-t*dx,b-t*dz);
    if (range < nearest) {
      nearest = range;
      progress = start+t;
    }
  }
  const point = race.at(Math.min(progress+18,race.gates[race.next].metres+3));
  const {turn} = navigation(rover,race.town.pose(point.x,point.z));
  return {forward:Math.min(stick.forward ?? 0,32/46), right:clamp(turn*3.2,-1,1)};
}
