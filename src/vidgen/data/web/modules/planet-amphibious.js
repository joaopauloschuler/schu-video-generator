// Pontoon and drill fittings in the rover's local frame, forward along −Z.
import * as THREE from "three";
import {cabinArt, both, ink, steel, white, gold, cyan, amber, red} from "vidgen/space-cabin";

function floats({box, part, rod}) {
  box(ink,[2.85,.49,4.1],[0,.29,0]);
  for (const s of both) {
    const x = s*1.56;
    part(gold,new THREE.CapsuleGeometry(.58,4.55,5,16),[x,.1,0],[Math.PI/2,0,0]);
    for (const z of [-1.96,-.8,.8,1.96]) {
      part(ink,new THREE.CylinderGeometry(.6,.6,.15,16),[x,.1,z],[Math.PI/2,0,0]);
    }
    box(steel,[.92,.15,4.47],[x,.67,0]);
    box(white,[.56,.05,4.27],[x,.76,0]);
    for (const z of [-1.99,0,1.99]) rod(ink,[x,.72,z],[x,1.03,z],.04);
    rod(white,[x,1.03,-1.99],[x,1.03,1.99],.046);
    box(s < 0 ? red : cyan,[.36,.09,.15],[x,.81,2.06]);
    rod(ink,[s*.68,.2,1.96],[s*.68,.2,2.66],.28);
    rod(steel,[s*.68,.2,2.51],[s*.68,.2,2.6],.31);
  }
}

function wakeTrail() {
  return new THREE.Mesh(new THREE.PlaneGeometry(13,13).rotateX(-Math.PI/2), new THREE.ShaderMaterial({
    transparent:true, depthWrite:false, uniforms:{time:{value:0}, speed:{value:0}},
    vertexShader:`
      #include <common>
      #include <logdepthbuf_pars_vertex>
      varying vec2 vUv;
      void main() {
        vUv=uv;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
        #include <logdepthbuf_vertex>
      }`,
    fragmentShader:`
      #include <logdepthbuf_pars_fragment>
      varying vec2 vUv;
      uniform float time, speed;
      void main() {
        #include <logdepthbuf_fragment>
        vec2 p = vec2(abs(vUv.x-.5),1.-vUv.y)*13.;
        float crest = p.x-1.59-.31*p.y;
        float froth = sin(7.*p.y-time*14.+sin(8.*p.x))+cos(9.*p.x-4.*p.y+time*5.);
        float foam = exp(-abs(crest+.16*froth)*4.)+.64*exp(-abs(p.x-.69)*2.);
        float alpha = (1.-smoothstep(0.,13.,p.y))*smoothstep(0.,1.,p.y)*min(1.,abs(speed)*.14);
        gl_FragColor=vec4(.78,1.,.96,alpha*foam*(.65+.23*froth));
      }`,
  }));
}

/** Attach the kit to a surface rover. Pass seconds for the wake and rotating cutter. */
export function createWaterKit(world) {
  const object = new THREE.Group(), kit = cabinArt();
  const trail = world.liquid && wakeTrail();
  if (trail) object.add(kit.build("Pontoons",floats),trail);
  const auger = world.oceanDepth && kit.build("Ice drill",({part,box,rod}) => {
    rod(steel,[0,-.47,0],[0,2.14,0],.25);
    for (let i=0; i<20; i++) box(gold,[1,.11,.17],[0,i*.083,0],[0,i*.52,.18]);
    rod(ink,[0,1.77,0],[0,2.5,0],.48);
    rod(amber,[0,2.14,0],[0,2.28,0],.5);
    part(cyan,new THREE.TorusGeometry(.69,.044,8,40),[0,.04,0],[Math.PI/2,0,0]);
  });
  if (auger) {
    auger.position.set(-2.31,0,1.25);
    object.add(auger, kit.build("Drill arm",({box}) => box(steel,[1.7,.24,.4],[-1.58,1.95,1.25])));
  }
  function update({seconds=0, speed=0, drilling}, floating) {
    object.visible = Boolean(floating || drilling);
    if (trail) {
      trail.position.set(0,.055,speed < 0 ? -5.88 : 5.88);
      trail.rotation.y = speed < 0 ? Math.PI : 0;
      trail.material.uniforms.time.value = seconds;
      trail.material.uniforms.speed.value = speed;
    }
    if (auger) auger.rotation.y = seconds*8;
  }
  function dispose() {
    kit.dispose();
    if (trail) {
      trail.material.dispose();
      trail.geometry.dispose();
    }
  }
  return {object, update, dispose};
}
