import { CATALOG, stats } from './yard-blueprint.mjs';
import { contraPerformance } from './yard-contra.mjs';
import { fullThrustStability, loadPercent } from './yard-stability.mjs';
import { antigravityHint, el, exhaustReadingKW, force, heatPower, kW, momentum, node, number, reading, torque } from './yard-ui.mjs';

const kg = n => number(n,1)+' kg';
const vector = v => v.map(n => number(n,2)).join('  ')+' m';

function gauge(name, text, ratio, warn = false) {
  const row = node('div','','gauge');
  row.append(node('span',name),node('b',text));
  if (ratio !== null) {
    const bar = node('div');
    const fill = node('i');
    fill.style.width = Math.min(100,ratio*100)+'%';
    bar.append(fill);
    row.append(bar);
  }
  if (warn) row.classList.add('warn');
  return row;
}

function list(values) {
  return values.flatMap(([key,value]) => [node('dt',key),node('dd',value)]);
}

function stability(report) {
  const { demandNm, limitNm, load, hold, warn } = fullThrustStability(report);
  const panel = node('section','','collector');
  panel.id = 'yardStability';
  panel.append(node('h3','Stability · Full thrust'),
    gauge('Gyro load',loadPercent(load),load,warn),
    gauge('Assist hold',hold,null,warn),
    node('small',reading(demandNm/1000,2)+' / '+torque(limitNm)+' · Ideal steady torque'));
  if (demandNm && warn) panel.append(node('small','Balance engines or add gyros.','warn'));
  return panel;
}

function collector({contra:c,solar,thermalReactor:reactor,thermalBattery:battery,burn,recovery}) {
  const panel = node('div','','collector');
  panel.append(node('h3',c ? 'Contraentropic Device' : 'Heat sources'));
  if (solar) panel.append(node('small',number(solar.areaM2,1)+' m² · '+kW(solar.heatKW)+' solar heat at 1 AU'));
  if (reactor) panel.append(node('small',kW(reactor.heatKW)+' reactor heat · '+kW(reactor.unusedKW)+' unused'));
  if (battery) panel.append(node('small',number(battery.capacityKWh,2)+' kWh heat capacity · '+heatPower(battery.chargeKW)+' gross input at idle'));
  if (c?.availableKW) {
    const medium = c.densityKgM3 ? number(c.temperatureK-273.15,1)+' °C air' : 'Vacuum';
    panel.append(node('b',force(c.liftN)+' lift · '+reading(c.relief*100)+'% of weight','ready'),
      node('small',medium+' · '+kW(c.heatDrawKW)+' intake → '+kW(c.outputKW)+' electric'));
  } else if (c && !burn) panel.append(node('small','Try the runway, solar thermal panels or a Nuclear Thermal Reactor.'));
  if (recovery?.equipmentKW) panel.append(node('small','Idle equipment · '+heatPower(recovery.equipmentDrawKW)+' to device'+
    (battery ? ' · '+heatPower(recovery.equipmentStoredKW)+' stored (net)' : '')));
  if (burn) {
    const {engineKW,engineDrawKW,engineChargeKW,engineStoredKW,equipmentRecoveredKW} = burn.recovery;
    const engineExhaustKW = exhaustReadingKW(burn);
    panel.append(node('b','Full throttle · '+heatPower(engineKW)+' engine heat'),
      node('small',heatPower(engineDrawKW)+' to device'+
        (battery ? ' · '+heatPower(engineChargeKW)+' to battery ('+heatPower(engineStoredKW)+' net)' : '')+
        (engineExhaustKW ? ' · '+heatPower(engineExhaustKW)+' lost in exhaust' : '')),
      node('small',heatPower(equipmentRecoveredKW)+' equipment recovered · '+kW(burn.outputKW)+' total electric'));
  }
  return panel;
}

export function showReport(r, mode, preview = false) {
  const limited = mode === 'engineering', ready = el('readiness');
  const { errors, warnings, cost, budget, loadRatio } = r;
  const state = errors.length ? 'Blocked' : 'Ready';
  const notes = warnings.length ? ' · '+warnings.length+(warnings.length===1 ? ' advisory' : ' advisories') : '';
  ready.textContent = (preview ? 'Preview · ' : '')+state+(errors.length ? ' · '+errors.length+' to fix' : notes);
  const tone = errors.length ? 'error' : warnings.length ? 'warn' : 'ready';
  ready.className = tone;
  document.querySelector('button[data-sheet="stats"]').dataset.tone = tone;

  const startKW = r.startKW ?? r.outputKW;
  const pair = (a,b,digits=1) => reading(a,digits)+' / '+kW(b,digits);
  const ratio = (a,b) => b ? a/b : a ? 1 : 0;
  const metrics = node('div','','values');
  for (const [title,text] of [
    ['Wet mass',kg(r.massKg)],['Thrust',force(r.thrustN)],
    ['Ideal Δv',number(r.deltaV)+' m/s'],['TWR',number(r.twr,3)],
    ...(r.wing ? [
      ['Stall · sea level',number(r.wing.stallMS,1)+' m/s'],
      ['Wing loading',number(r.wing.loading,1)+' kg/m²'],
    ] : []),
  ]) {
    const cell = node('div');
    cell.append(node('small',title),node('b',text));
    metrics.append(cell);
  }
  el('metrics').replaceChildren(
    metrics,
    stability(r),
    ...(r.wing ? [gauge('Lift vs mass',[
      Math.abs(r.wing.aft)<.005 ? 'Centred' : number(Math.abs(r.wing.aft),2)+' m '+(r.wing.aft>0 ? 'aft' : 'forward'),
      Math.abs(r.wing.lateral)>.005 && number(Math.abs(r.wing.lateral),2)+' m '+(r.wing.lateral>0 ? 'right' : 'left'),
    ].filter(Boolean).join(' · '),null,Math.abs(r.wing.lateral)>.15)] : []),
    ...(r.contra || r.solar || r.thermalReactor || r.thermalBattery ?
      [collector(r)] : []),
    gauge('Cost',number(cost)+(limited ? ' / '+number(budget) : ' / ∞')+' cr',limited ? cost/budget : null,limited && cost>budget),
    gauge(r.contra ? 'Start power' : 'Power',pair(r.powerKW,startKW),ratio(r.powerKW,startKW),r.powerKW>startKW),
    gauge('Hull heat / cooling',pair(r.heatKW,r.coolingKW,2),ratio(r.heatKW,r.coolingKW),r.heatKW>r.coolingKW),
    gauge('Joint load',number(100*loadRatio,1)+'%',loadRatio,loadRatio>1),
    gauge('Propellant',kg(r.fuelKg),r.fuelKg/r.massKg),
  );
  el('estimates').replaceChildren(...list([
    ['Dry mass',kg(r.dryMassKg)],
    ...Object.entries(r.propellant).map(([name,mass]) => [name,kg(mass)]),
    ['Burn',number(r.burnS,1)+' s'],['Acceleration',number(r.acceleration,3)+' m/s²'],
    ['RCS',force(r.rcsN)],['Drive torque',number(Math.hypot(...r.torqueNm),1)+' N·m'],
    ['Wheel storage',momentum(r.wheelCapacityNms)+' / axis'],
    ...(r.gyroNm ? [['Gyro boost','+'+torque(r.gyroNm)]] : []),
    ['Mass centre',vector(r.com)],['Thrust centre',r.thrustCenter ? vector(r.thrustCenter) : '—'],
    ['Battery',number(r.batteryKWh,1)+' kWh'],['Lift / drag',number(r.liftM2,1)+' / '+number(r.dragM2,1)+' m²'],
    ['Peak joint',r.weakId ?? '—'],['Next stage',r.stage || 'None'],['Crew',r.crew],['Payload',kg(r.payloadKg)],
  ]));
  const issues = el('checks');
  issues.replaceChildren();
  for (const [label,items,tone] of [['Before launch',errors,'error'],['Advisories',warnings,'warn']]) {
    if (items.length) issues.append(node('h3',label,tone),...items.map(message => node('p',message)));
  }
  if (!errors.length && !warnings.length) issues.append(node('p','All systems within limits.','ready'));
}

export function showPart(part, root) {
  const s = stats(part);
  const specs = [
    kg(s.massKg)+' dry',number(s.price)+' cr',
    s.fuel && (s.fuelKg ? kg(s.fuelKg)+' ' : '')+s.fuel,
    s.thrustN && force(s.thrustN), s.rcsN && force(s.rcsN)+' RCS',
    s.gyroNm && '+'+torque(s.gyroNm)+' steering',
    s.wheelCapacityNms && '±'+momentum(s.wheelCapacityNms)+' per axis',
    s.outputKW && '+'+kW(s.outputKW),s.powerKW && '−'+kW(s.powerKW),
    s.solarM2 && number(s.solarM2,1)+' m² aperture',
    s.thermalKW && kW(s.thermalKW)+' thermal output',
    s.thermalKWh && number(s.thermalKWh,2)+' kWh heat · '+kW(s.thermalChargeKW)+' in · '+kW(s.thermalDischargeKW)+' out',
    s.coolingKW && kW(s.coolingKW)+' cooling',s.heatKW && kW(s.heatKW)+(s.thrustN ? ' wall heat' : ' heat'),
    s.batteryKWh && number(s.batteryKWh,1)+' kWh',s.liftM2 && number(s.liftM2,1)+' m² lift',
    s.crew && s.crew+' crew',s.payloadKg && kg(s.payloadKg)+' payload',
  ].filter(Boolean);
  const location = part.at ? 'XYZ  '+part.at.join('  ')+(part.id === root ? ' · Root' : '') : 'New part';
  el('partInfo').replaceChildren(node('h2',CATALOG[part.type].name),node('b',location),node('small',specs.join(' · ')));
  if (s.hint) el('partInfo').append(node('small',s.hint));
  if (s.gyroNm) el('partInfo').append(node('small','Turns all three axes without propellant. Mount near the mass centre for faster turns. Draws Systems power continuously.'));
  if (s.solarM2) el('partInfo').append(node('small','Matte black panels supply heat only. Pair with a Contraentropic Device. Deploy, fix or stow in Systems.'));
  if (s.thermalKW) el('partInfo').append(node('small','Feeds a Contraentropic Device even in eclipse. Fit radiators and reduce output in Systems when heat goes unused.'));
  if (s.thermalKWh) el('partInfo').append(node('small','Starts empty. Lower Field or choose Hold charge to save heat. Stores 90% of input.'));
  if (s.intakeKW) {
    const c = contraPerformance({ intakeKW:s.intakeKW, temperatureK:288.15, densityKgM3:1.225 });
    el('partInfo').append(
      node('small',antigravityHint+' At standard Earth gravity, each watt of absorbed heat gives 1 N of lift. In zero gravity, the device still generates electricity but no lift.'),
      node('small','Raise Field to recover engine, reentry and equipment heat. The device cools the hull before drawing from hot gas.'),
      node('small','At sea level · '+kW(c.heatDrawKW)+' heat → '+kW(c.outputKW)+' electric + '+force(c.liftN)+' lift','ready'));
  }
}
