import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { texture } from './airfield.mjs';
import { lampTexture } from './europa-sub-view.mjs';
import { frame } from './transfer-camera.mjs';
import { proximaHeight } from './proxima-world.mjs';
import { proximaSurfacePlan } from './proxima-surface.mjs';
import { proximaCamera } from './proxima-camera.mjs';
import { proximaDusk } from './proxima-dusk.mjs';
import { proximaLandscape } from './proxima-landscape.mjs';
import { proximaFleet } from './proxima-fleet.mjs';
import { proximaOutpost } from './proxima-outpost.mjs';
import { proximaRadar } from './proxima-radar.mjs';

/** Dusk field and its two survey routes. The scene uses (east, height, -north). */
export function createProximaSurfaceView(renderer,overlay) {
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(50,1,.18,12000);
  const glow = lampTexture(), sky = proximaDusk(scene);
  const shade = texture(128,128,ctx => {
    const fade = ctx.createRadialGradient(64,64,20,64,64,64);
    fade.addColorStop(0,'#030417ef');
    fade.addColorStop(.58,'#03041789');
    fade.addColorStop(1,'#03041700');
    ctx.fillStyle = fade;
    ctx.fillRect(0,0,128,128);
  });
  function contact(parent,w,d) {
    const patch = new THREE.Mesh(new THREE.PlaneGeometry(w,d).rotateX(-Math.PI/2),
      new THREE.MeshBasicMaterial({ map:shade,transparent:true,depthWrite:false }));
    patch.position.y = .071;
    parent.add(patch);
    return patch;
  }
  const ground = proximaLandscape(scene,sky.uniforms);
  const fleet = proximaFleet(scene,glow,contact);
  const base = proximaOutpost(scene,fleet.kit,glow,contact);
  const point = new THREE.Vector3();
  return (f,view,width,height) => {
    const p = proximaSurfacePlan(f);
    const shot = proximaCamera(f,p,view,width,height);
    const { eye, tilt, yaw, centerY, focal } = shot;
    frame(camera,width,height,centerY,focal);
    camera.position.set(eye.x,eye.altitude,-eye.y);
    camera.rotation.set(-tilt,-yaw,0,'YXZ');
    renderer.shadowMap.enabled = f.altitude<55;
    sky.update(f,camera);
    ground(f);
    fleet.update(f,shot);
    base(f,p,shot);
    rigEnvironment(renderer, scene);
    renderer.render(scene,camera);
    const project = (x,y,h) => {
      point.set(x,h,-y).project(camera);
      return { x:point.x*width/2, y:(1-point.y)*height/2-view.centerY-(view.down-view.up)/2,
        behind:point.z>1 || point.z< -1 };
    };
    const stop = f.stage==='proximaDescent';
    const target = stop ? project(p.x-p.dx,p.y-p.dy,.1) : project(p.x,p.y,proximaHeight(p.x,p.y)+2.5);
    proximaRadar(overlay,view,f,p,shot,target,project(f.x,f.y,f.altitude));
  };
}
