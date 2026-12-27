import test from 'node:test';
import assert from 'node:assert/strict';
import { AXLE,ANCHOR,portReport } from './universe-ports.mjs';
import { TRAVEL,TERMINAL,atElevator,climberPosition,elevatorPitch,elevatorPose,stepElevator } from './universe-elevator.mjs';
import { ORBIT } from './universe-ascent.mjs';
import { elevatorControls,elevatorEntry } from './universe-elevator-controls.mjs';

function plan(month) {
  const port=[{type:'core',slot:AXLE,start:0},{type:'elevator',slot:ANCHOR+2,start:36}];
  return {report:{port:portReport({port},month)}};
}

test('the west gate requires the last construction month and a visitor in the street',()=>{
  const gate={view:'street',x:-22.93,z:TERMINAL.z};
  assert.equal(elevatorPose(plan(179)),null);
  assert.equal(atElevator(gate,plan(179)),false);
  assert.equal(atElevator(gate,plan(180)),true);
  for (const elsewhere of [{x:-2},{z:20},{room:'lab'},{lift:1},{view:'rover'}]) {
    assert.ok(!atElevator({...gate,...elsewhere},plan(180)));
  }
});

test('hold and reversal preserve the current height, skipping stops at the correct platform',()=>{
  const c=elevatorPose(plan(180));
  assert.equal(c.y,TERMINAL.y);
  stepElevator(c,TRAVEL/2);
  const half=c.y;
  assert.equal(half,(ORBIT+TERMINAL.y)/2);
  c.held=true;
  stepElevator(c,TRAVEL);
  assert.equal(c.y,half);
  c.direction=-1;
  c.held=false;
  stepElevator(c,TRAVEL);
  assert.equal(c.y,TERMINAL.y);
  assert.equal(c.direction,0);
  const berth=elevatorPose(plan(180),true);
  assert.equal(berth.y,ORBIT);
  assert.equal(berth.direction,0);
});

test('the window follows the city, planet, ring and berth on a continuous ascent',()=>{
  const c=elevatorPose(plan(190));
  let pitch=elevatorPitch(c);
  const angles=[];
  for (let i=1;i<=TRAVEL*60;i++) {
    const before=c.y;
    stepElevator(c,1/60);
    assert.ok(c.y>=before);
    const next=elevatorPitch(c);
    assert.ok(Math.abs(pitch-next)<.02);
    pitch=next;
    if (!(i%60)) angles.push(pitch);
  }
  assert.ok(angles[5]<-.9 && angles[9]<-.7 && angles[17]>1.4 && angles.at(-1)<.11);
  c.look='planet';
  assert.ok(elevatorPitch(c)<-.7);
  c.look='port';
  assert.ok(elevatorPitch(c)>1);
  assert.equal(climberPosition(0),0);
  assert.equal(climberPosition(TRAVEL+4),1);
  assert.equal(climberPosition(2*(TRAVEL+4)),0);
});

test('port works returns to the same car, and rapid controls only board at the berth',t=>{
  const nodes=[];
  function element() {
    const node={dataset:{},setAttribute(){},append(){},prepend(){},add(){},click(){this.onclick();}};
    nodes.push(node);
    return node;
  }
  globalThis.document={createElement:element,createElementNS:element};
  globalThis.Option=element;
  globalThis.matchMedia=()=>({matches:false});
  t.after(()=>{
    delete globalThis.document;
    delete globalThis.Option;
    delete globalThis.matchMedia;
  });
  const visit={plan:{...plan(180),world:'mars'},leave(){app.mode='flight';}};
  const app={
    mode:'flight',city:visit,aboard:{enter(){app.mode='aboard';}},
    v:{genesis:{colonies:{mars:{name:'Ice'}}},flight:{blueprint:{name:'Cirrus'}}},
    open(name,args){app.panel=[name,args];},close(){app.panel=null;},
  };
  elevatorEntry(app,'mars').click();
  assert.deepEqual(app.panel,['surface',{world:'mars',elevator:true}]);
  app.mode='surface';
  const controls=elevatorControls(app,visit,{querySelector:element},element(),element(),element(),element(),
    view=>{visit.pose={view};},{update(){}});
  const click=id=>nodes.find(node=>node.id==='elevator'+id).click();
  const c=visit.pose=controls.pose();
  controls.update();
  stepElevator(c,7);
  c.pitch=.16;
  click('Ride');
  assert.equal(c.pitch,.16);
  click('Ride');
  click('Skip');
  click('Works');
  assert.equal(app.panel[0],'port');
  elevatorEntry(app,'mars').click();
  assert.equal(app.panel,null);
  assert.equal(visit.pose,c);
  assert.equal(c.seconds,TRAVEL);
  click('Ride');
  click('Board');
  assert.equal(app.mode,'surface');
  click('Skip');
  assert.equal(visit.pose.view,'street');
  assert.ok(atElevator(visit.pose,visit.plan));
  visit.pose=controls.pose();
  controls.update();
  click('Skip');
  visit.interact();
  assert.equal(app.mode,'aboard');
});
