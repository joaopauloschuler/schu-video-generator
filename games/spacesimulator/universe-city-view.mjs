import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { cityCamera, aimCity, walkCity } from './universe-city-plan.mjs';
import { planetWorks } from './universe-heavens.mjs';
import { citySky } from './universe-city-sky.mjs';
import { cityWeather } from './universe-city-weather.mjs';
import { aimRover,roverPose,stepRover } from './universe-rover.mjs';
import { watchSubject } from './universe-forest-view.mjs';
import { roverView } from './universe-rover-view.mjs';
import { cityLand } from './universe-city-land.mjs';
import { cityArt } from './universe-city-art.mjs';
import { facilities } from './universe-city-works.mjs';
import { neighborhoods } from './universe-city-streets.mjs';
import { concourse } from './universe-concourse.mjs';
import { elevatorGate,distantPort } from './universe-tether.mjs';
import { stepDive,steerDive } from './universe-sea.mjs';
import { stepElevator } from './universe-elevator.mjs';
import { observationDeck } from './universe-observation.mjs';

export function cityView(plan,ship,blueprint) {
  const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(54,1,.17,3800);
  const sky=citySky(scene,plan),art=cityArt(scene);
  const land=cityLand(scene,plan,sky.uniforms,art,sky.dome),{field}=land;
  const weather=cityWeather(scene,sky,field);
  const works=facilities(scene,art,plan);
  const traffic=neighborhoods(scene,art,plan);
  let deck,lighting;
  scene.traverse(o=>{
    if (o.isMesh && !o.isInstancedMesh && o.material.isMeshStandardMaterial) o.receiveShadow=o.castShadow=true;
  });
  const projects=planetWorks(scene,plan.report.stellar,art.glow);
  const rooms=concourse(scene,art,plan,ship,blueprint);
  const rover=roverView(scene,art,plan,field,sky.uniforms);
  const {port}=plan.report;
  if (port.elevator) elevatorGate(art,port.elevator);
  const station=distantPort(scene,port);
  const illuminate=art.finish();
  return {
    scene,camera,field,rover,sky,weather,forest:land.forest,glow:art.glow,
    draw(renderer,pose,aspect,light,elapsed,t,flight) {
      if (pose.view!=='flight' && camera.view?.enabled) {
        camera.clearViewOffset();
        camera.near=.17;
      }
      if (station) {
        station.frame.visible=pose.view!=='elevator' && !(pose.view==='flight' && pose.y>150);
        if (station.frame.visible) station.update(t);
      }
      projects?.turn(t);
      land.forest.update(pose,t);
      if (flight) flight.aim(pose,aspect);
      else if (pose.view==='rover'||pose.view==='hike') {
        aimRover(pose,camera,aspect,field);
        watchSubject(pose,camera,field);
      }
      else aimCity(pose,camera,aspect);
      const day=sky.update(camera,light,elapsed,t);
      lighting??=rigEnvironment(renderer,scene);
      if (lighting) scene.environmentIntensity=.24+.76*day;
      if (pose.view==='deck') deck??=observationDeck(scene,ship,blueprint);
      deck?.update(pose,aspect,day,t);
      weather(camera,t,!!flight||pose.view==='rover'||pose.view==='hike'||(pose.view==='street'&&!pose.room&&!pose.lift));
      land.update(t);
      rover.update(pose,day);
      illuminate(day);
      rooms.update(pose,camera,t);
      traffic.update(camera,pose,t);
      works(t);
      land.reflect(renderer,camera);
      if (flight) flight.draw(pose);
      else renderer.render(scene,camera);
    },
    dispose() { lighting?.dispose(); station?.dispose(); rover.dispose(); deck?.dispose(); rooms.dispose(); traffic.dispose(); sky.dispose(); art.dispose(); },
  };
}

export function cityControls(app,visit) {
  const {canvas}=app.view, pointers=new Map();
  const active=()=>app.mode==='surface'&&!app.blocked;
  const {clamp}=THREE.MathUtils;
  function turn(dx,dy) {
    const c=visit.pose;
    if (c.view==='sea') return steerDive(c,dx,dy);
    if (dx||dy) delete c.watch;
    if (c.view==='elevator') {
      c.yaw+=dx;
      c.pitch=clamp(c.pitch+dy,-Math.PI,Math.PI);
      return;
    }
    if (c.view==='flight') {
      c.orbit+=dx;
      c.pitch=clamp(c.pitch+dy,-.94,.67);
      return;
    }
    if (c.view==='rover') {
      if (dx||dy) {
        c.orbit+=dx;
        c.pitch=clamp(c.pitch+dy,-.77,.085);
        c.look=1.45;
      }
      return;
    }
    c.yaw+=dx;
    if (c.view==='street'||c.view==='deck'||c.view==='hike') c.pitch=clamp(c.pitch+dy,-1.18,1.38);
    else if (c.view==='aerial') c.pitch=clamp(c.pitch-dy,-1.54,-.35);
    else c.pitch=clamp(c.pitch-dy,-.68,.28);
  }
  function zoom(factor) {
    const c=visit.pose;
    if (c.view==='elevator') c.zoom=clamp(c.zoom*factor,.53,1.11);
    else if (c.view==='rover'||c.view==='flight') c.zoom=clamp(c.zoom*factor,.75,1.67);
    else if (c.view==='aerial') c.zoom=clamp(c.zoom*factor,.31,2.36);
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
    if (e.code==='KeyF' && ['deck','rover','hike','elevator','sea'].includes(visit.pose.view) && !e.repeat) visit.frame();
    if (e.code==='KeyN' && visit.pose.stop && !e.repeat) visit.watch();
    if (e.code==='KeyE' && !e.repeat) visit.interact();
    if (e.code==='Escape') visit.leave();
  });
  return {
    clear:()=>pointers.clear(),
    focus:(view,target)=>{visit.pose=view==='rover'?roverPose(visit.plan):cityCamera(view,target);},
    step(input,dt) {
      const c=visit.pose;
      if (c.lift) {
        c.lift=Math.max(0,c.lift-dt);
        return;
      }
      if (c.view==='flight') return turn(-input.lookRight*dt*2,input.lookUp*dt*2);
      turn(-input.yaw*dt*2,input.pitch*dt*2);
      if (c.view==='sea') return stepDive(c,input,dt);
      if (c.view==='elevator') {
        turn(-input.right*dt,0);
        zoom(Math.exp(-input.forward*dt));
        stepElevator(c,dt);
        return;
      }
      if (c.view==='rover'||c.view==='hike') stepRover(c,visit.view.field,visit.plan,input,dt);
      else if (c.view==='street') walkCity(c,visit.plan,input.forward,input.right,dt);
      else {
        turn(-input.right*dt,0);
        zoom(Math.exp(-input.forward*dt));
      }
    },
  };
}
