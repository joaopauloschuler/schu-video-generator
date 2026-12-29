import { wheelProjection } from './yard-engineering.mjs';
import { number } from './yard-ui.mjs';

export function loadPercent(fraction) {
  if (fraction>0 && fraction<.01) return '<1%';
  if (fraction>1 && fraction<1.01) return '>100%';
  return Math.round(fraction*100)+'%';
}

function duration(seconds) {
  if (!Number.isFinite(seconds)) return '—';
  if (seconds===0) return '0 s';
  if (seconds<.1) return '<0.1 s';
  if (seconds<120) return '≈'+number(seconds,seconds<10 ? 1 : 0)+' s';
  if (seconds<3600) return '≈'+number(seconds/60,1)+' min';
  if (seconds<86400) return '≈'+number(seconds/3600,1)+' h';
  return seconds<86400000 ? '≈'+number(seconds/86400,1)+' d' : '>999 d';
}

/** Ideal, powered wheels opposing the drive torque of the current design or preview. */
export function fullThrustStability(report) {
  const { limitNm, marginNm, saturationS } = wheelProjection(report);
  const demandNm = report.turnAxis ? Math.hypot(...report.torqueNm) : 0;
  const load = limitNm ? demandNm/limitNm : 0;
  const hold = !report.grossThrustN ? 'No main thrust' : !demandNm ? 'Balanced' :
    !limitNm || marginNm<0 ? 'No hold' : duration(saturationS);
  return { demandNm, limitNm, load, hold, warn:load>=.9 || !!demandNm && saturationS<=5 };
}

/** Use delivered torque for the gauge, but retain the request when a wheel stops responding. */
export function flightStability(report, readings, {assist=true, steering=false}={}) {
  const { wheelCapacityNms:capacity, wheelMomentumNms:stored } = report;
  const burn = readings?.thrustN>0;
  // Ignore cancellation noise on a full axis without hiding a small ion drive.
  const noise = Math.max(1e-9,(readings?.thrustN ?? 0)*1e-10);
  const demand = (readings?.wheelDemandNm ?? [0,0,0]).map(n => Math.abs(n)>noise ? n : 0);
  const { limitNm, available, saturated, marginNm, saturationS } = wheelProjection(report,demand,readings?.allocation);
  const demandNm = Math.hypot(...demand);
  const deliveredNm = Math.hypot(...demand.map((n,i) => n ? readings.wheelDeliveredNm[i] : 0));
  const load = available ? Math.min(1,deliveredNm/limitNm) : 0;
  const peak = Math.max(...stored.map(Math.abs));
  const high = capacity>0 && peak>=.9*capacity;
  const filling = high && stored.some((n,i) => Math.abs(n)>=.9*capacity && n*demand[i]<0);
  const state = { limitNm, demandNm, deliveredNm, load, time:duration(saturationS),
    visible:burn || high || !available || (steering && load>0), tone:'', action:'' };
  if (!available) {
    const command = !!report.commandNm;
    return { ...state, tone:'error', status:command ? 'No power' : 'No command', action:'No hold', time:'—',
      hint:command ? 'Restore electrical power for attitude control.' : 'Repair a command block to steer.' };
  }
  if (saturated) {
    const axis = 'XYZ'[stored.findIndex((n,i) => Math.abs(n)>=capacity && n*demand[i]<0)];
    return { ...state, axis, tone:'error', status:'Saturated', action:burn ? 'Cut thrust' : 'Reverse torque',
      hint:'A wheel is full. Cut thrust and apply opposite torque to unload that axis.' };
  }
  if (!demandNm && high) {
    const axis = 'XYZ'[stored.findIndex(n => Math.abs(n)===peak)];
    return { ...state, axis, tone:'warn', status:peak>=capacity ? 'Full' : 'Nearly full',
      action:!assist && burn ? 'Assist off' : 'Reverse torque',
      hint:'Coasting keeps stored momentum. Apply opposite torque to unload the wheel.' };
  }
  if (!assist && !steering) {
    return { ...state, tone:burn && report.turnAxis ? 'warn' : '', status:'Assist off', action:'No hold',
      hint:'Enable Assist to counter offset thrust automatically.' };
  }
  if (!demandNm) {
    return { ...state, status:burn && !report.turnAxis ? 'Balanced' : 'No wheel load',
      hint:'No wheel torque requested. Stored momentum persists during coast.' };
  }
  if (steering) {
    return { ...state, status:marginNm<0 ? 'Max torque' : 'Limit '+state.time,
      action:'Turning', time:marginNm<0 ? '—' : state.time,
      hint:'Steering changes wheel load. Release the controls for an attitude hold estimate.' };
  }
  if (marginNm<0) {
    return { ...state, tone:'error', status:'Overload', action:burn ? 'Cut thrust' : 'No hold', time:'—',
      hint:'Torque demand exceeds the wheel limit. Reduce thrust or add gyros.' };
  }
  const warn = filling || saturationS<=5 || load>=.9;
  return { ...state, tone:warn ? 'warn' : '', status:'Hold '+state.time,
    action:warn ? burn ? 'Lower throttle' : 'Near limit' : '',
    hint:'Assumes constant torque. Reduce throttle before the first wheel fills.' };
}
