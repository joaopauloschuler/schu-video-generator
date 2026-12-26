import * as THREE from 'three';
import { rng } from 'vidgen/music-time';
import { titanTerrain, SIDE } from './titan-terrain.mjs';
import { PROXIMA_PAD, PROXIMA_STRIP, PROXIMA_SITES, proximaHeight, proximaLight } from './proxima-world.mjs';

const minerals = `
  vec2 uv = ground.xz + vec2(.7,-.4)*ground.y;
  vec4 shelf = texture2D(field,uv*.0026);
  vec4 chips = texture2D(field,uv*.021+.13*shelf.ra);
  vec4 sand = texture2D(field,uv*.17+.08*chips.rg);
  vec4 grit = texture2D(field,uv*1.8);
  float vein = abs(chips.r+.22*chips.b-.61);
  float salt = smoothstep(.71,1.02,shelf.r+.3*chips.g);
  float ash = smoothstep(.32,.81,shelf.g + .31*chips.a);
  vec3 stone = mix(vec3(.27,.118,.078),vec3(.063,.048,.075),ash);
  stone = mix(stone,vec3(.58,.326,.234),salt);
  float frost = smoothstep(.09,.93,ice+.17*(chips.g-.5));
  vec3 blue = mix(vec3(.019,.144,.324),vec3(.45,.79,.92),shelf.a+.12*chips.a);
  blue *= .31+.69*smoothstep(.0,.053,vein);
  stone = mix(stone,blue,frost);
  stone *= .04+.58*chips.b+.62*sand.g+.42*grit.b+.3*shelf.g;
  vec2 offset = ground.xz-fissure;
  float cut = abs(offset.y+.32*offset.x+53.*(shelf.r-.5)+14.*(chips.a-.5));
  float crack = exp(-cut*.16)*(1.-smoothstep(100.,217.,length(offset)));
  totalEmissiveRadiance += vec3(.034,.84,1.35)*crack;
  float pool = length(ground.xz-basin) + 93.*(shelf.r-.54) + 12.*chips.g;
  float heat = (1.-smoothstep(87.,154.,pool))*(1.-smoothstep(.0,.16,vein));
  totalEmissiveRadiance += vec3(1.52,.21,.025)*heat;
  float speckle = sin(ground.z*6.+t*2.+sand.g*2.)*.19;
  float brine = length((ground.xz-spring)*vec2(.89,1.12)) + 1.6*chips.g+.64*sand.b;
  float water = 1.-smoothstep(8.,9.5,brine);
  vec3 lagoon = mix(vec3(.003,.058,.098),vec3(.014,.79,.65),.32+speckle+.6*sand.a);
  totalEmissiveRadiance += water*lagoon + vec3(.96,.094,.43)*exp(-1.5*abs(brine-9.));
  diffuseColor.rgb = mix(stone,lagoon,water);
`;

function rockMaterial(uniforms) {
  const site = n => new THREE.Vector2(PROXIMA_SITES[n].x,-PROXIMA_SITES[n].y);
  const material = new THREE.MeshLambertMaterial();
  material.onBeforeCompile = shader => {
    Object.assign(shader.uniforms, uniforms, {
      fissure: { value: site(0) }, basin: { value: site(1) }, spring: { value: site(2) },
    });
    const shared = 'varying vec3 ground; varying float ice;';
    shader.vertexShader = shared + `
      attribute vec2 slope, coarse;
      attribute float frost;
      uniform vec2 observer;
    ` + shader.vertexShader.replace('#include <beginnormal_vertex>', 'vec3 objectNormal = normalize(vec3(slope.x,1.,slope.y));')
      .replace('#include <begin_vertex>', `
        vec2 r = abs(position.xz-observer)*coarse.y;
        vec3 transformed = position;
        transformed.y = mix(position.y,coarse.x,smoothstep(${SIDE/4+3}.,${SIDE/2-3}.,max(r.x,r.y)))-.02;
        ground = transformed;
        ice = frost;
      `);
    shader.fragmentShader = shared + `
      uniform sampler2D field;
      uniform vec2 fissure, basin, spring;
      uniform float t;
    ` + shader.fragmentShader.replace('#include <map_fragment>',minerals)
      .replace('#include <normal_fragment_maps>',`
        vec2 bump = (grit.bg-.5)*.43 + (sand.ra-.5)*.6 + (chips.rg-.5)*.65;
        normal = normalize(normal + mat3(viewMatrix)*vec3(bump.x,0.,bump.y));
      `);
  };
  return material;
}

function rubble(scene) {
  const random = rng(128);
  const stones = new THREE.InstancedMesh(new THREE.DodecahedronGeometry(1),
    new THREE.MeshLambertMaterial({ flatShading:true }),4200);
  const mesh = new THREE.Object3D(), tint = new THREE.Color();
  for (let i = 0; i < stones.count;) {
    const edge = i<2300;
    const x = (random()-.5)*(edge ? 485 : 1480) - 48;
    const y = (random()-.5)*(edge ? 409 : 3400);
    const { ice } = proximaLight(x,y);
    const size = .056 + random()**5*(edge ? .58 : 4.7);
    if ((Math.abs(x)<PROXIMA_STRIP.halfWidth+3 && Math.abs(y)<135) ||
      [PROXIMA_PAD,PROXIMA_SITES[2]].some(p => Math.hypot(x-p.x,y-p.y)<p.radius)) continue;
    mesh.rotation.set(random(),random()*6,random());
    mesh.scale.set(size,size*(.43+ice*.87),.74*size);
    mesh.position.set(x,proximaHeight(x,y)-.06*size,-y);
    mesh.updateMatrix();
    stones.setMatrixAt(i,mesh.matrix);
    stones.setColorAt(i++,tint.setHex(ice>.5 ? 0x84d7ff : random()>.5 ? 0x352c3e : 0x784442));
  }
  stones.castShadow = stones.receiveShadow = true;
  scene.add(stones);
}

function steam(scene, uniforms) {
  const basin = PROXIMA_SITES[1];
  const random = rng(626);
  const geo = new THREE.InstancedBufferGeometry().copy(new THREE.PlaneGeometry(1,1));
  geo.instanceCount = 93;
  const vents = [];
  for (let i=0;i<geo.instanceCount;i++) {
    const angle = i*2.4, r = random()*92;
    const x = basin.x + Math.cos(angle)*r, y = basin.y + Math.sin(angle)*r;
    vents.push(x,proximaHeight(x,y),-y,random());
  }
  geo.setAttribute('vent',new THREE.InstancedBufferAttribute(new Float32Array(vents),4));
  const cloud = new THREE.Mesh(geo,new THREE.ShaderMaterial({
    uniforms, transparent:true, depthWrite:false,
    vertexShader: `
      attribute vec4 vent;
      uniform float t;
      varying vec2 q;
      varying float age;
      void main() {
        age = fract(vent.w+t*.087);
        vec3 p = vent.xyz + vec3(27.,48.,11.)*age;
        vec4 pos = viewMatrix*vec4(p,1.);
        pos.xy += position.xy*(age+1.)*vec2(35.,57.);
        q = position.xy;
        gl_Position = projectionMatrix*pos;
      }`,
    fragmentShader: `
      uniform sampler2D field;
      varying vec2 q;
      varying float age;
      void main() {
        vec4 n = texture2D(field,q*.46+age*.2);
        float a = max(0.,.91-5.*dot(q,q))*sin(3.14*age)*n.g;
        gl_FragColor = vec4(1.,.68,.53,.47*a);
        #include <colorspace_fragment>
      }`,
  }));
  cloud.frustumCulled = false;
  scene.add(cloud);
  return f => { cloud.visible = Math.hypot(f.x-basin.x,f.y-basin.y)<980; };
}

/** Reuse Titan's nested grids, morphing the outer vertices into the coarser mesh. */
export function proximaLandscape(scene, uniforms) {
  const observer = new THREE.Vector2();
  const material = rockMaterial({ ...uniforms, observer: { value: observer } });
  const tiles = titanTerrain(proximaHeight,6).map(tile => {
    const geo = new THREE.BufferGeometry();
    const frost = new THREE.BufferAttribute(new Float32Array(tile.position.length/3),1);
    geo.setAttribute('frost',frost);
    for (const key of ['position','slope','coarse']) geo.setAttribute(key,new THREE.BufferAttribute(tile[key],key==='position'?3:2));
    geo.setIndex(new THREE.BufferAttribute(tile.indices,1));
    geo.setDrawRange(0,tile.count);
    const mesh = new THREE.Mesh(geo,material);
    mesh.receiveShadow = true;
    scene.add(mesh);
    return (f,child) => {
      const state = tile.update(f,child);
      if (state.shifted) {
        for (let i=0;i<frost.count;i++) frost.setX(i,proximaLight(tile.position[3*i],-tile.position[3*i+2]).ice);
        for (const attr of Object.values(geo.attributes)) attr.needsUpdate = true;
        geo.computeBoundingSphere();
      }
      if (state.cut) geo.index.needsUpdate = true;
      return state;
    };
  });
  rubble(scene);
  const plume = steam(scene,uniforms);
  return f => {
    observer.set(f.x,-f.y);
    let child;
    for (const tile of tiles) child = tile(f,child);
    plume(f);
  };
}
