import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { atmosphere, cloudDeck, runway, texture } from './airfield.mjs';
import { RUNWAY_Z } from './yard-glide.mjs';
import { bounds } from './yard-spatial.mjs';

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
    uniforms:{ fields:{value:fields()}, origin:{value:new THREE.Vector2()} },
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
        gl_FragColor = vec4(mix(color,vec3(.51,.64,.81),sqrt(haze)),1.);
        #include <colorspace_fragment>
      }`,
  });
  const geometry = new THREE.PlaneGeometry(28000,28000,224,224).rotateX(-Math.PI/2);
  const ground = new THREE.Mesh(geometry,material);
  ground.frustumCulled = false;
  return ground;
}

/** One stationary airstrip, cloud banks and a rolling landscape in a moving frame. */
export function airspace(scene) {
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
  let blueprint, box;
  const size = new THREE.Vector3(), heading = new THREE.Vector3(), q = new THREE.Quaternion();
  return {
    update(f,camera) {
      const [x,y,z] = f.position;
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
        shadow.position.y = .08-y;
        heading.set(0,0,1).applyQuaternion(q);
        shadow.rotation.y = Math.atan2(heading.x,heading.z);
        shadow.material.opacity = 1-THREE.MathUtils.smoothstep(y,1,38);
      }
    },
    dispose() {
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
