import * as THREE from 'three';
import { spaceSky } from 'vidgen/space-sky';
import { star } from 'vidgen/space-light';
import { destination } from '../../src/vidgen/data/web/modules/planet-worlds.js';
import { PRESETS, planet } from 'vidgen/space-bodies';
import { rng } from 'vidgen/music-time';
import { bearings, crossing } from './universe-bearing.mjs';
import { ICE_BELT,solarWorks } from './universe-heavens.mjs';
import { stellarReport } from './universe-stellar.mjs';
import { orbitalCity } from './universe-city-orbit.mjs';
import { meridian } from './universe-ring.mjs';
import { GREEN } from './universe-genesis.mjs';

const saturn = {
  contrast:1, turbulence:.73, bands:21, storms:6,
  palette:{
    zones:[0xf6cc8f,0xffe6bc,0xe8c999], belts:[0xc68650,0xab6947,0xd59457],
    pole:0x867a70, spot:0xeecaa7, oval:0xffead1,
  },
  air:{like:'giant',height:.004,glow:[.003,.006,.015]},
  rings:{gaps:17,opacity:.86,color:0xffdfbb,dust:.16},
};

/** Use the standard globe materials with the catalogue seed for bodies without a preset. */
export function orbitalBody(key) {
  if (Object.hasOwn(PRESETS,key)) return key;
  const {kind,seed,rings,liquid} = destination(key);
  const surface = liquid ? {type:'ocean',lights:0,palette:kind==='violet'?'verdant':'earth'} :
    kind==='basalt' ? {type:'rocky'} : kind==='ochre' ? {type:'desert',palette:'ochre'} :
    {type:'icy',palette:key==='enceladus'?'snow':'glacier'};
  return {...surface,seed:seed%1e9,rings:rings ?? null};
}

export function globe(renderer,key,green,belt=false) {
  const common = { quality:'fast', size:256 };
  if (belt) common.rings=ICE_BELT;
  const body = green
    ? planet(renderer,{...common,type:'ocean',seed:key==='proxima'?424:672,clouds:.56,lights:0,
      land:.48,ice:.74,wet:.54,air:{like:'earth',height:.009,density:1.6}})
    : key==='proxima'
    ? planet(renderer,{ ...common,type:'ocean',seed:424,palette:'rust',clouds:.42,lights:0,
      ice:1.2,land:.54,wet:.22,air:{like:'earth',height:.005,density:1.65} })
    : planet(renderer,orbitalBody(key),key==='saturn' ? {...common,...saturn} : common);
  body.green=green;
  body.fill.color.setRGB(.023,.046,.10);
  body.belt=belt;
  if (key==='saturn' && body.rings && !belt) {
    // Cool outer ice, amber B ring, slate inner dust. The gas giant and
    // both halves of the rings sample the same optical-depth profile.
    const { data,width } = body.rings.texture.image;
    for (let i=0;i<width;i++) {
      const x = (i+.5)/width, bands = .92+.065*Math.cos(81*x)+.09*Math.cos(426*x);
      const ice = THREE.MathUtils.smoothstep(x,.62,.74);
      const tint = [bands-.22*ice,bands-.08*ice,bands+.22*ice];
      for (let j=0;j<3;j++) data[4*i+j] = Math.min(255,data[4*i+j]*tint[j]);
      if (x>.908 && x<.918) data[4*i+3] = 0;
    }
    body.rings.texture.needsUpdate = true;
  }
  return body;
}

function lightSource(renderer,kind) {
  const red = kind==='proxima' || kind==='ember';
  const source = kind==='ember' ? star(renderer,{
    temperature:3120,seed:761,quality:'fast',light:2.8,saturation:2.32,granulation:2.35,
    cells:10,spots:9,spotSize:1.6,faculae:1.8,limb:1.14,corona:1.8,streamers:2.6,
    prominences:8,reach:3,glare:0,spin:210,tilt:26,
  }) : star(renderer,red ? 'red-dwarf' : 'sun',{
    quality:'fast', glare:0, light:red ? 1.7 : 3.7, temperature:red ? 2850 : 5400,
    corona:red ? 1.3 : 2.5, reach:4, spin:96,
  });
  const halo = new THREE.Sprite(new THREE.SpriteMaterial({
    map:flare(),blending:THREE.AdditiveBlending,transparent:true,depthWrite:false,
    color:red ? 0xff5533 : 0xffb368,
  }));
  halo.scale.setScalar(kind==='ember' ? 5.6 : red ? 10 : 38);
  if (kind==='ember') halo.material.opacity=.4;
  halo.renderOrder = -3;
  source.object.add(halo);
  return source;
}

export function flare() {
  const canvas = document.createElement('canvas');
  canvas.width=canvas.height=512;
  const g = canvas.getContext('2d');
  g.translate(256,256);
  const gradient = g.createRadialGradient(0,0,0,0,0,256);
  for (const [r,a] of [[0,1],[.04,.95],[.09,.50],[.2,.21],[.4,.076],[1,0]]) {
    gradient.addColorStop(r,'rgba(255,255,255,'+a+')');
  }
  g.fillStyle = gradient;
  g.fillRect(-256,-256,512,512);
  g.scale(1,.036);
  g.fillRect(-256,-256,512,512);
  return new THREE.CanvasTexture(canvas);
}

// Nearby ice motes reveal the velocity of even a coasting ship. Wrap a sparse
// volume around the floating origin and fade out before crossing its faces.
function iceField() {
  const random = rng(709), points = [], colors = [];
  for (let i=0;i<2300;i++) {
    const x = random(), y = random(), z = random();
    points.push(x,y,z, x,y,z);
    const c = .12+random()**4*.8;
    colors.push(c*.61,c*.82,c,0,0,0);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.Float32BufferAttribute(points,3));
  geometry.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));
  const drift = new THREE.Vector3(), offset = new THREE.Vector3();
  const material = new THREE.ShaderMaterial({
    uniforms:{drift:{value:drift},offset:{value:offset},gain:{value:1}},
    blending:THREE.AdditiveBlending,depthWrite:false,transparent:true,vertexColors:true,
    vertexShader:`
      uniform vec3 offset,drift;
      uniform float gain;
      varying vec3 light;
      void main() {
        vec3 p = fract(position-offset)-.5;
        float visibility = (1.-smoothstep(.32,.5,length(p))) * smoothstep(.035,.13,length(p));
        light = color*visibility*gain;
        if (gl_VertexID % 2 == 1) p += drift;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(220.*p,1.);
      }`,
    fragmentShader:`
      varying vec3 light;
      void main() { gl_FragColor = vec4(light,1.); }`,
  });
  const object = new THREE.LineSegments(geometry,material);
  object.frustumCulled = false;
  return { object, update(f,stream) {
    offset.fromArray(f.position).divideScalar(220);
    offset.z -= f.elapsed*(stream ? .46 : .005);
    offset.set(offset.x%1,offset.y%1,offset.z%1);
    drift.fromArray(f.velocity).multiplyScalar(-.00013).clampLength(0,.023);
    drift.z += .0015+.061*stream;
    material.uniforms.gain.value = .65+.49*stream;
  } };
}

/** Independent celestial pass. A local (cabin) camera inherits ship attitude
 * just for this pass. Geometry in the near scene shares one clean depth buffer. */
export function createSky(renderer) {
  const scene = new THREE.Scene(), eye = new THREE.PerspectiveCamera();
  const stars = spaceSky(renderer,{seed:157,look:'rich',size:256,limit:7.5,brightness:.76,
    center:[-1.65,-.58,-1],pole:[-.44,1,.13],milkyWay:.82});
  const ice = iceField();
  const city = orbitalCity(scene,flare);
  scene.add(stars.object,ice.object);
  const worlds = new Map(), lights = new Map(), attitude = new THREE.Quaternion();
  const right = new THREE.Vector3(), up = new THREE.Vector3(), north = new THREE.Vector3();
  const sun = new THREE.Vector3(), toward = new THREE.Vector3();
  const dockSun = new THREE.Vector3(.24,.11,-1).normalize();
  const berth={
    planet:new THREE.Vector3(.11,-.91,-1).normalize(), angularSize:.65,
    sun:new THREE.Vector3(-.58,.05,-1).normalize(),
    companion:new THREE.Vector3(-.44,.13,-1).normalize(),
  };
  let orbit, aspect, ring, contract, stellar, collectors;
  function shine(key,dir,radius,time) {
    if (!lights.has(key)) {
      const source = lightSource(renderer,key);
      lights.set(key,source);
      scene.add(source.object);
    }
    const source = lights.get(key);
    source.object.visible = true;
    source.object.position.copy(dir).multiplyScalar(36000);
    source.object.scale.setScalar(36000*radius);
    source.update(time);
  }
  function draw(v,camera,local=false,approach=false,rise=1,view) {
    const f = v.flight, {here,scale,shift,stream} = crossing(v);
    if (aspect!==camera.aspect) {
      aspect=camera.aspect;
      orbit=bearings(aspect);
    }
    const elevator=view==='elevator',paths=elevator?berth:orbit;
    eye.copy(camera,false);
    camera.getWorldQuaternion(eye.quaternion);
    if (local) eye.quaternion.premultiply(attitude.fromArray(f.quaternion));
    eye.position.setScalar(0);
    eye.near=.3; eye.far=90000; eye.updateProjectionMatrix();
    const time = f.elapsed;
    const red = here==='proxima';
    for (const light of lights.values()) light.object.visible=false;
    if (ring) ring.frame.visible=false;
    if (collectors) collectors.object.visible=false;
    ice.update(f,stream);
    if (here==='ember') {
      for (const world of worlds.values()) world.object.visible=false;
      city(null);
      if (scale>.001) {
        eye.near=4;
        eye.updateProjectionMatrix();
        const size=(approach?.32:.209)*scale;
        const direction=approach ? dockSun : paths.ember;
        shine('ember',direction,size,time);
        ring ??= meridian(scene,flare);
        ring.frame.visible=true;
        ring.draw(direction,1.83*size,time,v.contact.gate);
      }
      renderer.render(scene,eye);
      return;
    }
    const solar = here==='saturn' ? .0085 : .015;
    if (scale>.001) {
      shine(red ? here : 'sol',paths.sun,(red ? .044 : solar)*scale,time);
      if (here==='proxima') shine('sol',paths.companion,.012*scale,time);
    }
    const colony=v.genesis.colonies[here], green=colony?.progress===GREEN;
    const signature=colony?.stellar?.length?here+v.genesis.month+JSON.stringify(colony.stellar):null;
    if (signature!==contract) {
      contract=signature;
      stellar=signature?stellarReport(colony,v.genesis.month):null;
      collectors?.dispose();
      collectors=solarWorks(scene,stellar?.swarm);
    }
    collectors?.update(paths.sun,(red?.044:solar)*scale,time);
    const belt=!!stellar?.ring?.online;
    if (worlds.get(here)?.green!==green || worlds.get(here)?.belt!==belt) {
      const prior=worlds.get(here);
      if (prior) { scene.remove(prior.object); prior.dispose(); }
      const world = globe(renderer,here,green,belt);
      worlds.set(here,world);
      scene.add(world.object);
    }
    const world = worlds.get(here);
    for (const other of worlds.values()) other.object.visible = other===world && scale>.001;
    toward.copy(paths.planet).negate();
    right.set(toward.z,0,-toward.x).normalize();
    up.crossVectors(toward,right);
    north.copy(up).addScaledVector(right,-.32).addScaledVector(toward,.36).normalize();
    world.object.quaternion.setFromUnitVectors(THREE.Object3D.DEFAULT_UP,north);
    world.object.position.copy(paths.planet).addScaledVector(right,shift*.38).setLength(12500);
    const angular=paths.angularSize*Math.max(.001,scale)*(here==='mars' && !elevator ? 1.2 : 1);
    world.object.scale.setScalar(12500*THREE.MathUtils.lerp(.82,angular,rise));
    const spin=.0032*time-f.position[2]/6000000;
    world.spinner.rotation.y = 1.45+(colony?.26*Math.sin(spin/.26):spin);
    const site=city(colony,world,right,up,toward,time,v.genesis,here,!view && rise>.27,stellar);
    if (!elevator && rise<1 && site) {
      // Keep the real surface beacon in frame while pulling back to orbital scale.
      const toSite=site.getWorldPosition(sun).normalize();
      const rotate=new THREE.Matrix4().lookAt(eye.position,toSite,up);
      const close=new THREE.Quaternion().setFromRotationMatrix(rotate);
      close.multiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(-.14,.15,0)));
      eye.quaternion.slerp(close,1-rise);
    }
    sun.copy(right).negate().addScaledVector(up,.49).addScaledVector(toward,.34);
    world.setSun(sun,{color:red ? [1,.53,.36] : [1,.94,.86],intensity:red ? 2.75 : 2.24});
    world.fill.direction.copy(right);
    renderer.render(scene,eye);
  }
  return { draw, scene, worlds, stars };
}
