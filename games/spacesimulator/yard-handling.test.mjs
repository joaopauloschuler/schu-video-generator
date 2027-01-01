import test from 'node:test';
import assert from 'node:assert/strict';
import { starter } from './yard-blueprint.mjs';
import { pilotControls } from './yard-controls.mjs';
import { createFlight, inspectFlight, restoreFlight, STEP, stepFlight, worldDirection, worldPoint } from './yard-flight.mjs';
import { riseField } from './yard-glide.mjs';

const airborne = (speed,height=500) => createFlight(starter('albatross'),{position:[0,height,0],velocity:[0,-1,-speed]});

function controls(f,check=()=>{}) {
  const pilot = pilotControls(f,input => {
    stepFlight(f,input);
    check(f);
  });
  assert.equal(pilot.assist,false);
  let now = 0;
  pilot.advance(now);
  return (seconds,keys='') => {
    for (const key of keys) pilot.press(key,'Key'+key);
    for (let i=0;i<Math.round(seconds*10);i++) pilot.advance(now+=100);
    for (const key of keys) pilot.release(key);
  };
}

// Specific mechanical energy at the COM, including rotation on the Albatross's principal axes.
function energy(f,{com,gravity,massKg,inertia}) {
  const spin = f.omega.reduce((sum,rate,i) => sum + inertia[i]*rate**2,0);
  return gravity*worldPoint(f,com)[1] + (Math.hypot(...f.velocity)**2 + spin/massKg)/2;
}

function bank(f) {
  return -Math.atan2(worldDirection(f,[1,0,0])[1],worldDirection(f,[0,1,0])[1])*180/Math.PI;
}

test('Albatross trims hands off, rolls at a bounded rate and needs opposite aileron to level', () => {
  const f = airborne(30), report = inspectFlight(f);
  let last = energy(f,report);
  const fly = controls(f,() => {
    const next = energy(f,report);
    assert.ok(next<last);
    last = next;
    assert.equal(f.readings.wheelDuty,0);
    assert.ok(Math.abs(f.omega[2])<.4);
  });
  fly(3);
  assert.ok(Math.abs(f.velocity[2]+30)<1 && f.velocity[1]<0 && f.velocity[1]>-1.6);
  assert.ok(f.readings.liftN/f.readings.dragN>25);
  const straight = energy(f,report);
  fly(1.5,'D');
  const { slip } = f.readings.glider;
  assert.ok(slip>.08 && worldDirection(f,[0,0,-1])[0]<0,'adverse yaw');
  fly(.5,'D');
  const angle = bank(f);
  assert.ok(angle>22 && angle<36 && f.omega[2]<-.2);
  fly(2);
  assert.ok(Math.abs(bank(f)-angle)<8 && Math.abs(f.omega[2])<.06);
  assert.ok(f.velocity[0]>8 && energy(f,report)<straight-35);
  fly(2,'A');
  assert.ok(Math.abs(bank(f))<6);
  const other = airborne(30), coordinate = controls(other);
  coordinate(3);
  coordinate(.9,'DE');
  coordinate(.6,'D');
  assert.ok(Math.abs(other.readings.glider.slip)<slip/3 && bank(other)>15);
});

test('Albatross pitch oscillations decay hands off after a one-second dive', () => {
  const f = airborne(30,1000), fly = controls(f);
  fly(2);
  fly(1,'W');
  // Each 20 s window covers a full cycle after the initial pullout.
  function pitchRange() {
    let low = Infinity, high = -Infinity;
    for (let i=0;i<200;i++) {
      fly(.1);
      const pitch = Math.asin(worldDirection(f,[0,0,-1])[1]);
      low = Math.min(low,pitch);
      high = Math.max(high,pitch);
    }
    return high-low;
  }
  fly(20);
  const early = pitchRange();
  fly(60);
  const late = pitchRange();
  assert.ok(early>.4 && late<.98*early, `pitch range in radians ${early} to ${late}`);
  assert.deepEqual(f.wheelMomentumNms,[0,0,0]);
});

test('elevator raises incidence past the lift peak, then unloading restores airflow and speed', () => {
  const f = airborne(30), report = inspectFlight(f);
  let peak = 0, last = energy(f,report);
  const fly = controls(f,() => {
    peak = Math.max(peak,f.readings.liftN);
    const next = energy(f,report);
    assert.ok(next<last);
    last = next;
    assert.equal(f.readings.wheelDuty,0);
  });
  fly(2);
  const drag = f.readings.dragN;
  fly(2,'S');
  const speed = Math.hypot(...f.velocity);
  assert.ok(f.readings.glider.stalled && f.readings.glider.alpha>.35 && speed<25);
  assert.ok(peak>8000 && f.readings.liftN<peak/3 && f.readings.dragN>5*drag);
  fly(.8,'W');
  assert.ok(!f.readings.glider.stalled && f.readings.glider.alpha<.15);
  fly(2.2);
  assert.ok(Math.hypot(...f.velocity)>speed+4 && f.readings.liftN>3000);
  assert.equal(f.glideReleaseS,undefined);
});

test('control moments depend on dynamic pressure, intact surfaces and command power', () => {
  function response(speed,input,damage) {
    const f = airborne(speed);
    if (damage==='power') f.batteryKWh = 0;
    for (const part of f.blueprint.parts) if (part.type===damage) f.health[part.id] = 0;
    stepFlight(f,{assist:false,...input});
    return f.omega;
  }
  for (const [axis,command,surface,sign] of [[0,'pitch','sailT',1],[1,'yaw','sailT',-1],[2,'roll','longOuter',-1]]) {
    const deflection = (speed,damage) => sign*(response(speed,{[command]:.3},damage)[axis]-response(speed,{},damage)[axis]);
    const normal = deflection(30);
    assert.ok(normal>.001 && deflection(15)<.3*normal,command);
    assert.equal(Math.abs(deflection(30,surface)),0);
    assert.equal(Math.abs(deflection(30,'power')),0);
  }
});

test('vertical field release uses a brief wheel input, exchanges height for speed and survives restore', () => {
  const f = createFlight(starter('albatross'),{site:'runway'});
  const report = inspectFlight(f);
  let steep = 0, lastWheel = 0, released;
  const fly = controls(f,() => {
    if (!released) return;
    const {glider,wheelDuty,contra,rcsN,thrustN} = f.readings;
    assert.equal(contra.liftN + rcsN + thrustN,0);
    if (glider.alpha>.4) steep += STEP;
    if (wheelDuty) lastWheel = f.elapsed-released;
  });
  f.field = riseField(report);
  while (f.position[1]<65 && f.elapsed<10) fly(.1);
  assert.ok(f.position[1]>65);
  f.field = 'hover';
  fly(8);
  const height = f.position[1];
  assert.ok(height>90 && height<105);
  assert.ok(Math.hypot(...f.velocity)<.1);
  released = f.elapsed;
  f.field = 0;
  fly(1);
  assert.ok(f.glideReleaseS>0 && f.velocity[1]<-8);
  const copy = restoreFlight(JSON.parse(JSON.stringify(f)));
  for (let i=0;i<12;i++) stepFlight(copy,{assist:false});
  fly(.1);
  assert.deepEqual(copy,f);
  fly(5);
  assert.equal(f.glideReleaseS,undefined);
  assert.ok(lastWheel>0 && lastWheel<3 && steep<1.4);
  assert.ok(f.velocity[2]<-26 && Math.abs(f.velocity[1])<3 && f.position[1]>30);
  assert.ok(Math.hypot(...f.velocity)**2/2 < report.gravity*(height-f.position[1]));
});

test('Black Swan holds a vertical field climb through thin air without filling the wheels', () => {
  const bp = starter('blackSwan');
  for (const [height,speed] of [[5800,45],[34000,195]]) {
    const f = createFlight(bp,{position:[0,height,0],velocity:[0,speed,0]});
    f.field = riseField(inspectFlight(f));
    controls(f)(.5);
    assert.deepEqual(f.wheelMomentumNms,[0,0,0]);
    assert.deepEqual(f.omega,[0,0,0]);
    assert.ok(f.position[1]>height && f.velocity[2]===0);
  }
  const hover = createFlight(bp,{position:[0,200000,0],field:'hover'});
  assert.equal(pilotControls(hover,() => {}).assist,true);
});
