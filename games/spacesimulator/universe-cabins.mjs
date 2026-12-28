import * as THREE from 'three';
import { cabinArt } from './universe-cabin-art.mjs';
import { makeCabin } from './universe-bulkheads.mjs';
import { buildWheel } from './universe-wheel.mjs';
import { OMEGA } from './universe-walk.mjs';

export function cabinView(hull) {
  const art=cabinArt(), scene=new THREE.Scene(), deck=new THREE.Group(), cells=new Map();
  const camera=new THREE.PerspectiveCamera(69,1,.008,45);
  const key=new THREE.PointLight(0xffedd6,1.21,2.85);
  const fill=new THREE.HemisphereLight(0xebf6ff,0x95b5df,1.10);
  const rim=new THREE.DirectionalLight(0x8acaff,1.47);
  rim.position.set(-.55,.71,-.52);
  const eye=new THREE.PointLight(0x76e9ff,.18,1.95);
  scene.add(deck,key,fill,rim,eye);
  const haze=new THREE.FogExp2(0x061223,.226);
  let wheel,current,ring;
  function stream(room) {
    const keep=new Set([room.id]), queue=[room];
    for (const r of queue) {
      for (const d of r.doors) {
        const adj=hull.byId.get(d.to);
        if (!keep.has(d.to) && adj.center.reduce((sum,n,i) => sum+Math.abs(n-room.center[i]),0)<=4) {
          queue.push(adj);
          keep.add(adj.id);
        }
      }
    }
    for (const [id,c] of cells) {
      if (!keep.has(id)) {
        c.object.removeFromParent();
        cells.delete(id);
      }
    }
    for (const r of queue) {
      if (cells.has(r.id)) continue;
      const cell=makeCabin(art,hull,r);
      cells.set(r.id,cell);
      deck.add(cell.object);
    }
    current=room;
  }
  function update(v,width,height) {
    const p=v.player, room=hull.byId.get(p.room), time=v.flight.elapsed;
    if (room!==current) stream(room);
    if (p.ring && room!==ring) {
      wheel?.object.removeFromParent();
      wheel=buildWheel(art,room);
      scene.add(wheel.object);
      ring=room;
    }
    deck.visible=!p.ring;
    if (wheel) wheel.object.visible=p.ring;
    scene.fog=p.ring ? null:haze;
    camera.aspect=width/height;
    camera.fov=THREE.MathUtils.clamp(2*Math.atan(.92/camera.aspect)*180/Math.PI,66,105);
    camera.updateProjectionMatrix();
    camera.rotation.set(p.pitch,p.yaw,p.roll,'YXZ');
    if (!p.ring) {
      camera.position.fromArray(room.center);
      camera.position.x+=p.offset[0]; camera.position.y+=p.offset[1]; camera.position.z+=p.offset[2];
      key.position.fromArray(room.center);
      key.position.y+=.372;
      for (const cell of cells.values()) {
        for (const [id,gate] of cell.doors) {
          gate.closed.visible=v.closed.includes(id);
          gate.shadow.visible=!cells.has(gate.to);
        }
        for (const rotor of cell.spin) rotor.rotation.z=time*OMEGA;
      }
    } else {
      wheel.update(p,time,camera);
      key.position.set(0,.49,-.296).applyQuaternion(camera.quaternion).add(camera.position);
    }
    eye.position.copy(camera.position);
  }
  return {art,scene,camera,deck,cells,key,rim,fill,eye,update,dispose:art.dispose};
}
