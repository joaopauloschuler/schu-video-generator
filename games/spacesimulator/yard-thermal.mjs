import { STEP } from './flight.mjs';
import { contraPerformance } from './yard-contra.mjs';

// All thermal reactors on a ship share a set point and safety latch.
export const TRIP_HEAT = .9, RESTART_HEAT = .5;
export const STORAGE_EFFICIENCY = .9;
export const RECOVERY_FRACTION = .8;
export const hullCapacityKJ = report => Math.max(50,report.dryMassKg * .5);
export const batteryEnduranceS = ({storedKWh,dischargeKW}) => dischargeKW ? storedKWh*3600/dischargeKW : null;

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
export function allocateHeat(report,thermal,state,dt=STEP,engineKW=0,reentryKW=0,equipmentKW=thermal.passiveKW ?? 0) {
  const { solar,thermalReactor } = report;
  const { intake,cells,generationKW } = thermal;
  const bank = cells && storageLimits(cells,state,dt);
  const wasteKW = engineKW + reentryKW;
  // Main engines and reentry share first claim on the collectors. Field
  // regulates conversion, so surplus can still charge a bank with Field off.
  let spareKW = state.bypassRecovery ? 0 : intake?.intakeKW ?? 0;
  function collect(kw) {
    const heatKW = Math.min(spareKW,RECOVERY_FRACTION*kw);
    spareKW -= heatKW;
    return { heatKW,storedKW:0 };
  }
  const recovered = intake && collect(wasteKW);
  const equipment = intake && collect(equipmentKW);
  // Taper transfer towards a cold hull. Draw only stored heat from the
  // start of the interval so new waste cannot be recovered twice.
  const heat = state.heat ?? 0;
  const hull = intake && {
    heatKW:Math.min(spareKW,heat*intake.intakeKW,heat*hullCapacityKJ(report)/dt),
  };
  if (intake) {
    report.contra = contraPerformance({
      ...intake, recoveredKW:recovered.heatKW + equipment.heatKW + hull.heatKW,
      externalKW:(solar?.heatKW ?? 0) + (thermalReactor?.heatKW ?? 0),
      reserveKW:bank?.outputLimitKW, reserveRatingKW:bank?.ratingKW,
    });
    report.outputKW = generationKW + report.contra.outputKW;
  }
  let remaining = report.contra?.externalDrawKW ?? 0;
  for (const source of [recovered,equipment,hull,solar,thermalReactor]) {
    if (!source) continue;
    source.drawKW = Math.min(remaining,source.heatKW);
    source.unusedKW = source.heatKW - source.drawKW;
    remaining -= source.drawKW;
  }
  const engineShare = wasteKW ? engineKW/wasteKW : 0;
  // The bank's own exchanger can catch the other 20% of the engine heat
  // handled by working collectors. It cannot feed the field directly.
  const exchanger = bank && recovered && {
    unusedKW:recovered.heatKW * engineShare / RECOVERY_FRACTION * (1-RECOVERY_FRACTION),
  };
  if (bank) chargeBattery(report,bank,[recovered,exchanger,equipment,thermalReactor,solar]);
  if (recovered) {
    const exchangerStoredKW = exchanger?.storedKW ?? 0;
    const engineDrawKW = recovered.drawKW * engineShare;
    const engineStoredKW = recovered.storedKW * engineShare + exchangerStoredKW;
    report.recovery = {
      engineKW, reentryKW, engineDrawKW, engineStoredKW, engineRecoveredKW:engineDrawKW+engineStoredKW,
      reentryRecoveredKW:wasteKW ? (recovered.drawKW+recovered.storedKW)*reentryKW/wasteKW : 0,
      equipmentKW, equipmentDrawKW:equipment.drawKW, equipmentStoredKW:equipment.storedKW,
      equipmentRecoveredKW:equipment.drawKW+equipment.storedKW,
      drawKW:recovered.drawKW+equipment.drawKW, storedKW:recovered.storedKW+exchangerStoredKW+equipment.storedKW,
      hullDrawKW:hull.drawKW,
    };
  }
  thermal.dt = dt;
}

function chargeBattery(report,bank,sources) {
  // Even an empty reserve stays in discharge mode during a shortfall.
  // Hold charge sets the discharge rating (and hence demand) to zero.
  const demandKW = report.contra?.reserveDemandKW ?? 0;
  // Demand already excludes direct heat. Subtracting ambient heat from
  // total intake again can round down the last draw and leave a false reserve.
  bank.dischargeKW = Math.min(bank.outputLimitKW,demandKW);
  bank.enduranceS = batteryEnduranceS(bank);
  bank.chargeKW = 0;
  // Capture heat that would warm the hull first. Panels reject only uncollected sunlight.
  for (const source of sources) {
    if (!source) continue;
    const input = demandKW ? 0 : Math.min(source.unusedKW,bank.inputLimitKW-bank.chargeKW);
    source.storedKW = input * STORAGE_EFFICIENCY;
    if (source===report.solar) {
      source.chargeLossKW = input - source.storedKW;
      source.unusedKW -= input;
    } else source.unusedKW -= source.storedKW;
    bank.chargeKW += input;
  }
  report.thermalBattery = bank;
}

/** Apply the planned transfers once, sharing flow in proportion to each cell's limits. */
export function transferHeat(f,{ report,thermal },dt) {
  if (!(dt>0) || thermal.dt!==dt) throw new Error('Invalid thermal transfer duration.');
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
  bank.enduranceS = batteryEnduranceS(bank);
}
