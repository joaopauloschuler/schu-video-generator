import { missionAxes, missionCode, missionCommand } from './mission-keys.mjs';
import { titanNavigation, titanObservation } from './titan-flight.mjs';
import { titanHeight } from './titan-world.mjs';
import { titanFlightInstruments, titanFlightLabels } from './titan-flight-guidance.mjs';
import { iceLanding } from './europa-ice.mjs';
import { europaIceInstruments, europaIceLabels, europaIceHelp } from './europa-ice-guidance.mjs';
import { armTarget, europaDiving, subTarget } from './europa-sub.mjs';
import { europaSubInstruments, europaSubLabels, europaSubHelp } from './europa-sub-guidance.mjs';
import { PING_SECONDS } from './europa-ocean.mjs';
import { proximaTransferPlan } from './proxima-transfer.mjs';
import { proximaTransferInstruments, proximaTransferLabels, proximaTransferHelp } from './proxima-transfer-guidance.mjs';
import { proximaLeg } from './proxima-legs.mjs';
import { europaLeg } from './europa-legs.mjs';

export function expeditionLabels(f) {
  if (f.destination==='proxima') return proximaTransferLabels(f);
  if (f.destination==='europa') return europaDiving(f) ? europaSubLabels(f) : europaIceLabels(f);
  const {KeyA,KeyD,KeyW,KeyS,KeyE,Space} = titanFlightLabels(f);
  return {KeyA,KeyD,KeyW,KeyS,KeyE,Space};
}

export function expeditionCommands(run) {
  const f = run.flight;
  return {
    enabled:code => Object.hasOwn(expeditionLabels(f),missionCommand(f.stage,code)),
    tap:code => run.tap(missionCommand(f.stage,code)),
    read:held => missionAxes(f.stage,command => held(missionCode(f.stage,command))),
  };
}

function survey(f) {
  const target = titanNavigation(f), data = titanFlightInstruments(f);
  const clearance = f.altitude-Math.max(0,titanHeight(f.x,f.y));
  const turn = (target.turn<0 ? 'A left ' : 'D right ')+Math.round(Math.abs(target.turn))+'°';
  const course = Math.abs(target.turn)>4 && target.distance>target.radius ? turn : 'Hold course';
  if (!data.warning) {
    const action = clearance>1650 ? 'W down to 1,400 m' : 'Scan inside 730 m';
    data.message = titanObservation(f)?.id==='island' ? 'Tap Space to photograph Huygens Island' : course+' · '+action;
  }
  data.metrics[2] = ['Fuel', Math.floor(Object.values(f.fuelKg).reduce((a,b)=>a+b,0)), 'kg', Math.round(f.speed)+' m/s'];
  return data;
}

export function expeditionPanel(f) {
  const titan = f.destination==='titan', europa = f.destination==='europa', diving = europaDiving(f);
  const title = titan ? 'Huygens Island' : (europa ? europaLeg : proximaLeg)(f.stage).name;
  const data = titan ? survey(f) : !europa ? proximaTransferInstruments(f) :
    diving ? europaSubInstruments(f) : europaIceInstruments(f);
  if (f.stage==='europaLanded') {
    data.message = 'Tap Space to launch the sub through the open bore';
    data.metrics[3] = ['Bore','Open','','Sub ready'];
  }
  if (f.stage==='proximaSail') {
    data.metrics[0] = ['Blocks',f.blueprint.parts.length,'','installed'];
  }
  if (f.success) data.message = 'Mission complete · '+f.result;
  else if (f.result) {
    const tip = f.result==='Insufficient thrust' ? 'Check fuel, power and forward thrust.' : titan ?
      'Stay over the sea at 1,400 m. Turn toward the gold fix.' :
      (!europa ? proximaTransferHelp : diving ? europaSubHelp : europaIceHelp)(f);
    data.message = f.result+' · '+tip;
  }
  return {title,...data};
}

const steer = n => Math.max(-1,Math.min(1,n));
function navigateSub(f) {
  if (f.stage==='subArm') {
    const {east,north,down,inside} = armTarget(f);
    return inside ? {brake:true} : {right:steer(east),up:steer(north),forward:-steer(down)};
  }
  if (f.subCoupling) return {};
  const p = subTarget(f);
  if (p.ready && f.subMapped || !f.subPings || !f.subMapped && p.distance<72 && f.subPulse===PING_SECONDS) {
    return {brake:true};
  }
  if (p.inside) return {};
  if (Math.abs(p.down)>2) return {forward:-steer(p.down/3)};
  if (p.name==='Cave' && Math.abs(p.east)>3) return {right:steer(p.east/4)};
  return {up:steer(p.north/5),right:steer(p.east/5)};
}

// The assisted pilot sends the same commands as the player. These cues
// follow live measurements, including winds and ballast pump lag.
export function expeditionPilot(f) {
  if (f.destination==='titan') {
    const target = titanNavigation(f);
    return {right:steer((target.turn-.15*f.bank)/12),up:steer((1400-f.altitude)/180),
      brake:titanObservation(f)?.id==='island'};
  }
  if (f.destination==='europa') {
    if (europaDiving(f)) return navigateSub(f);
    if (f.iceLanded) return {brake:f.elapsed-f.landedAt>=1.5};
    const {stopX,stopY,clearance} = iceLanding(f);
    return {right:-steer(stopX/4),up:-steer(stopY/4),forward:clearance<=8 ? 1 : 0};
  }
  const p = proximaTransferPlan(f);
  if (f.stage==='proximaSail') return {brake:true};
  if (f.stage==='proximaBeam') return {right:f.crossingTime ? steer(2*(p.targetX-f.trimX)) : 1};
  if (p.band!==undefined) return {right:Math.sign(p.targetX-f.trimX),up:Math.sign(p.targetY-f.trimY)};
  if (p.tether) return p.ready ? {brake:true} : {right:steer(p.dx),up:steer(p.dy)};
  return {brake:!f.brakeArmed || p.ready};
}
