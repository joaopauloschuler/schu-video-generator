import { Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { vehicle } from './yard-engineering.mjs';
import { STEP, worldDirection } from './yard-flight.mjs';
import { runSystems } from './yard-systems.mjs';
import { hullCapacityKJ } from './yard-thermal.mjs';
import { destinationName, DESTINATIONS, MAX_MONTH, KIT, RESOURCES, SETTLERS, advanceGenesis } from './universe-genesis.mjs';
import { shipStatus, startIncident } from './universe-watch.mjs';
import { shipyardIssue } from './universe-operations.mjs';

export { destinationName, DESTINATIONS };

export const kitAboard = g => g.colonists >= SETTLERS && RESOURCES.every(k => g.hold[k] >= KIT[k]);

function locked(v, to) {
  const parked=shipyardIssue(v);
  if (parked) return parked;
  if (!destinationName(to)) return 'Choose a destination.';
  if (v.transit) return 'Already under way.';
  if (v.here === to) return 'Already in orbit.';
  if (v.flight.eva) return 'Board the ship before departure.';
  if (v.incident) return 'Resolve the alarm before departure.';
  if (to === 'ember' && !v.upgrades.ember) return 'Locate Ember by radio first.';
  if (to === 'proxima' && !v.genesis.colonies.proxima) {
    if (!v.genesis.colonies.mars) return 'Establish a settlement on Mars first.';
    if (!kitAboard(v.genesis)) return 'Embark the landing kit and settlers at Mars.';
  }
}

// The local engine supplies an injection impulse onto the interstellar beam.
// Meter one second on the actual power bus, with scratch stores for a quote.
function injection(f) {
  const ship = vehicle(f.blueprint,f);
  const copy = { ...f,fuelKg:{ ...f.fuelKg } };
  const impulse = new Vector3();
  const systems = runSystems(copy,ship,{ throttle:1 },new Vector3(),new Vector3(),1);
  for (const body of ship.drives) impulse.add(body.force);
  const dv = impulse.divideScalar(ship.report.massKg);
  const working = type => ship.bodies.some(({ b,h }) => b.part.type === type && h >= 0.5);
  if (dv.length() < 0.00001) return null;
  const burnKg = ship.report.fuelKg-Object.values(copy.fuelKg).reduce((sum,n) => sum+n,0);
  const heat = f.heat + (systems.heatKW-systems.coolingKW)/hullCapacityKJ(ship.report);
  return {
    fuelKg:copy.fuelKg,batteryKWh:copy.batteryKWh,heat:Math.max(0,Math.min(2,heat)),
    ...(copy.thermalKWh && { thermalKWh:copy.thermalKWh }),
    velocity:worldDirection(f,dv.toArray()).map((n,i) => n+f.velocity[i]),burnKg,
    sail:working('sail') && working('dust') && ship.drives.some(d => d.b.part.type === 'fusion' && d.duty),
  };
}

export function itinerary(from, to, drive, navigator) {
  const distant = [from,to].includes('ember'), stars = distant || [from,to].includes('proxima');
  const scale = distant ? 2 : 1;
  const base = {
    tender:stars ? 360 : 24, main:stars ? 240 : 9, sail:120, mirror:stars ? 12 : 2,
  }[drive];
  const seconds = { tender:18,main:12,sail:10,mirror:5 }[drive] + (stars ? 4 : 0);
  return { months:Math.ceil(base*scale*(navigator === 'sol' ? 0.8 : navigator ? 0.9 : 1)),ticks:Math.round(seconds/STEP) };
}

function plan(v, to) {
  const reason = locked(v,to);
  if (reason) return { quote:{ ok:false,reason } };
  const boost = v.upgrades.mirror ? null : injection(v.flight);
  const distant = [to,v.here].some(place => place === 'proxima' || place === 'ember');
  const drive = v.upgrades.mirror ? 'mirror' : !boost ? 'tender' : distant && boost.sail ? 'sail' : 'main';
  const { navigator } = shipStatus(v);
  const { months,ticks } = itinerary(v.here,to,drive,navigator);
  if (v.genesis.month + months > MAX_MONTH) return { quote:{ ok:false,reason:'Calendar limit reached.' } };
  const quote = { ok:true,to,drive,months,ticks,navigator,burnKg:boost?.burnKg ?? 0 };
  return { quote,boost };
}

export const course = (v, to) => plan(v,to).quote;

export function depart(v, to) {
  const { quote,boost } = plan(v,to);
  if (!quote.ok) throw new Error(quote.reason);
  if (boost) {
    const { fuelKg,batteryKWh,heat,velocity } = boost;
    Object.assign(v.flight,{ fuelKg,batteryKWh,heat,velocity,readings:null });
    if (boost.thermalKWh) v.flight.thermalKWh = boost.thermalKWh;
  }
  delete v.earthPose;
  v.transit = {
    to,drive:quote.drive,months:quote.months,ticks:quote.ticks,navigator:quote.navigator,
    start:v.genesis.month,elapsed:0,
  };
  v.autopilot = true;
  return quote;
}

/** Skip and normal playback share the same absolute calendar endpoint. */
export function stepTransit(v, skip = false) {
  const t = v.transit;
  if (!t) throw new Error('Set a course first.');
  t.elapsed = skip ? t.ticks : t.elapsed+1;
  const month = t.start+Math.floor(t.elapsed*t.months/t.ticks);
  if (month > v.genesis.month) advanceGenesis(v.genesis,month-v.genesis.month);
  if (t.elapsed < t.ticks) return;
  v.transit = null;
  v.here = t.to;
  // Local coordinates restart in the new orbital frame. Keep the very same vehicle.
  Object.assign(v.flight,{ position:[0,0,0],velocity:[0,0,0],omega:[0,0,0],quaternion:[0,0,0,1],readings:null });
  if (v.here === 'proxima' && !v.events.breach) {
    v.events.breach = true;
    startIncident(v,'breach');
  } else if (v.events.breach && !v.events.blackout && !['ember','proxima'].includes(v.here)) {
    v.events.blackout = true;
    startIncident(v,'blackout');
  }
  return v.here;
}
