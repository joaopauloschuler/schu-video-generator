import * as THREE from 'three';
import { station, gateDisplay } from './kestrel.mjs';

/** Render the original station and course in the active ship's floating frame. */
export function courseView(view,course) {
  const scenery = new THREE.Group();
  scenery.add(station());
  view.scene.add(scenery);
  const gates = gateDisplay(scenery);
  const target = new THREE.Vector3();
  let previous = 0;
  function place(flight,gateIndex) {
    scenery.position.fromArray(flight.position).negate();
    gates({gates:course.route.gates,gateIndex});
  }
  function update() {
    const {flight,route,info} = course;
    const {gate} = info;
    const dt = flight.elapsed-previous;
    previous = flight.elapsed;
    place(flight,route.gateIndex);
    const goal = new THREE.Vector3(gate?.x,gate?.y,gate?.range);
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
