import { STEP } from './flight.mjs';
import { contraPerformance } from './yard-contra.mjs';

// All thermal reactors on a ship share a set point and safety latch.
export const TRIP_HEAT = .9, RESTART_HEAT = .5;
export const STORAGE_EFFICIENCY = .9;

export function reactorSettings(settings = { level:1, status:'running' }) {
  const { level, status } = settings ?? {};
  if (!Number.isFinite(level) || level<0 || level>1 ||
      !['running','stopped','scram','tripped'].includes(status)) {
    throw new Error('Invalid thermal reactor settings.');
  }
  return { level, status };
}

function trips(settings,heat) {
  return settings?.status==='running' && heat>=TRIP_HEAT;
}

export function tripReactor(f) {
  if (trips(f.thermalReactor,f.heat)) f.thermalReactor.status='tripped';
}

export function controlReactor(f,command) {
  if (!f.thermalReactor || f.eva || f.result) return;
  const { action, level } = command ?? {};
  if ((action===undefined && level===undefined) ||
      (action!==undefined && !['stop','scram','restart'].includes(action))) {
    throw new Error('Invalid thermal reactor command.');
  }
  const next = reactorSettings({ ...f.thermalReactor, level:level===undefined ? f.thermalReactor.level : level });
  if (action==='scram') next.status='scram';
  if (action==='stop' && next.status==='running') next.status='stopped';
  if (action==='restart' && f.heat<=RESTART_HEAT) next.status='running';
  f.thermalReactor = next;
}

export function reactorHeat(capacityKW,state) {
  const settings = reactorSettings(state.thermalReactor);
  if (trips(settings,state.heat)) settings.status='tripped';
  const heatKW = settings.status==='running' ? capacityKW * settings.level : 0;
  return { ...settings, capacityKW, heatKW };
}

// Bound each exchanger separately so empty or full cells cannot lend their
// transfer rate to other cells. The flight owns the inventory, keyed by part ID.
function storageLimits(cells,state,dt) {
  const bank = { capacityKWh:0, storedKWh:0, inputLimitKW:0, outputLimitKW:0, ratingKW:0 };
  for (const cell of cells) {
    const { b,h } = cell;
    const capacity = b.thermalKWh * h;
    const stored = Math.min(capacity,state.thermalKWh?.[b.id] ?? 0);
    const rating = state.holdHeat ? 0 : b.thermalDischargeKW * h;
    cell.inputKW = Math.min(b.thermalChargeKW * h,(capacity-stored)*3600/dt/STORAGE_EFFICIENCY);
    cell.outputKW = Math.min(rating,stored*3600/dt);
    bank.capacityKWh += capacity;
    bank.storedKWh += stored;
    bank.inputLimitKW += cell.inputKW;
    bank.outputLimitKW += cell.outputKW;
    bank.ratingKW += rating;
  }
  return bank;
}

/** Preview one heat budget without spending any flight inventory. */
export function allocateHeat(report,thermal={},state,dt=STEP) {
  const { solar,thermalReactor } = report;
  const { intake,cells,generationKW } = thermal;
  const bank = cells && storageLimits(cells,state,dt);
  if (intake) {
    report.contra = contraPerformance({
      ...intake, externalKW:(solar?.heatKW ?? 0) + (thermalReactor?.heatKW ?? 0),
      reserveKW:bank?.outputLimitKW, reserveRatingKW:bank?.ratingKW,
    });
    report.outputKW = generationKW + report.contra.outputKW;
  }
  let remaining = report.contra?.externalDrawKW ?? 0;
  for (const source of [solar,thermalReactor]) {
    if (!source) continue;
    source.drawKW = Math.min(remaining,source.heatKW);
    source.unusedKW = source.heatKW - source.drawKW;
    remaining -= source.drawKW;
  }
  if (!bank) return;
  bank.dischargeKW = Math.min(remaining,bank.outputLimitKW);
  bank.enduranceS = bank.dischargeKW ? bank.storedKWh*3600/bank.dischargeKW : null;
  bank.chargeKW = 0;
  // Capture surplus reactor heat first. Only heat retained in the cells
  // leaves the hull budget. The panels reject their own collection losses.
  for (const source of [thermalReactor,solar]) {
    if (!source) continue;
    const input = bank.dischargeKW ? 0 : Math.min(source.unusedKW,bank.inputLimitKW-bank.chargeKW);
    source.storedKW = input * STORAGE_EFFICIENCY;
    source.unusedKW -= source.storedKW;
    bank.chargeKW += input;
  }
  report.thermalBattery = bank;
  thermal.dt = dt;
}

/** Apply the planned transfers once, sharing flow in proportion to each cell's limits. */
export function transferHeat(f,{ report,thermal },dt) {
  if (!Number.isFinite(dt) || dt<=0) throw new Error('Invalid thermal transfer duration.');
  if (thermal.dt!==dt) allocateHeat(report,thermal,f,dt);
  const bank = report.thermalBattery;
  const charge = bank.chargeKW ? bank.chargeKW * STORAGE_EFFICIENCY / bank.inputLimitKW : 0;
  const discharge = bank.dischargeKW ? bank.dischargeKW / bank.outputLimitKW : 0;
  const inventory = {};
  bank.storedKWh = 0;
  for (const { b,h,inputKW,outputKW } of thermal.cells) {
    const change = (charge * inputKW - discharge * outputKW)*dt/3600;
    const stored = f.thermalKWh[b.id];
    const capacity = b.thermalKWh*h;
    // Avoid tiny residual flows from roundoff at either end of a transfer.
    const next = stored + change;
    inventory[b.id] = next<=0 || (change<0 && next<=Number.EPSILON*stored) ? 0 :
      next>=capacity || (change>0 && capacity-next<=Number.EPSILON*capacity) ? capacity : next;
    bank.storedKWh += inventory[b.id];
  }
  f.thermalKWh = inventory;
  thermal.dt = null;
  bank.enduranceS = bank.dischargeKW ? bank.storedKWh*3600/bank.dischargeKW : null;
}
