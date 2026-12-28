// All thermal reactors on a ship share a set point and safety latch.
export const TRIP_HEAT = .9, RESTART_HEAT = .5;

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

// The device has already drawn from air. Allocate the remaining draw once,
// taking free sunlight first. Uncollected sunlight never enters the hull.
export function allocateHeat({ contra, solar, thermalReactor }) {
  let remaining = contra?.externalDrawKW ?? 0;
  for (const source of [solar,thermalReactor]) {
    if (!source) continue;
    source.drawKW = Math.min(remaining,source.heatKW);
    source.unusedKW = source.heatKW - source.drawKW;
    remaining -= source.drawKW;
  }
}
