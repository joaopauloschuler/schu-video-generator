import test from 'node:test';
import assert from 'node:assert/strict';
import { edit, newBlueprint, stats } from './yard-blueprint.mjs';
import { contraPerformance, G } from './yard-contra.mjs';
import { EARTH_DIRECTION, SUN_DIRECTION } from './yard-solar.mjs';
import { STEP, createFlight, inspectFlight, impact, restoreFlight, stage, stepFlight } from './yard-flight.mjs';

const near = (a,b) => assert.ok(Math.abs(a-b)<1e-8,a+' != '+b);
const panel = (bp,settings) => edit(bp,{ op:'add',type:'solarThermal',at:[1,0,0],...settings });
const core = edit(newBlueprint(),{ op:'add',type:'contra',at:[0,0,1] });
const craft = panel(core,{mirror:true});
const inverted = [1,0,0,0];

test('solar heat is separate from electrical arrays and fills only spare healthy intake', () => {
  const bp = panel(newBlueprint());
  const f = createFlight(bp);
  f.batteryKWh = 0;
  stepFlight(f);
  near(f.readings.solar.heatKW,20*1.361*.95);
  assert.equal(f.batteryKWh+f.readings.liftN,0);
  const pv = edit(bp,{op:'add',type:'solar',at:[-1,0,0]});
  near(inspectFlight(createFlight(pv)).outputKW,stats({type:'solar'}).outputKW);

  const draw = contraPerformance({intakeKW:100,externalKW:200,densityKgM3:1.225/2,temperatureK:288.15});
  near(draw.ambientKW,50);
  near(draw.externalDrawKW,50);
  near(draw.heatDrawKW,100);
  near(draw.outputKW,40);
  const hot = createFlight(craft,{sun:{distanceAU:.1}});
  const id = core.parts[1].id;
  impact(hot,id,6);
  near(inspectFlight(hot).contra.heatDrawKW,stats(core.parts[1]).intakeKW*hot.health[id]);
  impact(hot,id,20);
  near(inspectFlight(hot).outputKW,0);
});

test('in orbit the field accelerates away from Earth, independent of attitude, and keeps inertia', () => {
  for (const quaternion of [undefined,inverted]) {
    const f = createFlight(craft,{mode:'engineering',quaternion,bypassRecovery:true});
    f.batteryKWh=0;
    const r = inspectFlight(f);
    assert.ok(r.contra.relief>1);
    near(r.contra.outputKW,.4*r.solar.heatKW);
    stepFlight(f);
    near(f.batteryKWh,(r.outputKW-r.powerKW)*STEP/3600);
    const dv = STEP*r.contra.liftN/r.massKg;
    EARTH_DIRECTION.toArray().forEach((g,i) => near(f.velocity[i],-g*dv));
    assert.deepEqual(f.omega,[0,0,0]);
    const before = f.velocity;
    for (const control of [{field:0},{field:1,sun:{eclipse:true}},{sun:{eclipse:false,mode:'stowed'}}]) {
      stepFlight(f,control);
      near(f.readings.contra.outputKW+f.readings.contra.wasteKW+f.readings.liftN,0);
      assert.deepEqual(f.velocity,before);
    }
  }
  const free = createFlight(craft,{gravity:0});
  stepFlight(free);
  assert.ok(free.readings.contra.outputKW>0);
  assert.equal(free.readings.contra.liftN,0);
  assert.deepEqual(free.velocity,[0,0,0]);
});

test('fixed panels respect sun angle, scale, damage, AU, staging and saved settings', () => {
  const bp = panel(core,{scale:.5,stage:1});
  const f = createFlight(bp);
  const direct = inspectFlight(f).solar.heatKW;
  near(direct,20*.25*1.361*.95);
  stepFlight(f,{sun:{distanceAU:2,mode:'fixed'}});
  near(f.readings.solar.heatKW,direct*SUN_DIRECTION.y/4);
  const id = bp.parts.at(-1).id;
  impact(f,id,2);
  near(inspectFlight(f).solar.heatKW,f.readings.solar.heatKW*f.health[id]);
  const copy = restoreFlight(JSON.parse(JSON.stringify(f)));
  assert.throws(()=>restoreFlight({...f,sun:{distanceAU:0}}),/Invalid/);
  assert.throws(()=>restoreFlight({...f,sun:{eclipse:'no'}}),/Invalid/);
  assert.throws(()=>restoreFlight({...f,sun:'no'}),/Invalid/);
  stepFlight(copy);
  stepFlight(f);
  assert.deepEqual(copy,f);
  f.quaternion = inverted;
  near(inspectFlight(f).solar.heatKW,0);
  stepFlight(f,{sun:{mode:'tracking'}});
  near(f.readings.solar.heatKW,direct*f.health[id]/4);
  stage(f);
  stepFlight(f);
  assert.equal(f.sun,undefined);
  assert.equal(f.readings.solar,undefined);
  near(f.readings.contra.outputKW,.4*(f.readings.recovery.hullDrawKW+.8));
});

test('sunlit high altitude flight retains lift against falling gravity with negligible air', () => {
  const f = createFlight(panel(core,{mirror:true,stage:1}),{environment:'air',position:[0,6371000,0],quaternion:inverted});
  const r = inspectFlight(f);
  near(r.gravity,G/4);
  near(r.contra.ambientKW,0);
  near(r.contra.liftN,(r.solar.heatKW+.8)*1000/4);
  stepFlight(f);
  near(f.velocity[1],STEP*(r.contra.liftN/r.massKg-r.gravity));
  assert.ok(f.velocity[1]>0 && !f.velocity[0] && !f.velocity[2]);
  stage(f);
  near(inspectFlight(restoreFlight(f)).gravity,G/4);
});
