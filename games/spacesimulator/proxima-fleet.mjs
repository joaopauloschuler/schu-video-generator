import * as THREE from 'three';
import { craft } from 'vidgen/space-craft';
import { plane } from 'vidgen/space-plane';
import { runningLight } from './titan-floatplane.mjs';
import { proximaHeight } from './proxima-world.mjs';
import { parkProximaPlane } from './proxima-aircraft.mjs';
import { obscuresRover } from './proxima-camera.mjs';

const { degToRad, smoothstep } = THREE.MathUtils;
const at = (x,y,z) => new THREE.Matrix4().makeTranslation(x,y,z);
const v = (x,y,z) => new THREE.Vector3(x,y,z);

function wheels(kit) {
  const parts = kit.bins();
  parts.add('dark',new THREE.CylinderGeometry(.46,.46,.41,28).rotateZ(Math.PI/2));
  parts.add('paint',new THREE.CylinderGeometry(.31,.31,.44,18).rotateZ(Math.PI/2));
  parts.add('accent',new THREE.CylinderGeometry(.17,.17,.49,6).rotateZ(Math.PI/2));
  for (let j=0;j<18;j++) {
    const axis = new THREE.Matrix4().makeRotationX(j*Math.PI/9);
    parts.box('dark',.43,.067,.076,axis.multiply(at(0,.466,0)));
  }
  return parts.group('Tread');
}

function fieldRover(scene, kit, glow, contact) {
  const rover = new THREE.Group(), hull = new THREE.Group();
  rover.add(hull);
  scene.add(rover);
  const patch = contact(rover,4.9,6.3);
  const body = kit.bins();
  body.box('dark',1.9,.42,3.63,at(0,-.19,0));
  body.box('accent',1.94,.25,3.55,at(0,.09,0));
  body.box('paint',1.82,1.09,1.73,at(0,.74,-.82));
  body.box('glass',1.9,.65,1.83,at(0,.86,-.84));
  body.box('paint',2,.11,1.91,at(0,1.29,-.85));
  body.box('steel',.12,1.42,.12,at(0,1.13,.95));
  body.box('paint',.86,.33,.38,at(0,1.96,.95));
  body.box('glass',.77,.22,.41,at(0,1.98,.95));
  body.box('cells',1.59,.07,1.4,at(0,1.39,-.88));
  const tires = [], wheel = wheels(kit);
  for (const side of [-1,1]) {
    body.box('accent',.1,.78,.12,at(.89*side,.86,-.76));
    body.box('paint',.32,.11,3.72,at(side,0,0));
    body.box('steel',.12,.12,3.41,at(side*1.05,-.32,0));
    body.box('window',.46,.23,.12,at(side*.57,.24,-1.77));
    runningLight(hull,glow,0x9ffff8,1.7,side*.57,.26,-1.9);
    runningLight(hull,glow,0xff4514,1.08,side*.66,.09,1.94);
    for (const z of [-1.32,0,1.32]) {
      const x = side*1.23;
      const tire = wheel.clone();
      rover.add(tire);
      tires.push({ tire,x,z });
      body.rod('steel',v(x,-.56,z),v(.74*side,0,z*.67),.117);
    }
  }
  const crate = kit.container({ size:[1.59,.69,1.41], skin:'foil' });
  crate.position.set(0,.56,.93);
  const mast = kit.antenna({ kind:'whip', length:1.72 });
  mast.position.set(.71,.88,1.39);
  const dish = kit.dish({ diameter:.81 });
  dish.position.set(-.55,.87,.83);
  dish.rotation.x = .73;
  const shutters = new THREE.Mesh(new THREE.BoxGeometry(1.96,.72,1.89),new THREE.MeshStandardMaterial({color:0x74e0ec}));
  shutters.position.set(0,.86,-.84);
  hull.add(body.group('Cabin'),crate,dish,mast,shutters);
  return f => {
    rover.visible = f.stage === 'proximaRover' || f.stage === 'proximaRadio';
    if (!rover.visible) return;
    shutters.visible = f.shutters;
    const yaw = degToRad(f.heading), c = Math.cos(yaw), s = Math.sin(yaw);
    rover.position.set(f.x,0,-f.y);
    rover.rotation.y = -yaw;
    let lift = 0, pitch = 0, roll = 0;
    for (const { tire,x,z } of tires) {
      const h = proximaHeight(f.x+c*x-s*z, f.y-s*x-c*z);
      tire.position.set(x,h+.5,z);
      tire.rotation.x = -2*(f.x*s+f.y*c);
      lift += h/6;
      pitch -= z*h/(4*1.32**2);
      roll += x*h/(6*1.23**2);
    }
    hull.position.y = lift+1.09;
    hull.rotation.set(Math.atan(pitch),0,Math.atan(roll));
    patch.position.y = lift+.085;
    patch.quaternion.copy(hull.quaternion);
  };
}

function surveyPlane(scene, glow, contact) {
  const jet = plane('skiff',{ seed:24, wing:{ span:16.6 }, scheme:'paint', accent:0xff5326,
    registration:'DUSK 18', scorch:.09, gear:1, occlusion:0 });
  const body = new THREE.Group();
  jet.object.rotation.y = Math.PI;
  body.add(jet.object);
  scene.add(body);
  const lamp = runningLight(body,glow,0x5cdcff,4,0,0,jet.spec.body.length*.5+.6);
  const patch = contact(scene,9,22);
  const wings = contact(scene,21,7);
  const stand = {};
  parkProximaPlane(stand);
  return (f,shot) => {
    const pilot = f.stage === 'proximaFlight' || f.stage === 'proximaStrip';
    body.visible = f.base===5 && (pilot || !obscuresRover(f,shot,stand.x,stand.y,9.4));
    wings.visible = patch.visible = body.visible && (!pilot || f.altitude<18);
    if (!body.visible) return;
    const { x,y,bank,pitch,heading,altitude,throttle } = pilot ? f : stand;
    body.position.set(x,altitude-jet.anchors.ground+.05,-y);
    body.rotation.set(degToRad(pitch),-degToRad(heading),-degToRad(bank),'YXZ');
    for (const shade of [patch,wings]) {
      shade.position.set(x,.064,-y);
      shade.rotation.y = -degToRad(heading);
      shade.material.opacity = 1-smoothstep(altitude,0,18);
    }
    const gear = 1-smoothstep(altitude,6,32);
    lamp.scale.setScalar(throttle*5);
    jet.update(f.surfaceTime,{ gear, throttle, controls:{ elevon:-.5*pitch,roll:.42*bank,flap:12*gear } });
  };
}

export function proximaFleet(scene, glow, contact) {
  const ship = craft('lander',{ seed:241, accent:0xff4e12, foil:'gold', legs:4, occlusion:0 });
  for (const name of ['steel','aluminium','foil','foil-silver']) ship.materials[name].metalness = .34;
  ship.materials.cells.emissive.setHex(0x173775);
  ship.object.rotation.set(-Math.PI/2,0,.73);
  ship.object.scale.setScalar(1.29);
  const light = new THREE.PointLight(0xff8839,0,19);
  scene.add(ship.object,light);
  const patch = contact(scene,13,13);
  const drive = fieldRover(scene,ship.kit,glow,contact);
  let fly;
  return { kit:ship.kit, update(f,shot) {
    const descent = f.stage === 'proximaDescent';
    const x = descent ? f.x : f.landerX, y = descent ? f.y : f.landerY;
    const height = descent ? f.altitude : 0;
    const throttle = descent ? f.throttle : 0;
    ship.object.visible = !obscuresRover(f,shot,x,y,6);
    ship.object.position.set(x,height+.645*ship.size.length,-y);
    patch.position.set(x,.044,-y);
    patch.material.opacity = 1-smoothstep(height,0,18);
    ship.update(f.surfaceTime,{ throttle });
    light.position.set(x,height+1,-y);
    light.intensity = throttle*148;
    drive(f);
    if (f.base===5) fly ??= surveyPlane(scene,glow,contact);
    fly?.(f,shot);
  } };
}
