import * as THREE from '../../src/vidgen/data/three/three.core.js';

/** A right-handed arc about local +Z, with the arrowhead tangent along +Y. */
export function createTurnGuide() {
  const group = new THREE.Group(), green = 0xc1ff65, ink = 0x0a2025;
  function add(geometry, color, order, opacity = 1) {
    const mesh = new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({color,opacity}));
    mesh.renderOrder = order;
    group.add(mesh);
    return mesh;
  }

  // Keep the axis lighter than the turn and outline the arrow against bright hulls.
  add(new THREE.CylinderGeometry(.012,.012,2.36,8).rotateX(Math.PI/2),green,4,.8);
  for (const z of [-1.18,1.18]) add(new THREE.SphereGeometry(.035,10,8),green,4).position.z = z;
  const arc = 1.22*Math.PI;
  for (const [color,order,tube,width,length] of [[ink,5,.055,.16,.39],[green,6,.034,.13,.32]]) {
    const trail = new THREE.TorusGeometry(1,tube,8,64,arc).rotateZ(-arc-.14);
    const uv = trail.attributes.uv, colors = [];
    for (let i=0;i<uv.count;i++) colors.push(1,1,1,.15+.85*uv.getX(i));
    trail.setAttribute('color',new THREE.Float32BufferAttribute(colors,4));
    add(trail,color,order).material.vertexColors = true;
    add(new THREE.ConeGeometry(width,length,20),color,order).position.x = .988;
  }

  const centre = new THREE.Vector3();
  let radius;
  function setTurn({ turnAxis, com }, size) {
    group.visible = !!turnAxis;
    if (!turnAxis) return;
    group.position.fromArray(com);
    radius = size*.25;
    const axis = new THREE.Vector3(...turnAxis);
    // Follow the nose for pitch/yaw, the right wing for roll.
    const radial = Math.abs(axis.z) > .8 ? new THREE.Vector3(1,0,0) : new THREE.Vector3(0,0,-1);
    radial.projectOnPlane(axis).normalize();
    const tangent = new THREE.Vector3().crossVectors(axis,radial);
    group.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(radial,tangent,axis));
  }
  function fit(camera, width, height) {
    if (!group.visible) return;
    camera.updateMatrixWorld();
    centre.copy(group.position).applyMatrix4(camera.matrixWorldInverse);
    const metresPerPixel = 2*Math.max(camera.near,-centre.z)/(height*camera.projectionMatrix.elements[5]);
    // The legend can wrap to two lines above an off-centre hull on a phone.
    const above = height/2 - centre.y/metresPerPixel;
    const limit = Math.min(Math.min(width,height)*.25,Math.max(32,above-50));
    const pixels = Math.min(limit,Math.max(48,radius/metresPerPixel));
    group.scale.setScalar(pixels*metresPerPixel);
  }
  return { group, setTurn, fit };
}
