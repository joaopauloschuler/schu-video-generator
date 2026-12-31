import * as THREE from 'three';

/** Keep movie frames at their output resolution on every device. */
export function viewport(renderer,output) {
  const canvas = renderer.domElement;
  const width = output?.width ?? canvas.clientWidth, height = output?.height ?? canvas.clientHeight;
  const ratio = output ? 1 : Math.min(globalThis.devicePixelRatio ?? 1,1.65,Math.sqrt(1650000/(width*height)));
  if (width && height && (canvas.width!==Math.floor(width*ratio) || canvas.height!==Math.floor(height*ratio))) {
    renderer.setDrawingBufferSize(width,height,ratio);
  }
  return {width,height};
}

export function shipPicker(canvas,camera,ship) {
  const ray = new THREE.Raycaster(), cursor = new THREE.Vector2();
  return function pick(x,y) {
    const rect = canvas.getBoundingClientRect();
    cursor.set(2*(x-rect.left)/rect.width-1,1-2*(y-rect.top)/rect.height);
    if (Math.abs(cursor.x)>1 || Math.abs(cursor.y)>1) return null;
    ray.setFromCamera(cursor,camera);
    const hits = [];
    for (const group of ship.parts.values()) group.traverseVisible(node => {
      if (node.isMesh && !node.userData.plume) ray.intersectObject(node,false,hits);
    });
    let block = hits[0]?.object;
    while (block && !block.userData.partId) block = block.parent;
    return block ? {id:block.userData.partId} : null;
  };
}
