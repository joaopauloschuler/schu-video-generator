import test from 'node:test';
import assert from 'node:assert/strict';
import { starter } from './yard-blueprint.mjs';
import { pilotControls } from './yard-controls.mjs';
import { EARTH_RADIUS, ION_RADIUS, massCentre } from './yard-earth.mjs';
import { createFlight, inspectFlight, STEP, stepFlight } from './yard-flight.mjs';
import { flightTape } from './yard-replay.mjs';
import { cancelRoundTrip, isRoundTripDesign, stationFix } from './yard-roundtrip.mjs';
import { roundTripPanel, tripDisplay, tripGuidance } from './yard-roundtrip-panel.mjs';

function cockpit(t) {
  const nodes = [];
  const element = () => {
    const item = {append(){},prepend(){},setAttribute(){}};
    nodes.push(item);
    return item;
  };
  globalThis.document = {createElement:element,createElementNS:element};
  t.after(() => { delete globalThis.document; });
  const flight = createFlight(starter('ionSwan'),{site:'runway'});
  const controls = pilotControls(flight,input => {
    s.input = input;
    if (s.trip.active) panel.step();
    else stepFlight(flight,input);
  });
  const s = {
    flight, controls, options:{}, panel:element(), cut:controls.cut,
    showContext(open) { this.panel.hidden = !open; },
    notice(message) { this.message = message; },
  };
  const panel = roundTripPanel(s);
  const click = id => nodes.find(item => item.id===id).onclick();
  click('roundTripStart');
  controls.advance(0);
  controls.advance(100);
  return {s,flight,controls,click};
}

test('round trip starts in the parked test and manual commands release guidance before the next tick', t => {
  assert.ok(!isRoundTripDesign(starter('blackSwan')));
  for (const action of ['steer','throttle','cut','hold','abort']) {
    const {s,flight,controls,click} = cockpit(t);
    assert.ok(s.trip.active && !flight.grounded && flight.elapsed>.5);
    const time = flight.elapsed;
    controls.clear(); // Pause and resume must not release the route.
    controls.advance(10000);
    assert.ok(s.trip.active && flight.elapsed===time);
    if (action==='steer') controls.press(1,'KeyD');
    if (action==='throttle') controls.setThrottle(.45);
    if (action==='cut') controls.cut();
    if (action==='hold') controls.toggleVelocityHold('retrograde');
    if (action==='abort') click('roundTripAbort');
    assert.equal(s.trip.phase,'cancelled');
    assert.equal(s.trip.warp,1);
    assert.equal(s.flight,flight);
    assert.equal(flight.elapsed,time);
    controls.advance(10020);
    assert.ok(Math.abs(flight.elapsed-time-2*STEP)<1e-8);
    if (action==='steer') assert.ok(s.input.roll>0);
    if (action==='throttle') assert.equal(s.input.throttle,.45);
    if (action==='hold') assert.equal(s.input.velocityHold,'retrograde');
  }
});

test('formation and replay use the real station centre and the viewing clock through takeover', () => {
  const f = createFlight(starter('ionSwan'),{site:'orbit'});
  const trip = {active:true,phase:'insertion',arcM:0,warp:172800};
  const options = tripDisplay(f,trip);
  const tape = flightTape({flight:f,options});
  const [,,z] = f.position;
  for (let i=0;i<12;i++) {
    f.elapsed += 1440;
    trip.arcM += 10000000;
    options.advance();
  }
  assert.equal(f.position[2],z);
  assert.deepEqual(options.displayFlight().position,f.position);
  Object.assign(trip,{phase:'rendezvous',warp:20,insertionTime:f.elapsed,stationPhase:50/ION_RADIUS});
  trip.station = stationFix(f,trip);
  tape.record();
  assert.ok(Math.abs(tape.duration-12*STEP)<1e-8);
  const saved = tape.at(tape.duration).nearby[0].flight;
  const centre = massCentre(saved,inspectFlight(saved).com);
  assert.ok(Math.abs(centre.distanceTo(massCentre(f,inspectFlight(f).com))-trip.station.rangeM)<1e-6);
  cancelRoundTrip(f,trip);
  stepFlight(f);
  const visitor = options.nearby()[0];
  assert.notDeepEqual(visitor.flight.position,saved.position);
  assert.deepEqual(trip.station,stationFix(f,trip));
  assert.ok(Math.abs(options.displayFlight().elapsed-13*STEP)<1e-8);
});

test('formation replay keeps Meridian alongside the ship across the antipode', () => {
  const f = createFlight(starter('ionSwan'),{site:'orbit'});
  const trip = {phase:'orbit',station:{rangeM:24,offset:[0,24,0]}};
  f.position[2] = 100-Math.PI*EARTH_RADIUS;
  const tape = flightTape({flight:f,options:tripDisplay(f,trip)});
  f.position[2] *= -1;
  f.elapsed += .1;
  tape.record();
  const {flight,nearby} = tape.at(.05);
  const station = nearby[0].flight;
  const centre = massCentre(station,inspectFlight(station).com);
  assert.ok(Math.abs(centre.z-flight.position[2])<1e-6);
  assert.ok(Math.abs(centre.y-flight.position[1]-24)<1e-6);
});

test('guidance identifies final approach, unpowered orbit and runway outcome', () => {
  const f = createFlight(starter('ionSwan'),{site:'orbit'});
  const trip = {phase:'insertion',warp:60,remainingS:100};
  assert.match(tripGuidance(f,trip)[0],/Meridian/);
  Object.assign(trip,{phase:'orbit',coastS:2000,turnAtS:6000});
  assert.match(tripGuidance(f,trip)[0],/Unpowered/);
  Object.assign(trip,{phase:'landed',recoveredKJ:261});
  const [label,detail,progress] = tripGuidance(f,trip);
  assert.match(label,/complete/);
  assert.match(detail,/Runway 36.*261 kJ/);
  assert.equal(progress,1);
});
