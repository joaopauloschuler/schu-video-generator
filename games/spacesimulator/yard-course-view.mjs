import * as THREE from 'three';
import { texture } from './airfield.mjs';
import { station, gateDisplay } from './kestrel.mjs';
import { RUNWAY_Z } from './yard-glide.mjs';
import { RINGS, ZONE } from './yard-soaring.mjs';

/** Render a route in the active ship's floating frame, including replay seeks. */
function gateScene(view,course,gates,scenery) {
  view.local.add(scenery);
  const display = gateDisplay(scenery);
  const target = new THREE.Vector3();
  let previous = 0;
  function place(flight,gateIndex) {
    scenery.position.fromArray(flight.position).negate();
    display({gates,gateIndex});
  }
  function update() {
    const {flight,route} = course;
    const index = route.gateIndex, gate = gates?.[index];
    const dt = flight.elapsed-previous;
    previous = flight.elapsed;
    place(flight,index);
    const goal = new THREE.Vector3(gate?.x,gate?.y,gate?.range);
    if (!gate && flight.environment==='air') goal.z = RUNWAY_Z-ZONE.end;
    if (!flight.elapsed) target.copy(goal);
    else target.lerp(goal,1-Math.exp(-dt*4));
    const size = (gate?.radius ?? 2)*2.4;
    view.targetBox.setFromCenterAndSize(target,new THREE.Vector3(size,size,.4));
  }

  function dispose() {
    scenery.removeFromParent();
    const resources = new Set();
    scenery.traverse(node => {
      if (node.geometry) resources.add(node.geometry);
      if (node.material?.map) resources.add(node.material.map);
      if (node.material) resources.add(node.material);
      if (node.isInstancedMesh) resources.add(node);
    });
    for (const resource of resources) resource.dispose();
  }
  update();
  return {
    update, dispose,
    snapshot:() => ({gateIndex:course.route.gateIndex,box:view.targetBox.clone()}),
    replay(flight,{gateIndex,box}) {
      place(flight,gateIndex);
      view.targetBox.copy(box);
    },
  };
}

export function courseView(view,course) {
  const scenery = new THREE.Group();
  scenery.add(station());
  return gateScene(view,course,course.route.gates,scenery);
}

export function soaringView(view,run) {
  const scenery = new THREE.Group();
  const gates = RINGS.map(({distance,height,radius}) => ({x:0,y:height,range:RUNWAY_Z-distance,radius}));
  const length = ZONE.end-ZONE.start;
  const map = texture(256,256,ctx => {
    ctx.strokeStyle = '#ffbc35';
    ctx.lineWidth = 9;
    for (let i=0;i<2;i++) {
      ctx.beginPath();
      ctx.moveTo(5,0);
      ctx.lineTo(5,256);
      ctx.moveTo(23,157);
      ctx.lineTo(47,128);
      ctx.lineTo(23,99);
      ctx.stroke();
      ctx.translate(256,0);
      ctx.scale(-1,1);
    }
  });
  map.wrapT = THREE.RepeatWrapping;
  map.repeat.y = 30;
  const zone = new THREE.Mesh(new THREE.PlaneGeometry(2*ZONE.halfWidth,length),
    new THREE.MeshBasicMaterial({map,transparent:true,depthWrite:false}));
  zone.rotation.x = -Math.PI/2;
  zone.position.set(0,.06,RUNWAY_Z-ZONE.start-length/2);
  scenery.add(zone);
  return gateScene(view,{flight:run.flight,route:run},gates,scenery);
}
