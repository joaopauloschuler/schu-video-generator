import test from 'node:test';
import assert from 'node:assert/strict';
import { Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { edit, newBlueprint, starter } from './yard-blueprint.mjs';
import { analyze, createFlight, impact, inspectFlight, restoreFlight, stage, STEP, stepFlight } from './yard-flight.mjs';
import { G, vehicle } from './yard-engineering.mjs';
import { createIonFlight, stepIonFlight } from './yard-ion.mjs';
import { createHud, flightReport } from './yard-hud.mjs';
import { runSystems, stress } from './yard-systems.mjs';

const near = (a,b) => assert.ok(Math.abs(a-b)<1e-8,a+' != '+b);
const add = (bp,type,at,options) => edit(bp,{op:'add',type,at,...options});
const rocket = add(add(newBlueprint(),'tank',[0,0,1]),'chemical',[0,0,2]);
const craft = add(rocket,'contra',[-1,0,0],{stage:1});
const bank = add(craft,'thermalBattery',[1,0,0]);
const fourDevices = [[0,1,0],[0,-1,0],[0,0,-1]].reduce((bp,at)=>add(bp,'contra',at),bank);
const id = (bp,type) => bp.parts.find(p=>p.type===type).id;

test('a cold pad burn charges at full Field without diverting any device power or lift',()=>{
  const f = createFlight(bank,{site:'pad',gravity:9.81});
  const bare = createFlight(craft,{site:'pad',gravity:9.81});
  const bypass = restoreFlight(f);
  const controls = {throttle:1,field:1};
  stepFlight(f,controls);
  stepFlight(bare,controls);
  stepFlight(bypass,{...controls,bypassRecovery:true});
  const {recovery:r,thermalBattery:b,contra,heatKW} = f.readings;
  near(r.engineDrawKW,11.2);
  near(r.engineDrawKW,bare.readings.recovery.engineRecoveredKW);
  near(contra.outputKW,bare.readings.contra.outputKW);
  near(contra.liftN,bare.readings.contra.liftN);
  near(r.engineDrawKW+b.chargeKW,r.engineKW);
  near(r.engineStoredKW,2.52);
  near(b.storedKWh,r.engineStoredKW*STEP/3600);
  near(r.hullDrawKW+b.dischargeKW,0);
  near(r.equipmentDrawKW,.8);
  near(heatKW,.2+.28);
  near(bare.readings.heatKW,heatKW+r.engineStoredKW);
  near(bypass.readings.heatKW,15);
  near(bypass.readings.thermalBattery.storedKWh,0);
});

for (const site of ['pad','985 m']) test('four devices cool the hull and charge at full Field · '+site,()=>{
  const f = createFlight(fourDevices,site==='pad' ? {site} : {environment:'air',position:[0,985,0]});
  f.field = 1;
  f.heat = 1.2;
  const bypass = restoreFlight(f);
  const preview = inspectFlight(f);
  stepFlight(f,{throttle:1});
  stepFlight(bypass,{throttle:1,bypassRecovery:true});
  const {contra,recovery:r,heatKW,coolingKW,thrustN} = f.readings;
  assert.ok(thrustN>0 && (site==='pad' ? contra.ambientKW>599 : contra.ambientKW<599));
  near(contra.wasteKW,0);
  near(r.engineDrawKW,14*.8);
  near(r.engineStoredKW,14*.2*.9);
  near(r.engineRecoveredKW,r.engineDrawKW+r.engineStoredKW);
  near(r.drawKW+r.storedKW,r.engineRecoveredKW+r.equipmentRecoveredKW);
  near(r.hullDrawKW,600-r.drawKW);
  near(contra.externalDrawKW,r.drawKW+r.hullDrawKW);
  near(heatKW,1+14-r.engineRecoveredKW-r.equipmentRecoveredKW);
  near(preview.heatKW,heatKW);
  near(preview.burn.thermalBattery.chargeKW,14*.2);
  near(preview.burn.recovery.engineStoredKW,r.engineStoredKW);
  near(preview.burn.recovery.hullDrawKW,r.hullDrawKW);
  near(preview.coolingKW,coolingKW);
  near(coolingKW,r.hullDrawKW);
  near(f.heat,1.2+(heatKW-coolingKW)*STEP/(.5*preview.dryMassKg));
  near(bypass.readings.thrustN,thrustN);
  near(bypass.readings.heatKW,15);
  near(bypass.readings.coolingKW,0);
  near(bypass.readings.thermalBattery.chargeKW,0);
  assert.ok(f.heat<1.2 && bypass.heat>1.2);
  // Overheat damages the main engine as the hull cools.
  let expected = 2.52*STEP/3600;
  for (let i=1;i<2/STEP;i++) {
    expected += 2.52*f.health[id(fourDevices,'chemical')]*STEP/3600;
    stepFlight(f,{throttle:1});
  }
  near(f.thermalKWh[id(fourDevices,'thermalBattery')],expected);
  near(f.readings.thermalBattery.storedKWh,expected);
  assert.ok(f.heat<1);
});

test('only remaining field draw can cool the hull, including on a damaged ship in vacuum',()=>{
  const f = createFlight(bank,{gravity:0});
  f.heat = .9;
  f.health[id(bank,'contra')] = .5;
  stepFlight(f,{throttle:1,field:.5});
  const {contra,recovery:r,thermalBattery:b,liftN} = f.readings;
  near(r.drawKW,15*.8);
  near(r.hullDrawKW,150*.5*.5-r.drawKW);
  near(contra.outputKW,.4*(r.drawKW+r.hullDrawKW));
  near(liftN+b.dischargeKW,0);
  near(b.chargeKW,14*.2);
  stepFlight(f,{field:0});
  near(f.readings.recovery.hullDrawKW+f.readings.coolingKW,0);
  f.health[id(bank,'contra')] = 0;
  stepFlight(f,{field:1});
  near(f.readings.recovery.hullDrawKW+f.readings.coolingKW,0);
});

test('roundoff from filling a damaged collector with hull heat cannot block engine charging',()=>{
  const f = createFlight(bank,{field:1});
  f.health[id(bank,'contra')] = .82;
  f.heat = 1;
  stepFlight(f,{throttle:.99});
  const {contra,recovery:r,thermalBattery:b} = f.readings;
  near(r.drawKW+r.hullDrawKW,contra.intakeKW);
  assert.equal(contra.reserveDemandKW,0);
  near(b.chargeKW,14*.99*.2);
  near(b.storedKWh,b.chargeKW*.9*STEP/3600);
});

test('the engine exchanger obeys cell rate, remaining capacity and damaged collector limits',()=>{
  const f = createFlight(bank,{holdHeat:true});
  const cell = id(bank,'thermalBattery');
  f.health[cell] = .01;
  stepFlight(f,{throttle:1,field:1});
  near(f.readings.thermalBattery.chargeKW,1.5);
  near(f.readings.recovery.engineStoredKW,1.5*.9);
  near(f.readings.heatKW,.2+2.8-1.5*.9);
  f.thermalKWh[cell] = .12-.3*STEP/3600;
  stepFlight(f,{throttle:1});
  near(f.thermalKWh[cell],.12);
  near(f.readings.recovery.engineStoredKW,.3);
  stepFlight(f,{throttle:1});
  near(f.readings.thermalBattery.chargeKW,0);
  near(f.readings.recovery.engineRecoveredKW,11.2);
  f.thermalKWh[cell] = 0;
  f.health[id(bank,'contra')] = .02;
  stepFlight(f,{throttle:1});
  near(f.readings.recovery.engineDrawKW,3);
  near(f.readings.thermalBattery.chargeKW,3*.2/.8);
  near(f.readings.heatKW,1+14-3-3*.2/.8*.9);
});

test('Field off banks engine heat once, including the portion outside direct conversion',()=>{
  const f = createFlight(bank,{field:0});
  stepFlight(f,{throttle:1});
  const {recovery:r,thermalBattery:b,contra,heatKW} = f.readings;
  near(r.engineDrawKW+contra.heatDrawKW+b.dischargeKW,0);
  near(b.chargeKW,14+.8);
  near(r.engineStoredKW,14*.9);
  near(r.equipmentStoredKW,.8*.9);
  near(heatKW+r.engineStoredKW+r.equipmentStoredKW,15);
});

test('only Hold charge banks engine heat during a persistent Field or hover shortfall',()=>{
  for (const field of [1,.5,'hover']) {
    const f = createFlight(bank,{field});
    const burn = {throttle:1};
    stepFlight(f,{...burn,holdHeat:true});
    const stored = f.readings.thermalBattery.storedKWh;
    const directKW = field===.5 ? 6 : 12;
    near(stored,(14+.8-directKW)*.9*STEP/3600);
    near(f.readings.recovery.engineDrawKW,Math.min(11.2,directKW));
    stepFlight(f,{...burn,holdHeat:false});
    const {recovery:r,thermalBattery:b,contra} = f.readings;
    near(b.dischargeKW,stored*3600/STEP);
    near(b.chargeKW+b.storedKWh,0);
    near(contra.heatDrawKW,r.drawKW+r.hullDrawKW+b.dischargeKW);
    for (let i=0;i<5;i++) {
      stepFlight(f,burn);
      const {thermalBattery,contra,recovery} = f.readings;
      assert.ok(contra.reserveDemandKW>0);
      near(thermalBattery.chargeKW+thermalBattery.dischargeKW+thermalBattery.storedKWh,0);
      near(recovery.engineRecoveredKW,11.2);
    }
  }
});

test('long vacuum steps convert no more than the heat initially stored in the hull',()=>{
  const f = createFlight(bank);
  f.heat = .3;
  const ship = vehicle(f.blueprint,f);
  const dt = 60, capacityKJ = .5*ship.report.dryMassKg;
  const systems = runSystems(f,ship,{},new Vector3(),new Vector3(),dt);
  near(ship.report.recovery.hullDrawKW*dt,.3*capacityKJ);
  near(ship.report.contra.outputKW*dt,.4*(.3*capacityKJ+.8*dt));
  near(systems.coolingKW,ship.report.recovery.hullDrawKW);
  stress(f,ship,{loadRatio:0},systems,{heatKW:0},dt);
  near(f.heat,systems.heatKW*dt/capacityKJ);
});

test('radiators and hull draw remove heat once without adding radiator power to conversion',()=>{
  const f = createFlight(add(craft,'radiator',[1,0,0]));
  f.heat = .6;
  const forecast = inspectFlight(f);
  stepFlight(f);
  const {contra,recovery:r,heatKW,coolingKW} = f.readings;
  near(coolingKW,r.hullDrawKW+26);
  near(contra.heatDrawKW,r.hullDrawKW+r.equipmentDrawKW);
  near(f.heat,.6+(heatKW-coolingKW)*STEP/(.5*forecast.dryMassKg));
  const ship = vehicle(f.blueprint,f);
  const systems = runSystems(f,ship,{},new Vector3(),new Vector3(),60);
  near(systems.coolingKW,systems.heatKW+f.heat*.5*forecast.dryMassKg/60);
  near(ship.report.contra.heatDrawKW,systems.coolingKW-systems.heatKW+.8);
});

test('a vacuum burn cools the engine and generates power without subsidizing its own start',()=>{
  const forecast = analyze(craft,{mode:'engineering'});
  assert.ok(forecast.errors.some(e=>e.includes('idle power')));
  near(forecast.startKW,0);
  near(forecast.outputKW,.4*.8);
  near(forecast.burn.outputKW,.4*.8*15);
  near(forecast.heatKW,15*.2);
  const f = createFlight(craft,{gravity:0});
  f.batteryKWh = 0;
  stepFlight(f,{throttle:1});
  near(f.readings.thrustN+f.readings.contra.outputKW+f.batteryKWh,0);
  f.batteryKWh = 1;
  stepFlight(f,{throttle:1});
  const {heatKW,liftN,outputKW,powerKW,recovery} = f.readings;
  near(heatKW,forecast.heatKW);
  near(f.heat,heatKW*STEP/(.5*forecast.dryMassKg));
  near(recovery.engineRecoveredKW,11.2);
  near(outputKW,forecast.burn.outputKW);
  near(liftN,0);
  near(f.batteryKWh,1+(outputKW-powerKW)*STEP/3600);
  stepFlight(f);
  near(f.readings.recovery.engineKW,0);
  near(f.readings.contra.outputKW,.4*(.8+f.readings.recovery.hullDrawKW));
  assert.ok(f.readings.recovery.hullDrawKW<.01);
});

test('a hot burn keeps measured flows when joint stress damages the device mid-step',()=>{
  // Spin around the engine axis to load the outboard collector.
  const f = createFlight(bank,{omega:[0,0,45]});
  f.heat = 1.2;
  stepFlight(f,{throttle:1});
  const device = id(bank,'contra');
  const r = f.readings, report = flightReport(f);
  assert.ok(f.health[device]<1 && f.health[device]>0 && r.thrustN>0);
  near(report.contra.intakeKW,150*f.health[device]);
  assert.equal(report.heatReadings,r);
  near(report.recovery.engineDrawKW,11.2);
  near(report.recovery.engineStoredKW,2.52);
  near(report.thermalBattery.chargeKW,2.8);
  near(report.contra.heatDrawKW,150);
  near(report.outputKW,r.outputKW);
  near(report.heatReadings.heatKW,.48);
  near(report.heatReadings.coolingKW,150-12);
  impact(f,device,20);
  assert.equal(flightReport(f).heatReadings,undefined);
  near(flightReport(f).contra.heatDrawKW,0);
  stage(f);
  assert.equal(flightReport(f).recovery,undefined);
});

test('a reactor trip and an exhausted reserve keep the last metered transfer',()=>{
  const f = createFlight(add(craft,'thermalReactor',[1,0,0]),{field:.1});
  f.heat = .899999;
  stepFlight(f,{throttle:1});
  const trip = flightReport(f);
  assert.equal(f.readings.thermalReactor.status,'running');
  assert.equal(trip.thermalReactor.status,'tripped');
  near(trip.thermalReactor.heatKW,0);
  near(trip.heatReadings.recovery.engineDrawKW,11.2);
  const g = createFlight(bank);
  g.thermalKWh[id(bank,'thermalBattery')] = 5*STEP/3600;
  stepFlight(g,{throttle:1});
  const empty = flightReport(g);
  near(empty.thermalBattery.storedKWh,0);
  near(empty.thermalBattery.outputLimitKW,0);
  near(empty.thermalBattery.dischargeKW,5);
  near(empty.contra.heatDrawKW,17);
  stepFlight(g,{throttle:1});
  near(flightReport(g).thermalBattery.dischargeKW,0);
});

test('time left reflects the reserve surviving a joint failure during discharge',()=>{
  const ship = add(add(newBlueprint(),'contra',[0,0,1]),'thermalBattery',[1,0,0]);
  const f = createFlight(ship,{omega:[0,0,60]});
  const cell = id(ship,'thermalBattery');
  f.thermalKWh[cell] = 12;
  stepFlight(f);
  const battery = flightReport(f).thermalBattery;
  assert.ok(f.health[cell]<1 && f.health[cell]>0);
  near(battery.storedKWh,12*f.health[cell]);
  near(battery.dischargeKW,150-.8);
  near(battery.enduranceS,battery.storedKWh*3600/(150-.8));
});

function hudElements(t) {
  const nodes = {};
  const element = () => ({style:{},parentElement:{},classList:{contains(){},toggle(){}},
    setAttribute(){},getAttribute(){},querySelectorAll(){return [];},replaceChildren(){}});
  const get = id => nodes[id] ??= element();
  globalThis.document = {getElementById:get,createElement:element};
  globalThis.Option = class {};
  t.after(()=>{delete globalThis.document; delete globalThis.Option;});
  return get;
}

test('Systems distinguishes gross heat from net charge, small reserves and total cooling',t=>{
  const get = hudElements(t);
  const f = createFlight(bank);
  const update = createHud({flight:f,throttle:1,controls:{},input:{},options:{}});
  stepFlight(f,{throttle:1});
  update();
  assert.match(get('thermalHint').textContent,/Hold charge/);
  f.heat = .9;
  for (let i=1;i<.25/STEP;i++) stepFlight(f,{throttle:1,holdHeat:true});
  f.heat = 1.2;
  stepFlight(f,{throttle:1});
  update();
  assert.equal(get('recoveryDraw').textContent,'11.2 kW');
  assert.equal(get('recoveryStored').textContent,'2.52 kW');
  assert.equal(get('equipmentDraw').textContent,'0.8 kW');
  assert.equal(get('equipmentStored').textContent,'0 kW');
  assert.equal(get('thermalInput').textContent,'2.8 kW');
  assert.equal(get('thermalNet').textContent,'2.52 kW');
  assert.equal(get('thermalStored').textContent,'0.175 Wh / 12 kWh');
  assert.equal(get('hullHeat').textContent,f.readings.heatKW.toFixed(2)+' kW');
  assert.equal(get('hullDraw').textContent,get('hullCooling').textContent);
  assert.equal(get('flightState').textContent,'Overheated · Cooling');
  const coast = createFlight(add(newBlueprint(),'contra',[1,0,0]));
  coast.heat = .5;
  stepFlight(coast);
  const show = createHud({flight:coast,throttle:0,controls:{},input:{},options:{}});
  show();
  assert.equal(get('recoveryControls').hidden,false);
  assert.equal(get('hullDraw').textContent,'75 kW');
  coast.bypassRecovery = true;
  show();
  assert.equal(get('hullDraw').textContent,'0 kW');
  assert.equal(get('bypassRecovery').textContent,'Resume recovery');
});

test('bypassing recovery empties the reserve in air without hiding genuinely small charges',t=>{
  const get = hudElements(t);
  const air = createFlight(fourDevices,{environment:'air',position:[0,985,0],field:1});
  const cell = id(fourDevices,'thermalBattery');
  const display = createHud({flight:air,throttle:1,controls:{},input:{},options:{}});
  air.thermalKWh[cell] = .000175;
  stepFlight(air,{throttle:1,bypassRecovery:true});
  display();
  near(air.readings.thermalBattery.dischargeKW,75.6);
  assert.equal(air.thermalKWh[cell],0);
  assert.equal(get('thermalStored').textContent,'0 / 12 kWh');
  assert.match(get('thermalHint').textContent,/Resume recovery.*Hold charge/);
  stepFlight(air,{throttle:1});
  display();
  assert.equal(get('thermalOutput').textContent,'0 kW');
  assert.match(get('thermalHint').textContent,/Resume recovery.*Hold charge/);
  stepFlight(air,{throttle:1,holdHeat:true});
  display();
  assert.match(get('thermalHint').textContent,/Resume recovery/);
  assert.doesNotMatch(get('thermalHint').textContent,/Hold charge/);
  air.thermalKWh[cell] = 1e-19;
  stepFlight(air,{holdHeat:true});
  display();
  assert.equal(get('thermalStored').textContent,'1e-16 Wh / 12 kWh');
});

test('bypassed recovery only blocks a depleted reserve when no independent heat source is active',t=>{
  const get = hudElements(t);
  const f = createFlight(add(add(bank,'solarThermal',[0,1,0]),'thermalReactor',[0,-1,0]),{
    field:0,bypassRecovery:true,sun:{eclipse:true},thermalReactor:{status:'stopped',level:1},
  });
  const show = createHud({flight:f,throttle:0,controls:{},input:{},options:{}});
  show();
  assert.match(get('thermalHint').textContent,/Resume recovery/);
  f.sun.eclipse = false;
  show();
  assert.match(get('thermalHint').textContent,/Storing/);
  f.sun.eclipse = true;
  f.thermalReactor.status = 'running';
  show();
  assert.match(get('thermalHint').textContent,/Storing/);
});

test('paused instruments retain measured heat across gravity changes and clear it on rerouting',()=>{
  const f = createFlight(add(bank,'solarThermal',[0,1,0]),{gravity:G});
  const forecast = inspectFlight(f).burn.contra;
  stepFlight(f,{throttle:1});
  near(forecast.liftN,f.readings.contra.heatDrawKW*1000);
  near(f.readings.contra.liftN,forecast.liftN);
  f.gravity = G/4;
  near(flightReport(f).contra.liftN,forecast.liftN/4);
  const stored = {...f.thermalKWh};
  f.gravity = 0;
  const paused = flightReport(f);
  near(paused.contra.liftN,0);
  near(paused.contra.outputKW,f.readings.contra.outputKW);
  near(paused.heatReadings.recovery.drawKW,12);
  for (const setting of [{bypassRecovery:true},{holdHeat:true},{field:0},{sun:{...f.sun,eclipse:true}}]) {
    assert.equal(flightReport({...f,...setting}).heatReadings,undefined);
  }
  assert.deepEqual(f.thermalKWh,stored);
  stepFlight(f,{throttle:1,bypassRecovery:true});
  near(flightReport(f).heatReadings.heatKW,f.readings.heatKW);
  near(flightReport(f).heatReadings.recovery.drawKW,0);
});

test('recovery follows delivered duty through throttle, damage, power and fuel limits',()=>{
  const f = createFlight(craft);
  f.health[id(craft,'chemical')]=.5;
  stepFlight(f,{throttle:.5});
  near(f.readings.recovery.engineKW,14*.25);
  f.heat = 0;
  f.batteryKWh = 2.25*STEP/3600;
  stepFlight(f,{throttle:1});
  near(f.readings.allocation.drive,.25);
  near(f.readings.recovery.engineRecoveredKW,14*.5*.25*.8);
  f.batteryKWh=1;
  f.fuelKg[id(craft,'tank')]=.01;
  stepFlight(f,{throttle:1});
  assert.ok(f.readings.thrustN>0 && f.readings.thrustN<110000);
  near(f.readings.recovery.engineRecoveredKW,14*.8*f.readings.thrustN/220000);
  stepFlight(f,{throttle:1});
  near(f.readings.recovery.engineRecoveredKW,0);
});

test('drag and engine waste share healthy collectors ahead of air, with losses left on the hull',()=>{
  const options = {environment:'air',position:[0,1200,0],velocity:[0,0,-450]};
  const f = createFlight(bank,options);
  const report = inspectFlight(f);
  f.health[id(bank,'contra')]=.25;
  const bypass = restoreFlight(f);
  stepFlight(f,{throttle:1,field:.25});
  stepFlight(bypass,{throttle:1,field:.25,bypassRecovery:true});
  const {recovery:r,contra,thermalBattery:b,heatKW} = f.readings;
  const drag = .5*contra.densityKgM3*450**3*report.dragM2*.000003;
  near(r.reentryKW,drag);
  near(r.engineKW,14);
  near(r.drawKW,contra.intakeKW*.25);
  near(contra.externalDrawKW,contra.heatDrawKW);
  const engineShare = 14/(14+drag);
  const exchangerKW = contra.intakeKW*engineShare*.2/.8;
  near(b.chargeKW+r.drawKW-exchangerKW,150*.25);
  near(r.storedKW,b.chargeKW*.9);
  near(b.storedKWh,r.storedKW*STEP/3600);
  near(r.engineDrawKW,r.drawKW*engineShare);
  near(r.engineStoredKW,(b.chargeKW-exchangerKW)*engineShare*.9+exchangerKW*.9);
  near((r.engineRecoveredKW-exchangerKW*.9)/14,r.reentryRecoveredKW/drag);
  near(r.engineRecoveredKW+r.reentryRecoveredKW,r.drawKW+r.storedKW);
  near(heatKW,1+14+drag-r.drawKW-r.storedKW);
  near(bypass.readings.heatKW,1+14+drag);
  near(bypass.readings.thermalBattery.chargeKW,0);
  assert.ok(f.heat<bypass.heat);
  near(f.readings.dragN,bypass.readings.dragN);
});

test('Black Swan can bank actual drag heat while gliding, until the reserve fills',()=>{
  const f = createFlight(starter('blackSwan'),{
    field:0,position:[0,50000,0],velocity:[0,-1500,0],sun:{eclipse:true},
  });
  stepFlight(f);
  const {recovery:r,contra,thermalBattery:b} = f.readings;
  near(contra.liftN+contra.outputKW+r.drawKW,0);
  assert.ok(r.reentryKW>0 && b.storedKWh>0);
  near(r.reentryRecoveredKW,.9*.8*r.reentryKW);
  near(r.equipmentStoredKW,.25*.8*.9);
  near(b.storedKWh,(r.reentryRecoveredKW+r.equipmentStoredKW)*STEP/3600);
  f.thermalKWh[id(f.blueprint,'swanKeel')]=2;
  stepFlight(f);
  near(f.readings.recovery.reentryRecoveredKW,0);
});

test('forecasts and save/restore conserve inventory, long burns meter available capacity once',()=>{
  const f = createFlight(bank,{field:0});
  const cell = id(bank,'thermalBattery');
  f.thermalKWh[cell]=11.99;
  const before = JSON.stringify(f);
  const preview = inspectFlight(f);
  assert.ok(preview.burn.recovery.storedKW>0);
  assert.equal(JSON.stringify(f),before);
  const ship = vehicle(f.blueprint,f);
  const result = runSystems(f,ship,{throttle:1},new Vector3(),new Vector3(),60);
  near(f.thermalKWh[cell],12);
  near(ship.report.recovery.storedKW,.01*3600/60);
  near(result.heatKW,1+ship.report.recovery.engineKW-.6);
  stepFlight(f,{bypassRecovery:true});
  const copy = restoreFlight(JSON.parse(JSON.stringify(f)));
  assert.equal(copy.bypassRecovery,true);
  assert.throws(()=>restoreFlight({...f,bypassRecovery:1}),/thermal/);
  assert.equal(restoreFlight({...f,bypassRecovery:undefined}).bypassRecovery,false);
  stepFlight(f,{field:1});
  stepFlight(copy,{field:1});
  assert.deepEqual(copy,f);
});

test('no collector or a broken collector prevents all waste recovery',()=>{
  const f = createFlight(bank);
  f.health[id(bank,'contra')]=0;
  stepFlight(f,{throttle:1});
  near(f.readings.thermalBattery.chargeKW+f.readings.contra.outputKW,0);
  near(f.readings.heatKW,15);
  stage(f);
  stepFlight(f,{throttle:1});
  assert.equal(f.readings.recovery,undefined);
  assert.equal(f.bypassRecovery,undefined);
  near(f.readings.thermalBattery.chargeKW,0);
  near(f.readings.heatKW,15);
});

const ionCore = add(add(add(newBlueprint(),'xenon',[0,0,1]),'ion',[0,0,2]),'contra',[1,0,0]);
const mixed = add(add(add(ionCore,'reactor',[0,1,0]),'rcs',[0,-1,0]),'thermalBattery',[-1,0,0]);

test('ion, RCS, fission and controls share a vacuum collector and the bank without double counting',()=>{
  const f = createFlight(mixed,{holdHeat:true});
  const forecast = inspectFlight(f);
  const bypass = restoreFlight(f);
  const input = {throttle:1,right:.5};
  stepFlight(f,input);
  stepFlight(bypass,{...input,bypassRecovery:true});
  const {recovery:r,heatKW,contra,thermalBattery:b,thrustN,rcsN} = f.readings;
  near(thrustN,3);
  near(rcsN,3250);
  near(r.engineDrawKW,24*.8);
  near(r.engineStoredKW,24*.2*.9);
  near(r.equipmentKW,155+1+.1);
  near(r.equipmentDrawKW,r.equipmentKW*.8);
  near(r.drawKW,contra.heatDrawKW);
  near(contra.outputKW,.4*r.drawKW);
  near(b.chargeKW,24*.2);
  near(heatKW+r.drawKW+r.storedKW,24+155+1+.1);
  near(bypass.readings.heatKW,24+155+1+.1);
  near(bypass.readings.contra.outputKW+bypass.readings.thermalBattery.chargeKW,0);
  near(forecast.startKW,300+.4*.8*155);
  near(forecast.outputKW,300+.4*.8*156);
  near(forecast.burn.outputKW+.4*.8*.1,f.readings.outputKW);
  near(forecast.heatKW+.2*.1,heatKW);
  near(forecast.burn.recovery.engineDrawKW,r.engineDrawKW);
  near(forecast.burn.recovery.engineStoredKW,r.engineStoredKW);
});

test('Field off keeps engine priority and banks only collected equipment waste, leaving losses in the hull',()=>{
  const f = createFlight(mixed,{field:0});
  const cell = id(mixed,'thermalBattery');
  f.health[cell] = .25;
  const preview = inspectFlight(f);
  stepFlight(f,{throttle:1});
  const {recovery:r,thermalBattery:b,contra,heatKW} = f.readings;
  near(r.drawKW+contra.outputKW+b.dischargeKW,0);
  near(b.chargeKW,37.5);
  near(r.engineStoredKW,24*.9);
  near(r.equipmentStoredKW,(37.5-24)*.9);
  near(heatKW,180-37.5*.9);
  near(heatKW,preview.heatKW);
  near(f.heat,heatKW*STEP/(.5*preview.dryMassKg));
  near(f.thermalKWh[cell],r.storedKW*STEP/3600);
  stepFlight(f,{field:1,holdHeat:true});
  assert.ok(f.readings.recovery.hullDrawKW>0);
  near(f.readings.thermalBattery.dischargeKW,0);
});

test('power-starved ion and gyro heat track delivered duty in previews and flight',()=>{
  const bp = add(ionCore,'cmg',[-1,0,0]);
  const f = createFlight(bp);
  f.health[id(bp,'cmg')] = .5;
  f.batteryKWh = (2+106*.25)*STEP/3600;
  const forecast = inspectFlight(f);
  assert.ok(forecast.warnings.some(w=>w.includes('full thrust')));
  stepFlight(f,{throttle:1});
  const {recovery:r,allocation,heatKW,outputKW} = f.readings;
  near(allocation.drive,.25);
  near(allocation.systems,.25);
  near(r.engineKW,24*.25);
  near(r.equipmentKW,1+6*.5*.25);
  near(heatKW,(r.engineKW+r.equipmentKW)*.2);
  near(heatKW,forecast.heatKW);
  near(outputKW,forecast.burn.outputKW);
  near(f.batteryKWh,outputKW*STEP/3600);
  f.heat = 0;
  f.batteryKWh = 0;
  const dark = inspectFlight(f);
  near(dark.outputKW+dark.burn.outputKW+dark.heatKW,0);
  stepFlight(f,{throttle:1});
  near(f.readings.thrustN+f.readings.heatKW+f.readings.outputKW+f.batteryKWh,0);
});

test('cold controls, fuel-limited RCS and a science lab recover only delivered heat',()=>{
  const bp = add(add(add(newBlueprint(),'contra',[1,0,0]),'rcs',[-1,0,0]),'science',[0,0,1]);
  const f = createFlight(bp);
  f.batteryKWh = STEP/3600;
  stepFlight(f,{right:1});
  near(f.readings.allocation.control,.5);
  near(f.readings.rcsN+f.readings.allocation.systems,0);
  near(f.readings.recovery.equipmentDrawKW,.5*.8);
  f.batteryKWh = 1;
  f.fuelKg[id(bp,'rcs')] = 6500/(G*245)*STEP*.25;
  stepFlight(f,{right:1});
  near(f.readings.rcsN,6500*.25);
  near(f.readings.recovery.equipmentDrawKW,(1+3+.2*.25)*.8);
  stepFlight(f,{right:1});
  near(f.readings.rcsN,0);
  near(f.readings.recovery.equipmentDrawKW,(1+3)*.8);
});

test('Ion flight shows measured engine and equipment transfers in Systems',t=>{
  const get = hudElements(t);
  const f = createIonFlight(starter('ionSwan'));
  stepIonFlight(f,.5,1);
  const show = createHud({flight:f,throttle:.5,controls:{},input:{},options:{}});
  show();
  assert.equal(get('recoveryControls').hidden,false);
  assert.equal(get('recoveryDraw').textContent,'9.6 kW');
  assert.equal(get('recoveryStored').textContent,'2.16 kW');
  assert.equal(get('equipmentDraw').textContent,'15.29 kW');
});
