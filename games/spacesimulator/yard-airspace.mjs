import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { noiseTile } from 'vidgen/space-clouds';
import { atmosphere, cloudDeck, runway, texture } from './airfield.mjs';
import { RUNWAY_Z } from './yard-glide.mjs';
import { bounds } from './yard-spatial.mjs';
import { surfaceHeight } from './yard-launch.mjs';
import { launchpad } from '../../src/vidgen/data/web/modules/planet-airfield.js';

// Surface markings stay in geographical coordinates as the aircraft crosses tiles.
function fields() {
  const random = rng(967);
  const map = texture(768,768,ctx => {
    ctx.fillStyle = '#475345';
    ctx.fillRect(0,0,768,768);
    const tones = ['#605d42','#6f7441','#938961','#817352','#67754b','#656944','#506351','#516246'];
    for (let x=0;x<768;x+=48) {
      for (let y=0;y<768;) {
        const h = Math.min(768-y,20+Math.floor(random()*88));
        ctx.fillStyle = tones[Math.floor(random()*tones.length)];
        ctx.fillRect(x+1,y+1,47,h-1);
        ctx.fillStyle = '#ffffff0c';
        for (let i=0;i<47;i+=3) ctx.fillRect(x+i,y,1,h);
        y += h;
      }
    }
    for (let i=0;i<2;i++) {
      ctx.fillStyle = '#a5a18d';
      ctx.fillRect(0,144,768,1.2);
      ctx.fillRect(0,624,768,1.2);
      ctx.translate(768,0);
      ctx.rotate(Math.PI/2);
    }
    for (let i=0;i<660;i++) {
      ctx.fillStyle = random()<.45 ? '#c2b796' : '#394549';
      ctx.fillRect(random()*768,random()*768,1+random()*4,2);
    }
  });
  map.wrapS = map.wrapT = THREE.RepeatWrapping;
  return map;
}

// Heights taper to the flat landing plane near the player. The outer folds
// give depth to the horizon without placing obstacles across the flight path.
function mountains() {
  const material = new THREE.ShaderMaterial({
    uniforms:{ fields:{value:fields()}, origin:{value:new THREE.Vector2()}, opacity:{value:1} },
    vertexShader:`
      varying vec3 ground;
      uniform vec2 origin;
      float noise(vec2 p) {
        vec2 q = floor(p), f = smoothstep(0.,1.,fract(p));
        vec4 n = vec4(dot(q,vec2(17.,59.)))+vec4(0.,17.,59.,76.);
        vec4 r = fract(sin(n)*43758.54);
        return mix(mix(r.x,r.y,f.x),mix(r.z,r.w,f.x),f.y);
      }
      void main() {
        vec3 p = position;
        vec2 world = p.xz+origin;
        float hills = noise(world/2300.) + .51*noise(world/810.) + .17*noise(world/260.);
        float rise = smoothstep(900.,5200.,length(p.xz))*smoothstep(240.,2400.,abs(world.x));
        p.y += 2100.*rise*max(0.,hills-.34);
        ground = vec3(world.x,p.y,world.y);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(p,1.);
      }`,
    fragmentShader:`
      varying vec3 ground;
      uniform sampler2D fields;
      uniform float opacity;
      void main() {
        vec3 normal = normalize(cross(dFdx(ground),dFdy(ground)));
        vec2 p = ground.xz;
        vec3 surface = texture2D(fields,p/3200.+.5).rgb;
        surface *= .68+texture2D(fields,.004*p).rgb*2.;
        float river = abs(p.x-1030.-175.*sin(p.y*.0021)-110.*cos(p.y*.004));
        surface = mix(vec3(.045,.172,.21),surface,smoothstep(40.,48.,river));
        float light = max(dot(normal,normalize(vec3(-.67,.48,-.54))),0.);
        vec3 rock = mix(vec3(.055,.085,.093),vec3(.21,.16,.156),smoothstep(230.,960.,ground.y));
        rock = mix(rock,vec3(.87,.85,.82),smoothstep(1350.,1640.,ground.y+normal.y*270.));
        vec3 color = mix(surface,rock,smoothstep(40.,280.,ground.y))*(.52+1.13*light);
        float haze = smoothstep(0.,1.,gl_FragCoord.z/gl_FragCoord.w/12400.);
        gl_FragColor = vec4(mix(color,vec3(.51,.64,.81),sqrt(haze)),opacity);
        #include <colorspace_fragment>
      }`,
  });
  const geometry = new THREE.PlaneGeometry(28000,28000,224,224).rotateX(-Math.PI/2);
  const ground = new THREE.Mesh(geometry,material);
  ground.frustumCulled = false;
  return ground;
}

// Resolve weather much finer than a whole-planet texture at the top of the climb.
export function oceanClouds(dome) {
  const { data,size } = noiseTile();
  const map = new THREE.DataTexture(data,size,size);
  map.wrapS = map.wrapT = THREE.RepeatWrapping;
  map.magFilter = THREE.LinearFilter;
  map.minFilter = THREE.LinearMipmapLinearFilter;
  map.generateMipmaps = map.needsUpdate = true;
  const uniforms = { weather:{value:map}, ratio:{value:1}, track:{value:new THREE.Vector2()} };
  const layer = new THREE.Mesh(dome.geometry,new THREE.ShaderMaterial({
    uniforms, side:THREE.BackSide, transparent:true, depthWrite:false,
    vertexShader:`
      varying vec3 bearing;
      void main() {
        bearing = position;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
      }`,
    fragmentShader:`
      varying vec3 bearing;
      uniform float ratio;
      uniform vec2 track;
      uniform sampler2D weather;
      void main() {
        vec3 ray = normalize(bearing);
        float hit = ratio*ratio - dot(ray.xz,ray.xz);
        if (ray.y>=0. || hit<=0.) discard;
        float slope = sqrt(hit);
        vec2 p = track + ray.xz*(-ray.y-slope)/ratio;
        // Spiral fronts, wisps and broken cumulus projected on the sphere.
        vec2 offset = p-vec2(-.054,-.043);
        float turn = 4.4*exp(-27.*length(offset));
        vec2 q = mat2(cos(turn),sin(turn),-sin(turn),cos(turn))*offset;
        vec4 weatherMap = texture2D(weather,q*3.+.32);
        vec2 wind = q*vec2(5.,10.)+.16*weatherMap.ra;
        vec4 bank = texture2D(weather,wind);
        vec4 cells = texture2D(weather,wind*4.+.14*bank.ra);
        vec4 fine = texture2D(weather,q*137.+cells.ra*.12);
        float cloud = dot(vec4(weatherMap.r,bank.a,cells.r,fine.g),vec4(.34,.36,.2,.1));
        float cover = smoothstep(.43,.66,cloud+.085*(fine.b-.5));
        vec3 light = mix(vec3(.25,.42,.65),vec3(1.,.98,.95),smoothstep(.38,.68,cloud+.07*fine.r));
        float haze = smoothstep(.0,.24,slope);
        gl_FragColor = vec4(mix(vec3(.018,.14,.35),light,cover),(.23+.72*cover)*haze);
        #include <colorspace_fragment>
      }`,
  }));
  layer.renderOrder = -3;
  dome.add(layer);
  layer.material.addEventListener('dispose',() => map.dispose());
  return (ratio,x,z) => {
    uniforms.ratio.value = ratio;
    uniforms.track.value.set(x/6371000,z/6371000);
  };
}

/** One stationary airstrip, cloud banks and a rolling landscape in a moving frame. */
export function airspace(scene, space) {
  const field = runway({terrain:false}), land = mountains(), sky = atmosphere();
  const layer = new THREE.Group(), clouds = cloudDeck(layer);
  sky.scale.setScalar(12);
  layer.scale.set(4,3,4);
  const shade = texture(96,96,ctx => {
    const ring = ctx.createRadialGradient(48,48,5,48,48,48);
    ring.addColorStop(0,'#091224c4');
    ring.addColorStop(1,'#09122400');
    ctx.fillStyle = ring;
    ctx.fillRect(0,0,96,96);
  });
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(1,1).rotateX(-Math.PI/2),
    new THREE.MeshBasicMaterial({map:shade,transparent:true,depthWrite:false}));
  scene.add(land,field,layer,sky,shadow);
  scene.fog = new THREE.Fog(0xbdcee4,600,10000);
  let blueprint, box, horizon, pad;
  const size = new THREE.Vector3(), heading = new THREE.Vector3(), q = new THREE.Quaternion();
  return {
    update(f,camera) {
      const [x,y,z] = f.position;
      const high = !!f.altitudeGravity && y>12000;
      land.visible = field.visible = !high;
      land.material.transparent = !!f.altitudeGravity && y>6000;
      land.material.uniforms.opacity.value = 1-THREE.MathUtils.smoothstep(y,6000,12000);
      sky.material.uniforms.air.value = high ? 1-THREE.MathUtils.smoothstep(y,12000,58000) : 1;
      sky.visible = sky.material.uniforms.air.value>0;
      if (high) horizon ??= space();
      if (horizon) {
        horizon.earth.object.visible = horizon.sky.visible = high;
        if (high) horizon.update(f,camera);
      }
      if (f.site && !pad) field.add(pad = launchpad());
      if (pad) pad.visible = !!f.site;
      field.position.set(-x,-y,RUNWAY_Z-z);
      const dx = Math.round(x/125)*125, dz = Math.round(z/125)*125;
      land.material.uniforms.origin.value.set(dx,dz);
      land.position.set(dx-x,-y-.13,dz-z);
      sky.position.copy(camera.position);
      layer.position.y = 460-y*.64;
      clouds({altitude:y, distance:-z, crossTrack:x});
      shadow.visible = y<38;
      if (shadow.visible) {
        if (blueprint!==f.blueprint) {
          blueprint = f.blueprint;
          box = bounds(blueprint);
          box.getSize(size);
          shadow.scale.set(size.x*1.3,1,size.z*1.3);
        }
        box.getCenter(shadow.position).applyQuaternion(q.fromArray(f.quaternion));
        shadow.position.y = .08-y+(pad?.visible ? surfaceHeight(x,z) : 0);
        heading.set(0,0,1).applyQuaternion(q);
        shadow.rotation.y = Math.atan2(heading.x,heading.z);
        shadow.material.opacity = 1-THREE.MathUtils.smoothstep(y,1,38);
      }
    },
    dispose() {
      horizon?.dispose();
      land.material.uniforms.fields.value.dispose();
      // Map textures belong to this airfield. Three shares sprite geometry.
      for (const object of [land,field,layer,sky,shadow]) object.traverse(node => {
        if (!node.isSprite) node.geometry?.dispose();
        if (node.isInstancedMesh) node.dispose();
        node.material?.map?.dispose();
        node.material?.dispose();
      });
    },
  };
}
