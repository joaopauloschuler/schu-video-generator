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
export function allocateHeat(report,thermal,state,dt=STEP,{
  engineWallKW=0,engineGasKW=0,reentryKW=0,equipmentKW=thermal.passiveKW ?? 0,
}={}) {
  const { solar,thermalReactor } = report;
  const { intake,cells,generationKW } = thermal;
  const bank = cells && storageLimits(cells,state,dt);
  // Engine walls and intercepted reentry heat share first claim on the collectors.
  const interceptedKW = RECOVERY_FRACTION*reentryKW;
  const wasteKW = engineWallKW + interceptedKW;
  const engineShare = wasteKW ? engineWallKW/wasteKW : 0;
  const reentryShare = wasteKW ? interceptedKW/wasteKW : 0;
  const capacityKW = state.bypassRecovery ? 0 : intake?.intakeKW ?? 0;
  let spareKW = capacityKW;
  function collect(kw) {
    const heatKW = Math.min(spareKW,kw);
    spareKW -= heatKW;
    return { heatKW,storedKW:0 };
  }
  const recovered = intake && collect(wasteKW);
  const equipment = intake && collect(RECOVERY_FRACTION*equipmentKW);
  // Taper transfer towards a cold hull. Draw only stored heat from the
  // start of the interval so new waste cannot be recovered twice.
  const heat = state.heat ?? 0;
  const hull = intake && collect(Math.min(heat*intake.intakeKW,heat*hullCapacityKJ(report)/dt));
  // Spare intake can tap hot gas before it leaves the nozzle. The bank's
  // independent exchanger can use the rest even at full Field.
  const gas = intake && { heatKW:capacityKW ? engineGasKW : 0, storedKW:0, chargeLossKW:0 };
  if (intake) {
    // Use the exact rating when full. Summing the shares can leave a false reserve demand.
    const recoveredKW = gas.heatKW>=spareKW ? capacityKW :
      recovered.heatKW + equipment.heatKW + hull.heatKW + gas.heatKW;
    report.contra = contraPerformance({
      ...intake, recoveredKW,
      externalKW:(solar?.heatKW ?? 0) + (thermalReactor?.heatKW ?? 0),
      reserveKW:bank?.outputLimitKW, reserveRatingKW:bank?.ratingKW,
    });
    report.outputKW = generationKW + report.contra.outputKW;
  }
  let remaining = report.contra?.externalDrawKW ?? 0;
  for (const source of [recovered,equipment,hull,solar,thermalReactor,gas]) {
    if (!source) continue;
    source.drawKW = Math.min(remaining,source.heatKW);
    source.unusedKW = source.heatKW - source.drawKW;
    remaining -= source.drawKW;
  }
  const exchanger = bank && capacityKW && {
    unusedKW:Math.max(0,engineWallKW-recovered.heatKW*engineShare),
  };
  if (bank) chargeBattery(report,bank,recovered,exchanger,equipment,gas);
  if (recovered) {
    const exchangerStoredKW = exchanger?.storedKW ?? 0;
    const wallDrawKW = recovered.drawKW * engineShare;
    const wallStoredKW = recovered.storedKW * engineShare + exchangerStoredKW;
    const engineWallRecoveredKW = Math.min(engineWallKW,wallDrawKW+wallStoredKW);
    const engineDrawKW = wallDrawKW + gas.drawKW;
    const engineStoredKW = wallStoredKW + gas.storedKW;
    report.recovery = {
      engineKW:engineWallKW+engineGasKW, engineWallKW, engineGasKW, engineWallRecoveredKW,
      engineDrawKW, engineChargeKW:engineStoredKW/STORAGE_EFFICIENCY, engineStoredKW,
      engineRecoveredKW:engineDrawKW+engineStoredKW, gasChargeLossKW:gas.chargeLossKW,
      engineExhaustKW:capacityKW ? gas.unusedKW : engineGasKW,
      engineHullKW:engineWallKW-engineWallRecoveredKW+gas.chargeLossKW,
      reentryKW, reentryRecoveredKW:(recovered.drawKW+recovered.storedKW)*reentryShare,
      equipmentKW, equipmentDrawKW:equipment.drawKW, equipmentStoredKW:equipment.storedKW,
      equipmentRecoveredKW:equipment.drawKW+equipment.storedKW,
      drawKW:recovered.drawKW+equipment.drawKW+gas.drawKW,
      storedKW:recovered.storedKW+exchangerStoredKW+equipment.storedKW+gas.storedKW,
      hullDrawKW:hull.drawKW,
    };
  }
  thermal.dt = dt;
}

function chargeBattery(report,bank,recovered,exchanger,equipment,gas) {
  // Even an empty reserve stays in discharge mode during a shortfall.
  // Hold charge sets the discharge rating (and hence demand) to zero.
  const demandKW = report.contra?.reserveDemandKW ?? 0;
  // Demand already excludes direct heat. Subtracting ambient heat from
  // total intake again can round down the last draw and leave a false reserve.
  bank.dischargeKW = Math.min(bank.outputLimitKW,demandKW);
  bank.enduranceS = batteryEnduranceS(bank);
  bank.chargeKW = 0;
  // Catch onboard heat first. Uncollected sunlight and exhaust leave the ship.
  for (const source of [recovered,exchanger,equipment,report.thermalReactor,report.solar,gas]) {
    if (!source) continue;
    const input = demandKW ? 0 : Math.min(source.unusedKW,bank.inputLimitKW-bank.chargeKW);
    source.storedKW = input * STORAGE_EFFICIENCY;
    if (source===report.solar || source===gas) {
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
