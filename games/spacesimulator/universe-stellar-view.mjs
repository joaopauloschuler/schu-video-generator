import * as THREE from 'three';
import { star } from 'vidgen/space-light';
import { flare,globe } from './universe-sky.mjs';
import { projectOrbit } from './universe-project-orbit.mjs';
import { engineeringModel } from './universe-stellar-art.mjs';
import { GREEN } from './universe-industry.mjs';

/** A local orrery with a separate stellar scale for the collectors. Reuse the bridge starfield. */
export function stellarView(app,world,viewport) {
  const {renderer,sky}=app.view;
  const controls=projectOrbit(viewport,renderer,()=>.32);
  const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(38,1,2,2400);
  const stage=new THREE.Group(),map=flare();
  const sun=new THREE.DirectionalLight(0xffe1ad,3.8);
  sun.position.set(-.92,.9,.51);
  const rim=new THREE.DirectionalLight(0x7cbfff,3.4);
  rim.position.set(.43,.51,-1);
  scene.add(stage,sun,rim,new THREE.HemisphereLight(0xb5dfff,0x5a80bf,1.42));
  let planet,source,model,solar,close;
  function update(report,plan) {
    model?.dispose();
    solar=plan.type==='swarm';
    close=plan.online && plan.type==='reservoir';
    if (solar && !source) {
      source=star(renderer,world==='mars'?'sun':'red-dwarf',{
        quality:'fast',glare:0,light:2.6,temperature:world==='mars'?5480:3070,spin:94,corona:1.5,
      });
      source.object.scale.setScalar(44);
      stage.add(source.object);
    }
    const green=report.progress===GREEN;
    if (!solar && planet?.green!==green) {
      planet?.object.removeFromParent();
      planet?.dispose();
      planet=globe(renderer,world,green);
      planet.object.scale.setScalar(58);
      planet.setSun(sun.position,{intensity:2.5});
      planet.spinner.rotation.y=1.45;
      stage.add(planet.object);
    }
    if (source) source.object.visible=solar;
    if (planet) planet.object.visible=!solar;
    model=engineeringModel(report,plan,map);
    stage.add(model.object);
  }
  function render({w,h,angle,pitch,yaw,zoom}) {
    camera.aspect=w/h;
    const slope=Math.tan(camera.fov*Math.PI/360)*Math.min(camera.aspect,1);
    const radius=solar?121:close?102:128;
    camera.position.z=radius/Math.sin(Math.atan(slope));
    camera.zoom=zoom;
    camera.updateProjectionMatrix();
    stage.position.set(solar||close?0:-20,solar||close?0:-12,0);
    stage.rotation.set(pitch,yaw,.10,'ZXY');
    model.turn(angle);
    if (solar) source.update(angle);
    renderer.render(sky.stars.object,camera);
    const clear=renderer.autoClear;
    renderer.autoClear=false;
    try { renderer.render(scene,camera); }
    finally { renderer.autoClear=clear; }
  }
  return {
    ...controls,update,
    draw(width,height) { controls.draw(width,height,render); },
    dispose() { model.dispose(); source?.dispose(); planet?.dispose(); map.dispose(); },
  };
}
