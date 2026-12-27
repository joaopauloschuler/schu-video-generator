import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { createSurveyROV } from './europa-rov.mjs';
import { lighting,marineSnow,shaft } from './europa-water.mjs';
import { seaCity } from './universe-sea-city.mjs';
import { aimDive,seaLife } from './universe-sea-life.mjs';

function cavern(scene,uniforms) {
  const surface=new THREE.ShaderMaterial({
    uniforms,side:THREE.DoubleSide,
    vertexShader:`
      varying vec3 p;
      void main() {
        p=(modelMatrix*vec4(position,1.)).xyz;
        gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);
      }
    `,
    fragmentShader:lighting+shaft+`
      uniform sampler2D field;
      uniform float t, ice, survey;
      varying vec3 p;
      void main() {
        vec3 d=p-cameraPosition;
        float reach=length(d);
        d/=reach;
        float h=clamp(.27+d.y,.0,1.);
        float x=d.x+d.z*.16+d.y*.64+cameraPosition.x*.022;
        vec4 caustic=texture2D(field,vec2(x+.015*t,.057*d.y-.018*t));
        float rays=.48*caustic.a+.48*texture2D(field,vec2(x*.47,.015*t)).g;
        vec3 blue=mix(vec3(.002,.018,.061),vec3(.013,.25,.35),h);
        blue+=vec3(.05,.59,.61)*h*(.5+.5*h)*smoothstep(.35,.74,rays);
        vec2 uv=p.xz*.044;
        vec4 stone=texture2D(field,uv);
        vec4 grain=texture2D(field,uv*6.);
        float seams=smoothstep(.82,.99,1.-abs(stone.a+grain.g*.11-.51)*6.);
        vec3 rock=vec3(.045,.14,.19)*(.34+stone.g+grain.a*.48+seams);
        if (p.y>-12.) {
          vec4 wave=texture2D(field,uv+.012*t+stone.rg*.23);
          float sun=exp(-.014*dot(p.xz,p.xz));
          rock=vec3(.22,.86,.98)*(.06+wave.g*stone.a+sun*.8+ice*seams*.54);
        }
        float scatter=0.;
        for (int i=0;i<2;i++) {
          scatter+=shaft(d,reach,lamps[i],axes[i]);
          rock+=vec3(.45,.87,1.)*spot(p-lamps[i],axes[i]);
        }
        vec3 color=mix(blue,rock,exp(-.041*reach));
        color+=vec3(.08,.36,.52)*scatter*(1.-survey);
        gl_FragColor=vec4(color,1.);
        #include <colorspace_fragment>
      }
    `,
  });
  const floor=new THREE.PlaneGeometry(210,210,90,90).rotateX(-Math.PI/2);
  const p=floor.attributes.position;
  for (let i=0;i<p.count;i++) {
    const x=p.getX(i),z=p.getZ(i);
    p.setY(i,-42+.62*Math.sin(x*.74+z*.34)+.31*Math.cos(z*1.43));
  }
  const ceiling=new THREE.Mesh(new THREE.PlaneGeometry(210,210).rotateX(Math.PI/2),surface);
  ceiling.position.y=-5;
  scene.add(new THREE.Mesh(floor,surface),ceiling,new THREE.Mesh(new THREE.SphereGeometry(173,36,20),surface));
}

export function seaView(app,site,sea) {
  const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(57,1,.09,250);
  scene.fog=new THREE.FogExp2(0x063b58,.023);
  const rov=createSurveyROV(scene,site.glow,'L-02');
  const {lamps,axes,hull}=rov;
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
      rov.update({subX:c.x,subDepth:-c.y,subY:-c.z,subVx:c.vx,subVy:c.vz,subSink:c.vy,elapsed:t},
        {yaw:-c.yaw,pitch:-c.pitch});
      uniforms.t.value=t;
      uniforms.focal.value=app.view.canvas.height/(2*Math.tan(camera.fov*Math.PI/360));
      uniforms.survey.value=Number(!!c.watch);
      app.view.renderer.render(scene,camera);
    },
    dispose() {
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
