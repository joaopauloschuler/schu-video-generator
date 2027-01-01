import { rigEnvironment } from 'vidgen/space-craft';
import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { flightCamera } from './yard-camera.mjs';
import { createShip } from './yard-ship.mjs';
import { bounds } from './yard-spatial.mjs';
import { bankTexture } from './universe-cloud-weather.mjs';
import { HOME,portraitYaw } from './universe-bearing.mjs';
import { ORBIT } from './universe-ascent.mjs';

const {lerp,smoothstep,clamp}=THREE.MathUtils;

// Wind-sheared layers of the same relief-mapped billows as the Saturn skiff sees.
function cloudDeck(scene,sky) {
  const random=rng(914);
  const atlas=bankTexture();
  const clouds=new THREE.InstancedMesh(new THREE.PlaneGeometry(),new THREE.ShaderMaterial({
    transparent:true,depthWrite:false,uniforms:{...sky.uniforms,atlas:{value:atlas}},
    vertexShader:`
      varying vec2 tex;
      varying float opacity;
      uniform float t;
      void main() {
        vec3 center=instanceMatrix[3].xyz;
        center.x+=sin(center.y+t*.041)*27.;
        vec4 eye=modelViewMatrix*vec4(center,1.);
        eye.xy+=mat2(instanceMatrix)*position.xy;
        opacity=smoothstep(20.,117.,-eye.z)*(1.-smoothstep(670.,1500.,-eye.z));
        tex=uv;
        gl_Position=projectionMatrix*eye;
      }`,
    fragmentShader:`
      varying vec2 tex;
      varying float opacity;
      uniform sampler2D atlas;
      uniform float day,noon,storm;
      uniform vec3 haze;
      void main() {
        vec4 f=texture2D(atlas,tex);
        vec3 shadow=mix(vec3(.058,.047,.118),haze,.21);
        vec3 sun=mix(vec3(1.22,.52,.26),vec3(.96,.97,1.),noon);
        vec3 light=mix(shadow,sun,f.r)+f.g*vec3(.45,.29,.15)+f.b*.04;
        gl_FragColor=vec4(light*(.13+.87*day)*(.94-.42*storm),f.a*opacity*.73);
        #include <colorspace_fragment>
      }`,
  }),128);
  const instance=new THREE.Object3D();
  for (let i=0;i<clouds.count;i++) {
    const a=i*2.4,r=i<12?random()*84:150+random()*870;
    instance.position.set(r*Math.sin(a),313+random()*262,r*Math.cos(a));
    instance.scale.set(185+random()*246,73+random()*124,1);
    instance.rotation.z=(random()-.5)*.57;
    instance.updateMatrix();
    clouds.setMatrixAt(i,instance.matrix);
  }
  clouds.frustumCulled=false;
  scene.add(clouds);
  return {clouds,atlas};
}

function liftingField() {
  const ring=new THREE.Mesh(new THREE.TorusGeometry(1,.022,6,64),new THREE.MeshBasicMaterial({
    color:0x70fff2,blending:THREE.AdditiveBlending,transparent:true,depthWrite:false,
  }));
  ring.rotation.x=Math.PI/2;
  const pulses=[ring,ring.clone(),ring.clone()];
  for (const pulse of pulses.slice(1)) pulse.material=ring.material.clone();
  return {pulses,update(c,t,center,radius) {
    const field=c.readings?.contra;
    const intensity=field?.intakeKW?field.heatDrawKW/field.intakeKW:0;
    pulses.forEach((pulse,i)=>{
      const p=(t*1.5+i/3)%1;
      pulse.material.color.setHex(intensity>.015?0x70fff2:0xffb765);
      pulse.material.opacity=Math.min(.58,intensity*1.6+Math.abs(c.tow??0)*.023)*(1-p);
      pulse.scale.setScalar(radius*(.46+.53*p));
      pulse.position.copy(center);
      pulse.position.y-=radius*(.17+p*.69);
    });
  },dispose() {
    for (const pulse of pulses) pulse.material.dispose();
    ring.geometry.dispose();
  }};
}

/** Keep the craft sharp while dissolving just the scenery through the cloud deck.
 * Its camera stays in metres at the grid origin, like the Universe exterior pass. */
export function ascentView(app,city) {
  const {canvas}=app.view;
  const {camera}=city;
  // Copying the flight camera back to the city must keep its sky dome in range.
  const eye=camera.clone(false),frame=flightCamera(eye);
  const layers=ascentLayers(app,city,eye),glow=liftingField();
  const {near}=layers;
  near.add(...glow.pulses);
  let ship,blueprint;
  const center=new THREE.Vector3(),extent=new THREE.Vector3(),direction=new THREE.Vector3();
  const q=new THREE.Quaternion(),attitude=new THREE.Quaternion(),rotation=new THREE.Euler();
  function aim(c) {
    const f=c.loan??app.v.flight;
    if (blueprint!==f.blueprint) {
      ship?.dispose();
      blueprint=f.blueprint;
      ship=createShip(blueprint);
      near.add(ship.object);
      const box=bounds(blueprint);
      box.getCenter(center);
      box.getSize(extent);
    }
    const width=canvas.clientWidth,height=canvas.clientHeight;
    const space=smoothstep(c.y,670,ORBIT);
    const climb=smoothstep(c.y,40,260);
    const look=clamp(c.pitch+.31+.98*climb,.085,1.48);
    const bearing=c.yaw+c.orbit+.57-.34*climb;
    const pitch=clamp(c.vy*.009,-.21,1.21);
    attitude.setFromEuler(rotation.set(pitch,c.yaw,c.bank,'YXZ')).slerp(q.fromArray(f.quaternion),space);
    const display={...f,position:[0,c.y,0],quaternion:attitude.toArray(),readings:c.readings,
      environment:c.y>135?'orbit':'air'};
    ship.update(display);
    ship.object.position.setScalar(0);
    // Interpolate the view in body space, including the game's portrait framing.
    direction.set(Math.sin(bearing)*Math.cos(look),Math.sin(look),Math.cos(bearing)*Math.cos(look))
      .applyQuaternion(q.copy(attitude).invert()).multiplyScalar(c.zoom*1.37);
    const home=HOME.clone().applyAxisAngle(THREE.Object3D.DEFAULT_UP,portraitYaw(width/height));
    direction.lerp(home.multiplyScalar(width<710?.97:.94),space);
    if (direction.length()<.91) direction.setLength(.91);
    frame(display,'orbit',width,height,{orbit:direction,top:height*.19,bottom:height*.21,right:width*space*(width<710?.02:.1)});
    const middle=center.clone().applyQuaternion(attitude);
    glow.update(c,f.elapsed,middle,extent.length()*.48);
    camera.copy(eye,false);
    // Fit oversize blueprints on the hangar's circular lift.
    const fit=lerp(Math.min(1,12.4/extent.length()),1,smoothstep(c.y,17,70));
    camera.position.sub(middle).multiplyScalar(fit);
    camera.position.x+=c.x;
    camera.position.y+=c.y+(.5*extent.y+.36)*fit;
    camera.position.z+=c.z;
    camera.near=.25;
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
  }
  return {aim,draw:layers.draw,dispose() {
    ship?.dispose();
    layers.dispose();
    glow.dispose();
  }};
}

/** City and cloud deck give way to the orbital sky behind a shared foreground pass. */
export function ascentLayers(app,city,eye,view) {
  const {renderer,canvas}=app.view;
  const {camera,scene,sky}=city;
  const near=new THREE.Scene(),sun=new THREE.DirectionalLight(0xffc183,4.4);
  sun.position.set(-.75,1,-.14);
  const rim=new THREE.DirectionalLight(0x91dfff,2.6);
  rim.position.set(.74,.47,1);
  near.add(sun,rim,new THREE.HemisphereLight(0xc5e1ff,0x7289b6,1.43));
  const lighting=rigEnvironment(renderer,near);
  const {clouds,atlas}=cloudDeck(scene,sky);
  const film=new THREE.Mesh(new THREE.PlaneGeometry(2,2),new THREE.MeshBasicMaterial({
    transparent:true,depthTest:false,depthWrite:false,
  }));
  const flat=new THREE.OrthographicCamera(-1,1,1,-1,0,2);
  flat.position.z=1;
  let target;
  function draw(c) {
    clouds.visible=c.y>54;
    const blend=smoothstep(c.y,429,1020);
    const clear=renderer.autoClear;
    try {
      if (blend>0) {
        app.view.sky.draw(app.v,eye,false,false,smoothstep(c.y,620,ORBIT),view);
        if (blend<1) {
          const ratio=Math.min(1,1120/canvas.width);
          const w=Math.round(canvas.width*ratio),h=Math.round(canvas.height*ratio);
          if (!target) {
            target=new THREE.WebGLRenderTarget(w,h,{colorSpace:THREE.SRGBColorSpace});
            film.material.map=target.texture;
          }
          target.setSize(w,h);
          renderer.setRenderTarget(target);
        }
      }
      if (blend<1) {
        scene.fog.density=lerp(scene.fog.density,.00088,smoothstep(c.y,65,315));
        renderer.render(scene,camera);
      }
      renderer.autoClear=false;
      if (blend>0 && blend<1) {
        renderer.setRenderTarget(null);
        film.material.opacity=1-blend;
        renderer.render(film,flat);
      }
      renderer.clearDepth();
      sun.intensity=3.25+1.3*sky.uniforms.day.value;
      renderer.render(near,eye);
    } finally {
      renderer.setRenderTarget(null);
      renderer.autoClear=clear;
    }
  }
  return {near,draw,dispose() {
    lighting?.dispose();
    clouds.removeFromParent();
    clouds.dispose();
    clouds.geometry.dispose();
    clouds.material.dispose();
    atlas.dispose();
    film.material.dispose();
    film.geometry.dispose();
    target?.dispose();
  }};
}
