import { STEP } from './yard-flight.mjs';
import { DOCKED, SHUTTERS } from './universe-signal.mjs';

// Distances are in hull radii. The outer dock sizes its magnetic cradle to the arrival.
export const LANE = 7;
export const SPAN = 48;
const SECONDS = 5;
const clamp = x=>Math.min(1,Math.max(-1,x));

export function aperture(c) {
  return c.reply==='open' ? .38 : .28;
}

// Apertures move ahead of the ship. On passing, each one freezes in its safe position.
export function shadow(index,progress) {
  if (index>=SHUTTERS) return 0;
  const phase=Math.max(0,Math.min(1,progress-index));
  return (index===1?-1:1)*(.47+.21*Math.sin(phase*Math.PI*2*(index===2?2:1)-.64));
}

/** Resume at the last safe rail. The transient controls and heat of the shade sail reset. */
export function approach(c) {
  return {
    progress:c.gate,x:c.gate===0 || c.gate===DOCKED ? 0 : shadow(c.gate-1,c.gate),
    speed:0,heat:0,guided:false,running:false,failure:null,
  };
}

/** One pilot tick in the derelict's field. Only cleared shutters and the dock persist. */
export function steer(c,run,axis) {
  if (!run.running || c.gate===DOCKED) return;
  const gate=c.gate, docking=gate===SHUTTERS;
  const progress=Math.min(gate+1,run.progress+STEP/(docking?3:SECONDS));
  const target=shadow(gate,progress);
  const command=run.guided || docking ? clamp((target-run.x)*7) : clamp(axis);
  run.speed+=(command*1.48-run.speed)*STEP*10;
  run.x=clamp(run.x+run.speed*STEP);
  const safe=Math.abs(target-run.x)<=aperture(c);
  // A veiled approach keeps the transmitter cold and leaves more cooling capacity.
  const flux=safe || docking ? -.57 : c.reply==='veil' ? .31 : .41;
  run.heat=Math.max(0,Math.min(1,run.heat+STEP*flux));
  run.progress=progress;
  if (run.heat>=1 || progress===gate+1 && !safe) {
    run.running=false;
    run.failure=run.heat>=1?'Shade sail overheated':'Shutter missed';
    return;
  }
  if (progress===gate+1) {
    c.gate++;
    if (c.gate===DOCKED) run.running=false;
    return true;
  }
}
