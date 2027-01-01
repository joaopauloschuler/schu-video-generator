import { showPilotSettings } from './pilot-deck.mjs';
import { canTestGravity } from './yard-controls.mjs';
import { sweepAngle } from './yard-wings.mjs';
import { canHoldVelocity, velocityAim } from './yard-velocity.mjs';
import { Euler, Quaternion } from '../../src/vidgen/data/three/three.core.js';
import { CATALOG, PITCH, isSailplane } from './yard-blueprint.mjs';
import { riseField } from './yard-glide.mjs';
import { fieldLift } from './yard-contra.mjs';
import { flightStability, loadPercent } from './yard-stability.mjs';
import { REACH, evaDistance, inspectFlight, worldDirection } from './yard-flight.mjs';
import { TRIP_HEAT, RESTART_HEAT, STORAGE_EFFICIENCY, batteryEnduranceS } from './yard-thermal.mjs';
import { el, exhaustReadingKW, force, heatPower, kW, momentum, node, number, reading, torque } from './yard-ui.mjs';

const percent = x => Math.round(100*x)+'%';
const metres = n => Math.abs(n)>=10000 ? number(n/1000,1)+' km' : number(n,1)+' m';
const velocity = n => n.toFixed(Math.abs(n)<10 ? 2 : 1)+' m/s';
const degrees = angle => Math.round(angle*180/Math.PI);
const two = n => String(Math.floor(n)).padStart(2,'0');
const health = value => value===1 ? 'Intact' : value ? Math.floor(value*100)+'%' : 'Destroyed';

function write(id,text) {
  const item = el(id);
  if (item.textContent!==text) item.textContent=text;
}

function velocityControls({flight:f,controls,options,locked,paused,trip}) {
  const row = el('flightVelocity');
  row.hidden = !options.trial || !f.site || !!f.ion || !!f.eva;
  if (row.hidden) return;
  const {velocityHold,assist} = controls;
  const unavailable = locked ? 'Ended' : f.grounded ? 'Ground' : !assist ? 'Assist off' :
    !canHoldVelocity(f) ? 'Too slow' : '';
  for (const name of ['Prograde','Retrograde']) {
    const button = el('flight'+name);
    button.disabled = paused || !!unavailable;
    button.setAttribute('aria-pressed',velocityHold===name.toLowerCase());
  }
  const state = trip?.active ? 'Auto' :
    unavailable || (!velocityHold ? 'Manual' : velocityAim(f,velocityHold).aligned ? 'Aligned' : 'Aiming');
  write('flightAim',state);
  el('flightAim').className = state==='Aligned' ? 'ready' : state==='Aiming' ? 'warn' : '';
}

function measure(f,approach,altitude) {
  const local = f.environment==='air' || !!f.site;
  const {x,y,z} = new Euler().setFromQuaternion(new Quaternion(...f.quaternion),'YXZ');
  const nose = worldDirection(f,[0,0,-1]);
  const forward = f.velocity.reduce((n,v,i) => n + v*nose[i],0);
  const days = Math.floor(f.elapsed/86400);
  const clock = days ? days+'d '+two(f.elapsed/3600%24)+':'+two(f.elapsed/60%60) : two(f.elapsed/60);
  write('flightTime',clock+':'+two(f.elapsed%60));
  write('flightSpeed',velocity(Math.hypot(...f.velocity)));
  write('flightRangeLabel',approach?.label ?? (local ? 'Altitude' : 'Range'));
  write('flightRange',approach ? approach.range.toFixed(2)+' m' : metres(local ? altitude ?? f.position[1] : Math.hypot(...f.position)));
  write('flightRateLabel',approach ? 'Closing' : local ? 'Climb' : 'Forward');
  write('flightRate',velocity(approach?.closing ?? (local ? f.velocity[1] : forward)));
  write('flightPitch',degrees(x)+'°');
  write('flightHeading',((360-degrees(y))%360)+'°');
  write('flightBank',degrees(-z)+'°');
  write('flightHeat',percent(f.heat));
  el('flightHeat').className = f.heat>=1 ? 'error' : f.heat>.8 ? 'warn' : '';
}

// Inspection assumes idle engines. Keep current ratings, inventory and safety
// latches, but show the last step's flows until the pilot changes the routing.
export function flightReport(f) {
  const report = inspectFlight(f), r = f.readings;
  if (!r?.recovery || r.heatInvalid || !report.contra ||
      f.bypassRecovery!==r.bypassRecovery || f.holdHeat!==r.holdHeat || f.field!==r.field ||
      f.sun?.mode!==r.solarMode || report.solar?.irradianceWm2!==r.solar?.irradianceWm2 ||
      (report.thermalReactor?.status!=='tripped' && report.thermalReactor?.status!==r.thermalReactor?.status) ||
      report.thermalReactor?.level!==r.thermalReactor?.level) return report;
  report.heatReadings = r;
  report.recovery = r.recovery;
  report.outputKW = r.outputKW;
  report.contra = { ...r.contra, intakeKW:report.contra.intakeKW,
    ...(f.environment!=='air' && fieldLift(r.contra.heatDrawKW,report.massKg,report.gravity)) };
  if (r.thermalBattery) {
    const { chargeKW,dischargeKW } = r.thermalBattery;
    Object.assign(report.thermalBattery,{chargeKW,dischargeKW});
    report.thermalBattery.enduranceS = batteryEnduranceS(report.thermalBattery);
  }
  if (r.thermalReactor && report.thermalReactor.status===r.thermalReactor.status) {
    report.thermalReactor = { ...r.thermalReactor, capacityKW:report.thermalReactor.capacityKW };
  }
  return report;
}

function stability({flight:f,controls,input},report) {
  const r = f.readings;
  const aiming = controls.velocityHold && !velocityAim(f,controls.velocityHold).aligned;
  const steering = !!(input.pitch || input.roll || input.yaw || input.align || aiming ||
    (!r?.thrustN && Math.hypot(...f.omega)>.01));
  const { visible, tone, axis, status, action, hint, time, limitNm, demandNm, deliveredNm, load } =
    flightStability(report,r,{ assist:controls.assist, steering });
  const strip = el('flightStability'), percent = limitNm ? loadPercent(load) : '—';
  strip.hidden = !visible || !!f.eva || !!f.grounded || !!f.result;
  if (!strip.hidden) {
    strip.className = tone;
    // A blocked axis can still leave torque available on the other two.
    write('gyroLoad','Gyro '+(axis && load ? percent+' · '+axis : axis ?? percent));
    el('gyroBar').parentElement.hidden = !!axis || !limitNm;
    el('gyroBar').style.width = load*100+'%';
    write('gyroHold',status);
    write('gyroAction',action);
  }
  if (el('flightSystems').hidden) return;
  const systems = r?.allocation?.systems ?? 1;
  const boost = report.gyroNm===0 ? 'Destroyed' : !limitNm || !systems ? 'Offline' :
    systems<1 || r?.allocation?.control<1 ? 'Power limited' : '+'+torque(report.gyroNm);
  const rows = [
    ['Gyro load',percent],
    ...(axis ? [['Gyro '+axis,status]] : []),
    ['Used / limit',reading(deliveredNm/1000,2)+' / '+torque(limitNm)],
    ...(demandNm>deliveredNm+1e-7 ? [['Requested',torque(demandNm)]] : []),
    ...(report.gyroNm!==undefined ? [['Gyro boost',boost]] : []),
    ['Time to limit',time],
    ['Capacity / axis','±'+momentum(report.wheelCapacityNms)],
    ...report.wheelMomentumNms.map((n,i) => ['Stored · '+'XYZ'[i],momentum(n)]),
  ];
  el('wheelReadings').replaceChildren(...rows.flatMap(([name,value]) => [node('dt',name),node('dd',value)]));
  el('wheelHint').className = tone;
  write('wheelHint',hint);
}

function readings(f,report) {
  const r = f.readings;
  const c = report.contra;
  const systemsPower = r?.allocation?.systems ?? 1;
  const rows = [
    ['Battery',number(f.batteryKWh,2)+' kWh'],
    ['Draw / supply',reading(r?.powerKW ?? 0,1)+' / '+kW(report.outputKW)],
    ...(c ? [
      ['Air density',reading(c.densityKgM3,3)+' kg/m³'],
      ['Air draw',kW(c.heatDrawKW-c.externalDrawKW)],
      ['External draw',kW(c.externalDrawKW)],
      ['Heat intake',kW(c.heatDrawKW)],
      ['Intake rating',kW(c.intakeKW)],
      ['Generation',kW(c.outputKW)],
      ['Local gravity',reading(report.gravity,2)+' m/s²'],
      ['Antigravity',force(c.liftN)],
    ] : []),
    ['Drive power',percent(r?.allocation.drive ?? 1)],
    ['Cooling power',percent(r?.allocation.cooling ?? 1)],
    ['Systems power',percent(systemsPower)],
    ['Thrust',number(r?.thrustN ?? 0)+' N'],
    ['Joint load',percent(r?.loadRatio ?? 0)],
    ...(report.wing ? [
      ['Stall · sea level',velocity(report.wing.stallMS)],
      ['Wing loading',number(report.wing.loading,1)+' kg/m²'],
      ['Aero lift',force((r?.liftN ?? 0)-(r?.contra?.liftN ?? 0))],
      ['Drag',force(r?.dragN ?? 0)],
    ] : []),
    ...Object.entries(report.propellant).map(([kind,kg]) => [kind==='mono' ? 'RCS' : kind, number(kg,2)+' kg']),
  ];
  el('flightReadings').replaceChildren(...rows.flatMap(([name,value]) => [node('dt',name),node('dd',value)]));
  write('flightWarning',report.errors[0] || report.warnings[0] || '');
}

function recoveryControls(f,report,locked) {
  const panel = el('recoveryControls');
  panel.hidden = el('recoveryReadout').hidden = !report.contra;
  if (panel.hidden) return;
  const r = report.heatReadings;
  const {engineKW,engineRecoveredKW,engineDrawKW,engineStoredKW,engineGasKW,reentryRecoveredKW,
    equipmentRecoveredKW,equipmentDrawKW,equipmentStoredKW,hullDrawKW} = report.recovery;
  const summary = [
    engineKW && 'Engine recovered '+heatPower(engineRecoveredKW)+' of '+heatPower(engineKW),
    reentryRecoveredKW && 'Reentry '+heatPower(reentryRecoveredKW),
    equipmentRecoveredKW && 'Equipment '+heatPower(equipmentRecoveredKW),
    hullDrawKW && 'Hull '+heatPower(hullDrawKW),
  ].filter(Boolean);
  el('recoveryReadout').hidden = !f.bypassRecovery && !summary.length;
  write('recoveryReadout',f.bypassRecovery ? 'Recovery bypassed' : summary.join(' · '));
  if (el('flightSystems').hidden) return;
  panel.inert = locked || !!f.eva;
  write('engineHeat',heatPower(engineKW));
  write('engineRecovered',heatPower(engineRecoveredKW));
  write('recoveryDraw',heatPower(engineDrawKW));
  el('recoveryStoredLabel').hidden = el('recoveryStored').hidden = !report.thermalBattery;
  write('recoveryStored',heatPower(engineStoredKW));
  el('engineExhaustLabel').hidden = el('engineExhaust').hidden = !engineGasKW;
  write('engineExhaust',heatPower(exhaustReadingKW(report)));
  write('reentryRecovered',heatPower(reentryRecoveredKW));
  write('equipmentDraw',heatPower(equipmentDrawKW));
  el('equipmentStoredLabel').hidden = el('equipmentStored').hidden = !report.thermalBattery;
  write('equipmentStored',heatPower(equipmentStoredKW));
  write('hullHeat',r ? heatPower(r.heatKW) : '—');
  write('hullDraw',heatPower(hullDrawKW));
  write('hullCooling',r ? heatPower(r.coolingKW) : '—');
  el('bypassRecovery').setAttribute('aria-pressed',f.bypassRecovery);
  write('bypassRecovery',f.bypassRecovery ? 'Resume recovery' : 'Bypass recovery');
  write('recoveryHint',!report.contra.intakeKW ? 'Offline · Repair the device.' :
    f.bypassRecovery ? 'Resume recovery to collect heat and cool the hull.' :
    !f.field && !f.ion ? 'Raise Field to draw heat from the hull.' :
    engineGasKW ? 'The device cools the hull before tapping hot gas. Unused gas escapes with the exhaust.' :
    'Equipment includes RCS, fission and powered blocks. Cooling includes hull draw and radiators.');
}

function batteryControls(f,{thermalBattery:battery,contra,solar,thermalReactor},locked) {
  const panel = el('thermalBatteryControls');
  panel.hidden = !battery;
  if (!battery) return;
  panel.inert = locked || !!f.eva;
  const { capacityKWh,storedKWh,chargeKW,dischargeKW,enduranceS } = battery;
  const stored = storedKWh && storedKWh<.1 ? reading(storedKWh*1000,3)+' Wh' : reading(storedKWh,3);
  write('thermalStored',stored+' / '+reading(capacityKWh,2)+' kWh');
  write('thermalInput',kW(chargeKW,2));
  write('thermalNet',kW(chargeKW*STORAGE_EFFICIENCY,2));
  write('thermalOutput',kW(dischargeKW,2));
  el('thermalEnduranceLabel').hidden = el('thermalEndurance').hidden = enduranceS===null;
  if (enduranceS!==null) write('thermalEndurance',reading(enduranceS,1)+' s');
  el('thermalHold').setAttribute('aria-pressed',f.holdHeat);
  el('thermalHold').disabled = !capacityKWh;
  write('thermalHold',f.holdHeat ? 'Allow discharge' : 'Hold charge');
  const needsRecovery = !storedKWh && f.bypassRecovery && contra?.intakeKW && !solar?.heatKW && !thermalReactor?.heatKW;
  write('thermalHint',!capacityKWh ? 'Offline · Repair battery' :
    needsRecovery && contra.reserveDemandKW ? 'Resume recovery. If the reserve stays empty, choose Hold charge.' :
    needsRecovery ? 'Resume recovery to store surplus heat.' :
    f.holdHeat ? 'Holding charge. Surplus heat can still enter.' :
    !storedKWh && contra?.reserveDemandKW ? 'Field needs more heat. Choose Hold charge to build a reserve.' :
    dischargeKW ? 'Time left assumes the current draw.' :
    chargeKW ? 'Storing '+percent(STORAGE_EFFICIENCY)+' of incoming heat.' :
    storedKWh ? 'Ready to cover a shortage.' : 'Lower Field to store surplus heat.');
}

function reactorControls(f,reactor,locked) {
  el('reactorControls').hidden = !reactor;
  if (!reactor) return;
  el('reactorControls').inert = locked || !!f.eva;
  const { level,status,capacityKW,heatKW,drawKW,unusedKW } = reactor;
  const running = status==='running', hot = f.heat>RESTART_HEAT;
  const states = { running:level ? 'Running' : 'Idle', stopped:'Stopped', scram:'Emergency shutdown', tripped:'Overheat trip' };
  write('reactorStatus',capacityKW ? states[status] : 'Offline · Repair reactor');
  el('reactorStatus').className = running && capacityKW ? 'ready' : 'warn';
  el('reactorLevel').value = Math.round(100*level);
  write('reactorPercent',percent(level));
  write('reactorToggle',running ? 'Stop' : 'Restart');
  el('reactorToggle').disabled = !running && (hot || !capacityKW);
  el('reactorScram').disabled = !running;
  write('reactorProduced',kW(heatKW));
  write('reactorDraw',kW(drawKW));
  el('reactorStoredLabel').hidden = el('reactorStored').hidden = !f.thermalKWh;
  if (f.thermalKWh) write('reactorStored',kW(reactor.storedKW));
  write('reactorUnused',kW(unusedKW));
  el('reactorUnused').className = unusedKW>.05 ? 'warn' : '';
  write('reactorSafety',running ? 'Unused heat warms the hull. Automatic shutdown at '+percent(TRIP_HEAT)+'.' :
    hot ? 'Cool to '+percent(RESTART_HEAT)+' to restart. Check radiators.' : 'Set output before restarting.');
}

function solarControls(f,solar,locked) {
  el('solarControls').hidden = !solar;
  if (!solar) return;
  const { mode, distanceAU, eclipse } = f.sun;
  el('solarMode').hidden = !solar.trackingM2;
  el('solarMode').value = mode;
  if (document.activeElement!==el('solarDistance')) el('solarDistance').value = distanceAU;
  el('solarControls').inert = locked || !!f.eva;
  write('solarEclipse',eclipse ? 'Return to sunlight' : 'Simulate eclipse');
  write('solarReadout',number(solar.projectedM2,1)+' m² facing Sun · '+reading(solar.irradianceWm2)+
    ' W/m² → '+kW(solar.heatKW,2)+' heat');
}

function field(f,c,burn) {
  el('fieldControl').hidden = !c || !!f.eva || !!f.ion;
  if (el('fieldControl').hidden) return;
  const hover = f.field==='hover';
  const vacuum = !c.densityKgM3 || (f.altitudeGravity && c.densityKgM3<1e-5);
  el('flightHover').setAttribute('aria-pressed',hover);
  const idle = !c.intakeKW || (vacuum && !c.availableKW && !f.sun && !f.thermalReactor && !f.thermalKWh &&
    (!burn || f.bypassRecovery));
  el('flightHover').hidden = !f.site && f.environment!=='air';
  el('flightHover').disabled = idle || el('flightHover').hidden;
  el('flightField').disabled = idle;
  const level = hover ? c.level : f.field;
  el('flightField').value = idle ? 0 : Math.round(100*level);
  write('fieldPercent',idle ? 'Off' : percent(level));
  const medium = f.sun?.eclipse ? 'Eclipse' : vacuum ? 'Vacuum' : number(c.temperatureK-273.15,1)+' °C';
  write('fieldAir',medium+' · '+kW(c.heatDrawKW)+' heat');
  write('fieldPower','→ '+kW(c.outputKW)+' electric');
  write('fieldLift',force(c.liftN)+' lift · '+reading(100*c.relief)+'% of weight');
}

/** Show relative wind angles during a glide and the rudder needed to centre the slip. */
export function glideInstruments(f,assist,brake) {
  if (f.result) return {};
  if (f.rolling) {
    const action = brake ? 'Braking' : assist ? 'Assist braking · B full' : 'B brake';
    return {hint:'Rollout · Q/E steer · '+action};
  }
  const g = f.readings?.glider;
  if (!g || g.vertical || f.grounded) return {};
  if (f.glideReleaseS) return {hint:'Glide · Centre controls through pullout'};
  if (Math.hypot(...f.velocity)<2) return {};
  const slip = degrees(g.slip);
  const rudder = Math.abs(slip)<2 ? '' : slip>0 ? ' E' : ' Q';
  const rate = (f.velocity[1]>0 ? 'Climb ' : 'Sink ')+Math.abs(f.velocity[1]).toFixed(1)+' m/s';
  const readout = 'AoA '+degrees(g.alpha)+'° · Slip '+slip+'°'+rudder+' · '+rate+(brake ? ' · Airbrake' : '');
  let hint;
  if (g.stalled) hint = g.alpha>0 ? 'STALL · W lower nose · Regain speed' : 'STALL · S raise nose';
  else if (!assist && g.alpha>.18) hint = 'High AoA · Ease nose down (W)';
  else if (f.position[1]<12 && f.velocity[1]<-2) hint = brake ? 'High sink · Release B' : 'High sink · Ease up (S)';
  else if (brake) hint = 'Release B before touchdown';
  return {readout,hint};
}

function sailplaneHint(f,assist,rising) {
  const height = f.position[1], speed = Math.hypot(f.velocity[0],f.velocity[2]);
  if (f.field === undefined) return 'Fit a lift device for takeoff';
  if (f.grounded && f.site==='pad') return 'Launchpad · Rise (R) to take off';
  if (height < 2 && speed < 1 && !f.velocity[1]) return 'Runway 36 · Rise (R) to take off';
  if ((f.sun || f.thermalReactor) && height>2000) {
    if (f.thermalReactor) return 'Field flight · G to brake · Adjust heat in Systems';
    if (f.sun.eclipse || f.sun.mode==='stowed') return 'Systems · Restore sunlight and track the Sun for sustained lift';
    if (!f.field && height>30000) return 'Field off · G to brake into hover';
    if (f.field==='hover' && height>30000) return Math.abs(f.velocity[1])>.1 ?
      'Hover · Braking vertical motion' : 'Solar hover · Systems to stow panels or try eclipse';
    if (rising) return 'Solar climb · Hover (G) to brake';
  }
  if (rising) return height < 65 ? 'At 65 m choose Hover (G)' : 'Choose Hover (G) or Glide (X)';
  if (f.field === 'hover') return height < 65 && speed < 5 ? 'Rise (R) to 65 m before gliding' : 'Glide (X) to switch off the field';
  if (f.field) return 'Rise (R) · Hover (G) · Glide (X)';
  if (height < 12 && speed>=5) return 'Level wings · Aim below 2 m/s sink';
  if (!assist) return 'Manual · Hold B for airbrakes';
  if (speed < 22) return 'Field off · Building airspeed';
  return 'Gliding · Bank with A / D · Release to level';
}

function targets(f,selected) {
  for (const id of ['flightTarget','flightPart']) {
    const select = el(id);
    const parts = [...f.blueprint.parts].sort((a,b) => (f.health[a.id]===1) - (f.health[b.id]===1));
    select.replaceChildren(new Option('Select a block',''),...parts.map(({id,type}) =>
      new Option((f.health[id]<1 ? '⚠ ' : '')+CATALOG[type].name+' · '+id,id)));
    select.value = selected ?? '';
  }
}

function suit(f,part) {
  const home = evaDistance(f), distance = part ? evaDistance(f,part.id) : home;
  const offset = (part ? part.at.map(n => n*PITCH) : f.eva.hatch).map((n,i) => n-f.eva.position[i]);
  const directions = offset.map((value,i) => {
    const label = (value<0 ? ['Left','Down','Fwd'] : ['Right','Up','Back'])[i];
    return Math.abs(value)>.1 ? label+' '+Math.abs(value).toFixed(1) : '';
  }).filter(Boolean);
  const damaged = part && f.health[part.id]<1;
  write('flightReach',(part ? health(f.health[part.id]) : 'Hatch')+' · '+metres(distance));
  write('flightHatch','Hatch '+metres(home)+' · Tether '+metres(f.eva.tetherM));
  write('flightDirection',distance>REACH ? directions.join(' · ')+' m' : damaged ? 'In repair range' : 'In reach');
  el('flightRepair').disabled = !damaged || distance>REACH;
  el('flightBoard').disabled = home>REACH;
}

/** Keep the flight window clear of the header, controls and any wide-screen side panels. */
export function flightInsets() {
  const window = el('flightWindow');
  const rect = window.getBoundingClientRect();
  const {height,top} = el('flightDeck').getBoundingClientRect();
  const side = id => getComputedStyle(el(id)).position==='absolute' ? 0 : el(id).offsetWidth;
  const context = el('flightContext');
  const overlay = getComputedStyle(context).getPropertyValue('--inset-top') ? context.offsetHeight : 0;
  return { top:rect.top-top+overlay, bottom:height-rect.bottom+top, left:side('flightContext'), right:side('flightSystems') };
}

export function createHud(s) {
  const f = s.flight;
  const pads = [...el('flightDeck').querySelectorAll('[data-hold]')];
  let blueprint, damage, nextUpdate = 0, blocked;
  write('flightTitle',s.options.title ?? f.blueprint.name);
  el('flightRetry').hidden = !s.options.retry;
  el('flightContextToggle').hidden = !s.options.context;
  write('flightContextToggle',s.options.context ?? '');

  function update(now=0) {
    if (now && now<nextUpdate) return;
    nextUpdate=now+90;
    const eva = !!f.eva, locked = s.locked;
    const report = flightReport(f), air = f.environment==='air';
    const region = !air ? 'Orbit' : f.altitudeGravity && f.position[1]>=100000 ? 'Space' : 'Air';
    write('flightLabel',(s.options.label ?? 'Flight')+' · '+region);
    const sailplane = air && isSailplane(f.blueprint);
    const rising = sailplane && !!report.contra && f.field===riseField(report);
    const damaged = f.blueprint.parts.filter(p => f.health[p.id]<1);
    if (s.selected && !(s.selected in f.health)) s.select(null);
    el('flightDrill').hidden = el('flightDrillHint').hidden = !s.options.trial || air;
    if (blueprint!==f.blueprint || damage!==damaged.length || el('flightBase').classList.contains('sailplane')!==sailplane) {
      blueprint=f.blueprint;
      el('flightBase').classList.toggle('sailplane',sailplane);
      el('flightMove').hidden = el('flightDrive').hidden = sailplane;
      const brake = el('flightBrake');
      brake.title = sailplane ? 'Hold for airbrakes or wheel brakes (B)' : 'Hold to brake (B)';
      brake.setAttribute('aria-label',brake.title);
      el('flightPresets').hidden = !sailplane || !report.contra;
      damage=damaged.length;
      targets(f,s.selected);
      write('flightSystemsToggle',damage ? 'Damage '+damage : 'Systems');
      el('flightSystemsToggle').classList.toggle('warn',!!damage);
    }
    const part = blueprint.parts.find(p => p.id===s.selected);
    measure(f,s.approach,report.altitude);
    stability(s,report);
    field(f,report.contra,report.burn);
    recoveryControls(f,report,locked);
    if (sailplane) {
      el('flightRise').disabled = !report.contra?.availableKW;
      el('flightRise').setAttribute('aria-pressed',rising);
      el('flightGlide').setAttribute('aria-pressed',f.field===0 && !!Math.hypot(...f.velocity));
    }
    write('flightFuel',number(report.fuelKg,report.fuelKg<100 ? 1 : 0)+' kg');
    showPilotSettings({throttle:s.throttle,translate:s.controls.translate,assist:s.controls.assist});
    write('flightPause',s.paused ? 'Resume' : 'Pause');
    el('flightPause').classList.toggle('primary',s.paused && !locked);
    el('flightPause').disabled = locked;
    if (blocked!==locked) {
      el('flightBase').inert = locked;
      el('flightPriority').disabled = el('flightDrill').disabled = locked;
      blocked=locked;
    }
    el('flightEngine').hidden = el('flightTurn').hidden = eva;
    el('flightSuit').hidden = el('flightTether').hidden = !eva;
    el('flightMove').classList.toggle('eva',eva);
    el('flightTranslate').disabled = s.paused || (!report.rcsN && !s.controls.translate);
    velocityControls(s);
    el('flightEVA').hidden = air || !!s.options.liveCourse;
    el('flightStage').hidden = !report.stage || !!s.options.liveCourse;
    write('flightStage','Stage '+report.stage);
    const sweep = el('flightSweep'), readout = el('wingReadout');
    sweep.hidden = eva || f.sweep===undefined || !!f.ion;
    if (!sweep.hidden) {
      sweep.disabled = locked || !report.commandNm || !blueprint.parts.some(p => p.type==='swingWing' && f.health[p.id]);
      sweep.setAttribute('aria-pressed',!!f.sweepTarget);
      write('sweepAction',f.sweepTarget ? 'Extend' : 'Sweep');
    }
    const instruments = sailplane ? glideInstruments(f,s.controls.assist,s.input.brake) : {};
    readout.hidden = eva || !el('flightMap').hidden || !!f.ion ||
      (!instruments.readout && sweep.hidden && !(air && report.wing && blueprint.parts.some(p => p.side)));
    if (!readout.hidden) {
      write('wingReadout',instruments.readout ?? [
        !sweep.hidden && ('Sweep '+degrees(sweepAngle(f.sweep))+'°'),
        air && report.wing && ('Stall '+number(report.wing.stallMS,1)+' m/s at sea level'),
        air && ('Lift '+force((f.readings?.liftN ?? 0)-(f.readings?.contra?.liftN ?? 0))),
      ].filter(Boolean).join(' · '));
    }
    const chute = blueprint.parts.some(p => p.type==='parachute' && f.health[p.id]);
    el('flightChute').hidden = !air || !chute;
    el('flightChute').disabled = f.chute;
    write('flightChute',f.chute ? 'Deployed' : 'Chute');
    for (const pad of pads) {
      const code = pad.dataset.hold;
      pad.classList.toggle('firing',s.controls.active(code));
      pad.disabled = s.paused || (!eva && !report.rcsN && (pad.parentElement===el('flightMove') || (code==='KeyB' && !sailplane) ||
        (s.controls.translate && pad.dataset.translate)));
    }
    if (eva) suit(f,part);
    if (!el('flightSystems').hidden) {
      const testGravity = canTestGravity(s);
      el('gravityControls').hidden = !testGravity;
      if (testGravity) {
        el('flightGravity').disabled = locked || eva;
        el('flightGravity').value = f.gravity ?? '';
        write('gravityReadout',reading(report.gravity,2)+' m/s² · '+force(report.contra?.liftN ?? 0)+' lift');
      }
      batteryControls(f,report,locked);
      reactorControls(f,report.thermalReactor,locked);
      solarControls(f,report.solar,locked);
      el('flightPriority').value = f.priority;
      write('flightHealth',part ? 'Condition · '+health(f.health[part.id]) : 'Tap a block to inspect it.');
      readings(f,report);
    }
    const state = f.result==='Crashed' ? 'Crashed · Touch down gently on level gear' :
      f.result || (s.paused && !locked ? 'Paused' :
      f.heat>1 && report.heatReadings?.coolingKW>report.heatReadings?.heatKW ? 'Overheated · Cooling' :
      f.heat>1 ? 'Overheating · Reduce thrust' :
      f.readings?.loadRatio>1 ? 'Joint overload · Reduce thrust' :
      report.thermalReactor?.status==='tripped' ? 'Reactor tripped · Check Systems' :
      report.thermalReactor?.unusedKW>.05 && f.heat>.65 && f.readings?.heatKW>f.readings?.coolingKW ?
        'Unused reactor heat · Reduce output in Systems' :
      sailplane ? instruments.hint ?? s.sailplaneHint ?? sailplaneHint(f,s.controls.assist,rising) :
      s.throttle && !f.readings?.thrustN && f.readings ? 'No thrust · Check fuel and power' :
      eva ? 'EVA · Move within '+REACH+' m' : '');
    write('flightState',state);
    el('flightState').hidden = !state;
    s.options.metrics?.(s,report);
  }
  return update;
}
