import { Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { CATALOG, PITCH, orient, stats } from './yard-blueprint.mjs';
import { STEP, trialFlight, inspectFlight } from './yard-flight.mjs';
import { vehicle } from './yard-engineering.mjs';
import { runSystems } from './yard-systems.mjs';
import { titanFlightFields, flyTitanFlight, titanFlightTap } from './titan-flight.mjs';
import { titanDiscovered } from './titan-survey.mjs';
import { europaDescentFields, europaIceTap, flyEuropaIce } from './europa-ice.mjs';
import { europaDiving, europaSubFields, europaSubTap, flyEuropaSub } from './europa-sub.mjs';
import { proximaTransferFields, flyProximaTransfer, proximaTransferTap } from './proxima-transfer.mjs';

export const EXPEDITIONS = [
  {id:'titan', name:'Titan', starter:'explorer', ship:'Swift',
    briefing:'Descend over Kraken Mare. Scan within 730 m of the island centre.',
    objective:'Photograph Huygens Island. Fit level wings and a fueled engine.'},
  {id:'europa', name:'Europa', starter:'carrier', ship:'Wayfarer',
    briefing:'A bay ROV brings 65% charge. An installed sub can carry up to 100%.',
    objective:'Land and retrieve a vent sample. Fit an ice moon sub or a full cargo bay and a fueled engine.'},
  {id:'proxima', name:'Proxima', starter:'carrier', ship:'Wayfarer',
    briefing:'Two full shields give maximum protection for the crossing.',
    objective:'Reach Proxima b. Fit a light sail, dust shield and fueled fusion torch.'},
];

export const trialNames=Object.freeze({
  'yard-silent-flight':'Silent Flight',
  ...Object.fromEntries(EXPEDITIONS.map(({id,name})=>['yard-'+id,name])),
});

// The destination supplies the local guidance law and clock. Translate its
// requested acceleration into a throttle setting on the installed drives.
function power(f,acceleration,dt) {
  if (!dt || f.result) return;
  const ship = vehicle(f.blueprint,f);
  const available = ship.drives.reduce((n,d) => n-(d.b.thrustN ? d.b.forward.z*d.rated : 0),0);
  const demand = acceleration*ship.report.massKg;
  const throttle = Math.min(1,demand/Math.max(1,available));
  const zero = new Vector3();
  f.readings = runSystems(f,ship,{throttle},zero,zero,dt);
  // The actual burn includes throttle, propellant limits and power sharing.
  const delivered = ship.drives.reduce((n,d) => n-d.force.z,0);
  if (delivered+1e-6 < demand) f.result = 'Insufficient thrust';
}

function titan(f,report) {
  const wings = f.blueprint.parts.filter(p => p.type==='wing' || p.side && orient(p,[0,0,-1])[2]===-1);
  const lift = wings.reduce((n,p) => n + stats(p).liftM2*f.health[p.id]*Math.max(0,orient(p,[0,1,0])[1]),0);
  if (!lift || -report.thrust[2] < 2*68**2*report.dragM2) {
    throw new Error('Titan needs level wings and enough forward thrust to cruise. Try Swift.');
  }
  const response = Math.min(1,Math.sqrt(150*lift/report.massKg));
  Object.assign(f,titanFlightFields({titanFree:true}),{titanTarget:'island',altitude:2150});
  return {
    equipment:Math.round(report.massKg/lift)+' kg/m² wing loading',
    tap:code => titanFlightTap(f,code),
    fly(input,dt) {
      const before = f.titanTime;
      flyTitanFlight(f,{...input,right:(input.right??0)*response,up:(input.up??0)*response},dt);
      // Dynamic pressure at a representative density of 4 kg/m³.
      power(f,2*f.speed**2*report.dragM2/report.massKg,f.titanTime-before);
      if (f.result) return;
      if (titanDiscovered(f,'island')) return 'Huygens Island photographed';
      if (f.stage==='titanSail') f.result = 'Survey aircraft ditched';
      else if (Math.max(Math.abs(f.x),Math.abs(f.y))>12000) f.result = 'Left the survey area';
    },
  };
}

function europa(f,report,sub) {
  if (-report.thrust[2]/report.massKg < 5.5) throw new Error('Europa needs 5.5 m/s² forward thrust to brake. Try Wayfarer.');
  Object.assign(f,europaDescentFields());
  // Standard bays ship a compact survey ROV. A purpose-built sub brings
  // its own battery in addition to the standard expedition power pack.
  const capacity=sub ? stats(sub).batteryKWh*f.health[sub.id] : 0;
  const percentKWh=CATALOG.submarine.batteryKWh/35;
  const charge=()=>Math.min(100,65+Math.min(capacity,f.batteryKWh)/percentKWh);
  return {
    equipment:(sub ? 'Ice moon sub' : 'Bay ROV')+' · '+Math.floor(charge())+'% charge',
    tap:code => europaIceTap(f,code) || europaSubTap(f,code),
    fly(input,dt) {
      if (europaDiving(f)) {
        const before=f.subCharge;
        const result=flyEuropaSub(f,input,dt);
        // The installed battery supplies the extra charge before the standard pack takes over.
        const spent=Math.max(0,before-Math.max(65,f.subCharge));
        f.batteryKWh=Math.max(0,f.batteryKWh-spent*percentKWh);
        if (result==='delivered') return 'Vent sample recovered';
      } else if (f.stage==='europaLanded' && input.brake) {
        // This reconnaissance site already has a bore through the ice.
        Object.assign(f,europaSubFields(f),{subCharge:charge()});
      } else {
        flyEuropaIce(f,input,dt);
        if (f.iceLanded) f.landedAt ??= f.elapsed;
        if (f.descending && !f.iceLanded) power(f,f.throttle*10,dt);
        else f.readings = null;
      }
    },
  };
}

function proxima(f,report) {
  const parts = f.blueprint.parts.filter(p=>f.health[p.id]>=.5);
  const sail = parts.reduce((n,p) => n+(stats(p).sailM2??0),0);
  const shields = parts.reduce((n,p) => n+(p.type==='dust' ? p.scale**2 : 0),0);
  if (!sail || !shields || !parts.some(p => p.type==='fusion') || !report.propellant.deuterium) {
    throw new Error('Fit a light sail, dust shield, fusion torch and cryogenic deuterium. Try Wayfarer.');
  }
  // Start at sail deployment with the editor assembly already complete.
  // Heavier sail loading gives less lateral authority under the laser.
  const trim = Math.max(.55,Math.min(1,sail/(4*report.massKg)));
  Object.assign(f,proximaTransferFields(),{stage:'proximaSail',trimX:0,trimY:0,collarGap:0,deflector:shields>=2 ? 100 : 60});
  return {
    equipment:Math.round(sail/report.massKg*10)/10+' m²/kg sail · '+f.deflector+'% shield',
    tap:code => proximaTransferTap(f,code),
    fly(input,dt) {
      const command = f.stage==='proximaBeam' ? {...input,right:(input.right??0)*trim} : input;
      const event = flyProximaTransfer(f,command,dt);
      if (f.brakeRange) f.readings = {thrustN:report.grossThrustN*(1-(f.crossingTime/6)**9)};
      if (event==='arrival') return 'Proxima b reached';
    },
  };
}

/** Use the selected hardware for the mission, keeping the campaign checkpoint separate. */
export function startExpedition(bp,id,{mode,source}={}) {
  const working=p=>!source || source.health[p.id]>0;
  const sub = bp.parts.filter(p => p.type==='submarine' && working(p)).sort((a,b) => b.scale-a.scale)[0];
  const loads = [];
  if (id==='europa' && !sub) {
    const massKg = CATALOG.submarine.massKg;
    const bay = bp.parts.find(p => p.type==='cargo' && working(p) && stats(p).payloadKg*(source?.health[p.id] ?? 1)>=massKg);
    if (!bay) throw new Error('Fit an ice moon sub or a cargo bay rated for 950 kg. Try Wayfarer.');
    loads.push({id:bay.id,massKg,at:bay.at.map(n => n*PITCH)});
  }
  const build = {titan,europa,proxima}[id];
  if (!EXPEDITIONS.some(item => item.id===id)) throw new Error('Choose an expedition.');
  const flight = trialFlight(bp,{source,mode,environment:id==='titan'?'air':'orbit',loads});
  flight.destination = id;
  flight.missionTime = 0;
  const mission = build(flight,inspectFlight(flight),sub);
  return {
    flight, equipment:mission.equipment, tap:mission.tap,
    step(input={},dt=STEP) {
      if (flight.result) return;
      const success = mission.fly(input,dt);
      if (success) {
        flight.result = success;
        flight.success = true;
      }
    },
  };
}
