import * as THREE from 'three';
import { shipStatus } from './universe-voyage.mjs';

// Frost is pulled into a leaking seam. Live cables spit incandescent metal.
// A second emitter on the same block vents into space.
export function alarmEffect(parent,outside=false) {
  const root=new THREE.Group();
  const jets=new THREE.InstancedMesh(new THREE.IcosahedronGeometry(1,0),
    new THREE.MeshBasicMaterial({transparent:true,depthWrite:false,blending:THREE.AdditiveBlending}),60);
  jets.frustumCulled=false;
  const flare=new THREE.PointLight(0xff6434,0,outside?5:1.25);
  const point=new THREE.Object3D();
  const rim=new THREE.Mesh(new THREE.TorusGeometry(.097,.008,6,24),
    new THREE.MeshBasicMaterial({color:0xff582b}));
  root.add(jets,flare,rim);
  const group=new THREE.Group();
  group.add(root);
  parent.add(group);
  root.scale.setScalar(outside?3.2:1);

  function update(v,hull,active=true) {
    const fault=active && v.incident;
    root.visible=!!fault;
    if (!fault) return;
    if (outside) group.quaternion.fromArray(v.flight.quaternion);
    const room=hull.byId.get(fault.id);
    const time=v.flight.elapsed;
    const leak=fault.kind==='breach';
    const color=leak?0x92faff:0xff9b45;
    root.position.fromArray(room.center);
    if (outside) {
      // Aim an external vent into an open cell when the module has one.
      const directions=[[0,1,0],[1,0,0],[-1,0,0],[0,-1,0],[0,0,1],[0,0,-1]];
      const n=directions.find(axis=>!room.doors.some(d=>d.normal.every((x,i)=>x===axis[i]))) ?? directions[0];
      root.quaternion.setFromUnitVectors(THREE.Object3D.DEFAULT_UP,new THREE.Vector3(...n));
      root.translateY(.82*room.part.scale);
    } else {
      root.position.add(new THREE.Vector3(.47,.023,-.56));
      root.quaternion.setFromUnitVectors(THREE.Object3D.DEFAULT_UP,new THREE.Vector3(-.71,.19,.66).normalize());
    }
    rim.rotation.x=Math.PI/2;
    rim.rotation.z=time;
    jets.material.color.setHex(color);
    jets.material.opacity=leak?.64:.91;
    flare.color.setHex(color);
    flare.intensity=(outside?3:.053)*(leak?1:.55+.75*Math.sin(7.7*time)**2);
    for (let i=0;i<jets.count;i++) {
      const t=(time*(leak?1.2:1.95)+i*.618)%1;
      const far=leak && !outside ? 1-t:t;
      const spread=.016+far*(leak?.095:.182);
      const phase=i*2.7;
      point.position.set(Math.cos(phase)*spread,far*(.26+.14*Math.sin(i)),Math.sin(phase)*spread);
      const size=(leak?.008:.005)*Math.sin(Math.PI*t);
      point.scale.set(size,size*(leak?2:6),size);
      point.rotation.set(.42*Math.sin(phase),0,-.42*Math.cos(phase));
      point.updateMatrix();
      jets.setMatrixAt(i,point.matrix);
    }
    jets.instanceMatrix.needsUpdate=true;
  }
  return {update,dispose() {
    group.removeFromParent();
    for (const item of [rim,jets]) {
      item.geometry.dispose();
      item.material.dispose();
    }
    jets.dispose();
    flare.dispose();
  }};
}

export function emergencyLights(view,v) {
  const {key,rim,eye,fill}=view, state=shipStatus(v);
  const pressure=state.vacuum.has(v.player.room);
  const pulse=.74+.26*Math.sin(v.flight.elapsed*3.4);
  key.color.setHex(state.blackout?0xff3e13:pressure?0xff6940:0xffedd6);
  key.intensity=state.blackout?.83*pulse:pressure?1.6*pulse:1.21;
  fill.intensity=state.blackout?.19:1.1;
  rim.intensity=state.blackout?.28:1.47;
  eye.intensity=state.blackout?.085:.18;
  view.art.dim(state.blackout);
}
