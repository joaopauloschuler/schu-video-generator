import { check,integer } from './universe-industry.mjs';
import { FORK,STOPS,range } from './universe-surface.mjs';
import { cancelSprint,checkGround,maxSpeed,parkingPose,roverPose } from './universe-rover.mjs';
import { canDive,divePose,seaHabitat } from './universe-sea.mjs';

const within=(n,lo,hi)=>Number.isFinite(n) && n>=lo && n<=hi;
const angle=n=>within(n,-1e9,1e9);

function point(p) {
  check(within(p.x,-815,815) && within(p.z,-815,815) && angle(p.yaw));
  return parkingPose(p);
}

function landPose(c) {
  const {playerId,vehicleId,view,stop,pitch,zoom,orbit,look,travel,speed,slip,steer}=c;
  const walking=view==='hike';
  const landId=walking?c.parked.vehicleId:vehicleId;
  check(playerId==='explorer' && (walking ? vehicleId===null : view==='rover'));
  check(landId==='rover' || landId==='racer');
  check(typeof stop==='string' && Object.hasOwn(STOPS,stop) && Array.isArray(c.route) && c.route.length<=2);
  check(within(pitch,-1.18,1.38) && within(zoom,.75,1.67) && angle(orbit) && within(look,0,1.45));
  check(within(speed,-11,maxSpeed(landId)) && within(slip,-90,90) && within(steer,-1,1) && within(travel,-1e12,1e12));
  let parked=null;
  if (walking) {
    check(!c.route.length && !speed && !slip && !steer);
    parked={...point(c.parked),vehicleId:landId};
    check(range(c,parked)>2.52);
  } else check(c.parked===null);
  const route=c.route.length ? [FORK,STOPS[stop]].slice(-c.route.length) : [];
  const best=c.best??null;
  check(best===null || within(best,.001,1e9));
  let sprint=null;
  if (c.sprint!=null) {
    const {seconds,finished}=c.sprint;
    check(landId==='racer' && within(seconds,0,1e9) && typeof finished==='boolean');
    check(finished ? best!==null && best<=seconds : !walking && !route.length && stop==='lake');
    sprint={seconds,finished};
  }
  return {...point(c),playerId,vehicleId,view,parked,stop,best,sprint,pitch,zoom,orbit,look,travel,speed,slip,steer,route,message:''};
}

/** Copy only simulation data. Rebuild the habitat and camera targets from the current settlement. */
export function tripCheckpoint(c) {
  if (!c) return null;
  try {
    if (c.view!=='sea') return landPose(c);
    const shore=landPose(c.shore);
    cancelSprint(shore);
    check(canDive(shore) && c.playerId===shore.playerId && c.vehicleId==='sub');
    const {x,y,z,vx,vy,vz,yaw,pitch,guide,seconds,matched,miss,sent,sentAt,litAt}=c;
    check(within(x,-11,11) && within(y,-35,-13) && within(z,-2.5,46));
    check([vx,vy,vz].every(v=>within(v,-10,10)) && angle(yaw) && within(pitch,-1.05,1.05));
    check(typeof guide==='boolean' && within(seconds,0,1e9));
    check([matched,miss,sent].every(n=>integer(n,0,5)));
    check(!sent || within(sentAt,0,seconds));
    check(litAt===null || within(litAt,0,seconds));
    return {...divePose(shore),x,y,z,vx,vy,vz,yaw,pitch,guide,seconds,matched,miss,sent,litAt,
      ...(sent && {sentAt})};
  } catch {
    // Keep the settlement and journal if the trip position can't be used.
    return null;
  }
}

export function resumeTrip(saved,plan,field,response,greeting) {
  const c=tripCheckpoint(saved)??roverPose(plan);
  const shore=c.shore??c;
  checkGround(shore,field,plan);
  if (c.view!=='sea' || !canDive(shore)) return shore;
  c.sea=seaHabitat(plan,field,response);
  if (c.matched!==c.sea.response) c.matched=0;
  c.litAt=greeting ? c.litAt??0 : null;
  return c;
}
