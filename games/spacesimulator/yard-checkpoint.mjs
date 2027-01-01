import { restoreFlight } from './yard-flight.mjs';
import { ION_ALTITUDE, ION_CIRCUMFERENCE, ION_SPEED } from './yard-ion.mjs';
import { isRoundTripDesign, stationFix } from './yard-roundtrip.mjs';

function check(valid) {
  if (!valid) throw new Error('Invalid Shipyard flight checkpoint.');
}

const range=(n,limit)=>Number.isFinite(n) && n>=0 && n<=limit;
const flag=value=>typeof value==='boolean';

function ionState(f,ion) {
  const {speed,arc,coast,warp,auto,coastArc,verified,coastError=0,cutoff}=ion;
  check(!f.site && f.environment==='air' && f.field!==undefined && !f.result &&
    f.position[1]===ION_ALTITUDE && f.position[2]===-arc && f.velocity[2]===-speed &&
    range(speed,ION_SPEED+1e-8) && range(arc,1e15) && range(coastArc,ION_CIRCUMFERENCE) &&
    Number.isFinite(coastError) && Math.abs(coastError)<1 && [1,60,1000,3600,21600,86400].includes(warp) &&
    flag(coast) && flag(auto) && flag(verified) && (!verified || coast) &&
    (!coast || speed===ION_SPEED && range(cutoff,f.elapsed)));
  return {speed,arc,coast,warp,auto,coastArc,verified,coastError,cutoff};
}

function roundTrip(f,t) {
  const {phase,warp,throttle,pendingS,groundM,relief,coastS,orbitComplete,arcM,rendezvous,recoveredKJ,
    insertionTime,stationPhase,remainingS,turnAtS,turnTicks}=t;
  check(f.site==='runway' && isRoundTripDesign(f.blueprint) && !f.eva && !f.result &&
    ['climb','insertion','rendezvous','orbit','turn','braking','descent','reentry','landing'].includes(phase) &&
    range(warp,172800) && throttle===Number(phase==='insertion' || phase==='braking') &&
    range(pendingS,1) && range(groundM,100) && relief>0 && range(relief,1e6) && range(coastS,1e6) &&
    flag(orbitComplete) && range(arcM,1e15) && flag(rendezvous) && range(recoveredKJ,1e15));
  if (phase!=='climb') check(range(insertionTime,1e12) && Number.isFinite(stationPhase) && Number.isFinite(remainingS));
  if (phase==='orbit' || phase==='rendezvous') check(range(turnAtS,1e6) && turnAtS>coastS);
  if (phase==='turn') check(Number.isSafeInteger(turnTicks) && turnTicks>0 && turnTicks<=1e5);
  const trip={active:true,error:null,phase,warp,throttle,pendingS,groundM,relief,coastS,orbitComplete,arcM,
    rendezvous,recoveredKJ,insertionTime,stationPhase,remainingS,turnAtS,turnTicks};
  trip.station=insertionTime ? stationFix(f,trip) : null;
  return trip;
}

/** Keep the ordinary flight readable by the board. Guidance and stick settings live alongside it. */
export function flightCheckpoint({flight,trip,controls}) {
  const f=restoreFlight(flight.ion ? {...flight,result:null} : flight);
  check(!f.loads.length && (f.site || flight.ion));
  if (flight.ion) {
    f.ion=ionState(f,flight.ion);
    if (flight.result) f.ionFailure=flight.result;
  }
  if (trip?.active) f.roundTrip=roundTrip(f,trip);
  if (controls) {
    const {throttle,assist,translate,velocityHold}=controls;
    f.pilot={throttle,assist,translate,velocityHold};
  }
  return JSON.stringify(f);
}

/** Restore the vessel and guidance, never held keys or pointer events. */
export function readCheckpoint(text) {
  const raw=JSON.parse(text),flight=restoreFlight(raw);
  check(!flight.loads.length && (flight.site || raw.ion));
  if (raw.ion) {
    flight.ion=ionState(flight,raw.ion);
    if (raw.ionFailure) {
      check(typeof raw.ionFailure==='string' && raw.ionFailure.length<=256);
      flight.result=raw.ionFailure;
    }
  }
  const trip=raw.roundTrip && roundTrip(flight,raw.roundTrip);
  const pilot=raw.pilot;
  if (pilot) check(range(pilot.throttle,1) && flag(pilot.assist) && flag(pilot.translate) &&
    [null,'prograde','retrograde'].includes(pilot.velocityHold));
  return {flight,trip,pilot};
}
