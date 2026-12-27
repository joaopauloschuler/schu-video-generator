import * as THREE from 'three';
import { cityCamera, aimCity, walkCity } from './universe-city-plan.mjs';
import { citySky } from './universe-city-sky.mjs';
import { cityLand } from './universe-city-land.mjs';
import { cityArt } from './universe-city-art.mjs';
import { facilities } from './universe-city-works.mjs';
import { neighborhoods } from './universe-city-streets.mjs';
import { concourse } from './universe-concourse.mjs';
import { observationDeck } from './universe-observation.mjs';

export function cityView(plan,ship,blueprint) {
  const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(54,1,.17,3800);
  const sky=citySky(scene,plan),art=cityArt(scene);
  cityLand(scene,plan,sky.uniforms,art);
  const works=facilities(scene,art,plan);
  const traffic=neighborhoods(scene,art,plan);
  let deck;
  scene.traverse(o=>{
    if (o.isMesh && !o.isInstancedMesh && o.material.isMeshStandardMaterial) o.receiveShadow=o.castShadow=true;
  });
  const rooms=concourse(scene,art,plan,ship,blueprint);
  const illuminate=art.finish();
  return {
    scene,camera,
    draw(renderer,pose,aspect,light,elapsed,t) {
      aimCity(pose,camera,aspect);
      const day=sky.update(camera,light,elapsed,t);
      if (pose.view==='deck') deck??=observationDeck(scene,ship,blueprint);
      deck?.update(pose,aspect,day,t);
      illuminate(day);
      rooms.update(pose,camera,t);
      traffic.update(camera,pose,t);
      works(t);
      renderer.render(scene,camera);
    },
    dispose() { deck?.dispose(); rooms.dispose(); traffic.dispose(); sky.dispose(); art.dispose(); },
  };
}

export function cityControls(app,visit) {
  const {canvas}=app.view, pointers=new Map();
  const active=()=>app.mode==='surface'&&!app.blocked;
  const {clamp}=THREE.MathUtils;
  function turn(dx,dy) {
    const c=visit.pose;
    c.yaw+=dx;
    if (c.view==='street'||c.view==='deck') c.pitch=clamp(c.pitch+dy,-1.18,1.38);
    else if (c.view==='aerial') c.pitch=clamp(c.pitch-dy,-1.54,-.35);
    else c.pitch=clamp(c.pitch-dy,-.68,.28);
  }
  function zoom(factor) {
    const c=visit.pose;
    if (c.view==='aerial') c.zoom=clamp(c.zoom*factor,.31,2.36);
    else if (c.view==='deck') c.zoom=clamp(c.zoom*factor,.5,1.2);
    else if (c.view==='skyline') c.zoom=clamp(c.zoom*factor,.48,1.29);
  }
  function span() {
    const [a,b]=pointers.values();
    return Math.max(1,Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY));
  }
  canvas.addEventListener('pointerdown',e=>{
    if (!active() || e.button || pointers.size>=2) return;
    pointers.set(e.pointerId,e);
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener('pointermove',e=>{
    const prior=pointers.get(e.pointerId);
    if (!active() || !prior) return;
    if (pointers.size===2) {
      const before=span();
      pointers.set(e.pointerId,e);
      zoom(before/span());
    } else {
      const scale=2.85/Math.min(canvas.clientWidth,canvas.clientHeight);
      turn((prior.clientX-e.clientX)*scale,(prior.clientY-e.clientY)*scale);
      pointers.set(e.pointerId,e);
    }
  });
  for (const type of ['pointercancel','pointerup','lostpointercapture']) {
    canvas.addEventListener(type,e=>pointers.delete(e.pointerId));
  }
  canvas.addEventListener('wheel',e=>{
    if (!active()) return;
    e.preventDefault();
    zoom(Math.exp(e.deltaY*.0012));
  },{passive:false});
  document.addEventListener('keydown',e=>{
    if (!active() || e.defaultPrevented || e.altKey || e.metaKey || e.ctrlKey || e.isComposing ||
      e.target.closest('input,textarea,select,[contenteditable],dialog')) return;
    if (/^(Key[WASD]|Arrow(Left|Right|Up|Down))$/.test(e.code)) {
      e.preventDefault();
      if (!e.repeat) app.controls.press(e.code,e.code);
    }
    if (e.code==='KeyF' && visit.pose.view==='deck' && !e.repeat) visit.frame();
    if (e.code==='KeyE' && !e.repeat) visit.interact();
    if (e.code==='Escape') visit.leave();
  });
  return {
    clear:()=>pointers.clear(),
    focus:(view,target)=>{visit.pose=cityCamera(view,target);},
    step(input,dt) {
      const c=visit.pose;
      if (c.lift) {
        c.lift=Math.max(0,c.lift-dt);
        return;
      }
      turn(-input.yaw*dt*2,input.pitch*dt*2);
      if (c.view==='street') walkCity(c,visit.plan,input.forward,input.right,dt);
      else {
        turn(-input.right*dt,0);
        zoom(Math.exp(-input.forward*dt));
      }
    },
  };
}
