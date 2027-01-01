import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { createSurveyROV } from 'vidgen/space-rov';
import { cavern,marineSnow } from '../../src/vidgen/data/web/modules/space-water.js';
import { seaCity } from './universe-sea-city.mjs';
import { aimDive,seaLife } from './universe-sea-life.mjs';

export function seaView(app,site,sea) {
  const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(57,1,.09,250);
  scene.fog=new THREE.FogExp2(0x063b58,.023);
  const rov=createSurveyROV({glow:site.glow,serial:'L-02'});
  const {lamps,axes,object:hull}=rov;
  scene.add(hull);
  const uniforms={
    field:site.sky.uniforms.field,lamps:{value:lamps},axes:{value:axes},
    ping:{value:new THREE.Vector4(0,0,0,-10)},focal:{value:0},t:{value:0},
    ice:{value:Number(sea.frozen)},survey:{value:0},
  };
  cavern(scene,uniforms);
  marineSnow(scene,uniforms,rng(1905));
  const city=seaCity(scene,sea,site.glow);
  const subjects=seaLife(scene,sea);
  const sun=new THREE.DirectionalLight(0xb2f8ff,2.29),rim=new THREE.DirectionalLight(0x4fffff,3.45);
  const torch=new THREE.PointLight(0xffb864,0,24,1.37);
  sun.position.set(-.48,1,.27);
  rim.position.set(.34,.14,-1);
  torch.position.set(0,-27,-13);
  scene.add(sun,rim,torch,new THREE.HemisphereLight(0x74e3ff,0x9774fa,1.13));
  const lighting=rigEnvironment(app.view.renderer,scene);
  const frame={
    camera,subjects,obstacles:[hull],location:(sea.world==='mars'?'Mars':'Proxima')+' · Glass Lake',
    guide:'Frame wildlife',hint:'Use Wildlife (N) in the lamp court.',
  };
  return {
    frame,
    draw(c,aspect) {
      const t=app.v.flight.elapsed;
      const greeting=app.v.greetings[sea.world];
      const count=city(c,greeting,t);
      torch.intensity=greeting?31+8*Math.sin(3*t):4;
      for (const s of subjects) s.update(c,t,count);
      aimDive(c,camera,aspect);
      frame.target=c.watch;
      hull.visible=!c.watch;
      rov.update(t,c);
      uniforms.t.value=t;
      uniforms.focal.value=app.view.canvas.height/(2*Math.tan(camera.fov*Math.PI/360));
      uniforms.survey.value=Number(!!c.watch);
      app.view.renderer.render(scene,camera);
    },
    dispose() {
      lighting?.dispose();
      const owned=new Set();
      scene.traverse(o=>{
        if (!o.isSprite && o.geometry) owned.add(o.geometry);
        if (o.isInstancedMesh) owned.add(o);
        if (o.material) owned.add(o.material);
        if (o.material?.map && o.material.map!==site.glow) owned.add(o.material.map);
      });
      for (const r of owned) r.dispose();
    },
  };
}
