import test from 'node:test';
import assert from 'node:assert/strict';
import { Box3, Group, PerspectiveCamera, Quaternion, Vector3 } from '../../src/vidgen/data/three/three.core.js';
import { edit, PITCH, starter } from './yard-blueprint.mjs';
import { createFlight, stage, startEVA } from './yard-flight.mjs';
import { bounds } from './yard-spatial.mjs';
import { flightCamera, flightViews, groundInRange } from './yard-camera.mjs';
import { PAD } from './yard-launch.mjs';
import { RUNWAY } from './departure.mjs';
import { separatedStages } from './yard-separation.mjs';

const phone = {width:390, height:844, top:134, bottom:260, left:8, right:8};
const desktop = {width:1340, height:720, top:92, bottom:98, left:60, right:250};

function visible(camera,layout,p) {
  const {width,height,left,right,top,bottom} = layout;
  const {x,y,z} = p.project(camera);
  assert.ok(Math.abs(z)<1 && (x+1)*width/2>left && (1-x)*width/2>right &&
    (1-y)*height/2>top && (1+y)*height/2>bottom);
}

function checkShip(camera,layout,f,origin) {
  const q = new Quaternion(...f.quaternion);
  for (const part of f.blueprint.parts) {
    const {min,max} = bounds({parts:[part]});
    for (const x of [min.x,max.x]) for (const y of [min.y,max.y]) for (const z of [min.z,max.z]) {
      visible(camera,layout,new Vector3(x,y,z).applyQuaternion(q).add(origin));
    }
  }
}

test('rolling chase, orbit and cinematic cameras keep every starter clear of the instruments', () => {
  const camera = new PerspectiveCamera(44,1,.08,44000);
  const aim = flightCamera(camera);
  for (const key of ['tug','station','carrier','explorer']) {
    const f = createFlight(starter(key),{environment:key==='explorer' ? 'air' : 'orbit',
      quaternion:new Quaternion(.14,.6,-.5,.43).normalize().toArray()});
    for (const layout of [phone,desktop]) {
      for (const view of ['chase','orbit','cinematic']) {
        aim(f,view,layout.width,layout.height,{...layout,orbit:new Vector3(-1,.8,.15).normalize()});
        checkShip(camera,layout,f,new Vector3());
      }
    }
  }
});

test('the pad chase camera frames an upright ship above the platform', () => {
  const camera = new PerspectiveCamera(44,1,.08,44000), aim = flightCamera(camera);
  for (const key of ['tug','explorer']) {
    const f = createFlight(starter(key),{site:'pad'});
    for (const layout of [phone,desktop]) {
      aim(f,'chase',layout.width,layout.height,layout);
      checkShip(camera,layout,f,new Vector3());
      assert.ok(camera.position.y>0);
    }
  }
});

test('look and zoom change every 3D view while the ship and flight clock stay still', () => {
  const camera = new PerspectiveCamera(44,1,.08,44000), aim = flightCamera(camera);
  const f = createFlight(starter(),{site:'pad'}), saved = JSON.stringify(f);
  for (const name of flightViews(f)) {
    if (name==='map') continue;
    aim(f,name,640,480);
    const eye = camera.position.clone(), facing = camera.quaternion.clone(), zoom = camera.zoom;
    aim(f,name,640,480,{yaw:.5,pitch:.2,zoom:2});
    assert.ok(camera.quaternion.angleTo(facing)>.01,name);
    assert.ok(Math.abs(camera.zoom-2*zoom)<1e-8,name);
    if (['pilot','flyby','ground'].includes(name)) assert.ok(camera.position.equals(eye),name);
    aim(f,name,640,480);
    assert.ok(camera.position.distanceTo(eye)<1e-8,name);
    assert.ok(camera.quaternion.angleTo(facing)<1e-7,name);
  }
  assert.equal(JSON.stringify(f),saved);
});

test('the flyby camera stays fixed for a pass and acquires another point ahead', () => {
  const camera = new PerspectiveCamera(44,1,.08,44000), aim = flightCamera(camera);
  const f = createFlight(starter(),{site:'orbit'});
  assert.ok(flightViews(f).includes('map') && !flightViews(f).includes('ground'));
  f.position[0] = 2e9;
  function observe(time) {
    f.elapsed = time;
    f.position[2] = f.velocity[2]*time;
    aim(f,'flyby',desktop.width,desktop.height,desktop);
    checkShip(camera,desktop,f,new Vector3());
    return camera.position.clone().add(new Vector3(...f.position));
  }
  const anchor = observe(0);
  assert.ok(camera.position.z<0);
  assert.ok(observe(3).distanceTo(anchor)<1e-6 && camera.position.z>0);
  assert.ok(observe(8).distanceTo(anchor)>1000 && camera.position.z<0);
  assert.ok(observe(0).distanceTo(anchor)<1e-6);
});

test('ground tracking watches liftoff from a fixed point beside each launch site', () => {
  const camera = new PerspectiveCamera(44,1,.08,44000), aim = flightCamera(camera);
  for (const site of ['pad','runway']) {
    const f = createFlight(starter('explorer'),{site});
    assert.ok(flightViews(f).includes('ground'));
    const observe = () => {
      aim(f,'ground',phone.width,phone.height,phone);
      checkShip(camera,phone,f,new Vector3());
      return camera.position.clone().add(new Vector3(...f.position));
    };
    const anchor = observe();
    assert.ok(anchor.y>2 && anchor.y<6);
    f.position[1] += 87;
    if (site==='runway') f.position[2] -= RUNWAY;
    assert.ok(groundInRange(f));
    assert.ok(observe().distanceTo(anchor)<1e-6);
    f.position[1] = 6000;
    assert.ok(!groundInRange(f));
    assert.ok(observe().distanceTo(anchor)>5000);
  }
});

test('the pad camera separates the service tower from Kite during liftoff', () => {
  const camera = new PerspectiveCamera(44,1,.08,44000), aim = flightCamera(camera);
  const f = createFlight(starter('tug'),{site:'pad'});
  f.position[1] = 16;
  aim(f,'ground',desktop.width,desktop.height,desktop);
  const tower = new Vector3(PAD.x-10,PAD.height+16,PAD.z-7).sub(new Vector3(...f.position));
  const ship = bounds(f.blueprint).getCenter(new Vector3()).applyQuaternion(new Quaternion(...f.quaternion));
  const gap = ship.project(camera).x-tower.project(camera).x;
  assert.ok(gap*desktop.width/2>60);
});

test('camera keeps a sideways deployed canopy inside the phone viewport', () => {
  const bp = edit(starter('tug'),{op:'add',type:'parachute',at:[3,0,1],rotation:[0,0,270]});
  const f = createFlight(bp,{environment:'air'});
  f.chute = true;
  const camera = new PerspectiveCamera(), aim = flightCamera(camera);
  aim(f,'orbit',phone.width,phone.height,{...phone,orbit:new Vector3(0,0,1)});
  checkShip(camera,phone,f,new Vector3());
  visible(camera,phone,new Vector3(3*PITCH+6.4,0,PITCH));
});

test('formation and EVA framing use the same floating origin even far from launch', () => {
  const camera = new PerspectiveCamera(), aim = flightCamera(camera);
  const position = [2e9,0,300];
  const f = createFlight(starter('tug'),{position,quaternion:[0,1,0,0]});
  const host = createFlight(starter('station'),{position:[2e9+10,10,318]});
  for (const layout of [phone,desktop]) {
    aim(f,'formation',layout.width,layout.height,{...layout,nearby:[{flight:host}]});
    checkShip(camera,layout,f,new Vector3());
    checkShip(camera,layout,host,new Vector3(10,10,18));
  }
  const eva = startEVA(f);
  eva.position = [11,2,0];
  aim(f,'chase',phone.width,phone.height,phone);
  checkShip(camera,phone,f,new Vector3());
  visible(camera,phone,new Vector3(-11,3,0));
});

test('pilot looks along the nose and ground clearance survives a banked landing', () => {
  const camera = new PerspectiveCamera(), aim = flightCamera(camera);
  const f = createFlight(starter('explorer'),{quaternion:[0,1,0,0]});
  aim(f,'pilot',640,480);
  assert.ok(camera.getWorldDirection(new Vector3()).distanceTo(new Vector3(0,0,1))<1e-8);
  f.environment = 'air';
  f.position[1] = 1.45;
  f.quaternion = [0,0,1,0];
  aim(f,'chase',640,480);
  assert.ok(camera.position.y+f.position[1]>=.29);
});

test('stage separation preserves rigid boosters and imparts opposite kicks while coasting', () => {
  const f = createFlight(starter('carrier'),{position:[31000,100,127],velocity:[75,2,5]});
  const groups = separatedStages(f,stage(f));
  assert.equal(groups.length,2);
  for (const {blueprint,place} of groups) {
    assert.deepEqual(blueprint.parts.map(p => p.type),['decoupler','tank','chemical']);
    const model = new Group(), origin = new Vector3(...f.position);
    assert.ok(place(model,0,origin));
    assert.ok(model.position.length()<1e-8);
    const pivot = bounds(blueprint).getCenter(new Vector3());
    origin.addScaledVector(new Vector3(...f.velocity),3);
    assert.ok(place(model,3,origin));
    assert.ok(Math.abs(model.localToWorld(pivot.clone()).x)>Math.abs(pivot.x)+1);
    assert.ok(!place(model,30,origin));
  }
});

test('mission formation view keeps the next aperture and ship in frame', () => {
  const camera = new PerspectiveCamera(), aim = flightCamera(camera);
  const f = createFlight(starter('tug'),{position:[-3,-1.5,23]});
  const targetBox = new Box3(new Vector3(-2,-2,-.2),new Vector3(2,2,.2));
  for (const layout of [phone,desktop]) {
    aim(f,'formation',layout.width,layout.height,{...layout,targetBox});
    checkShip(camera,layout,f,new Vector3());
    for (const x of [-2,2]) for (const y of [-2,2]) {
      visible(camera,layout,new Vector3(x,y,0).sub(new Vector3(...f.position)));
    }
  }
});
