// vidgen/planet-engine · Use a WebGLRenderer with logarithmicDepthBuffer.
// Position a perspective camera and any vehicles in body-fixed metres.
//   const mars = createMars(renderer, {sun: sunAt(up)});
//   scene.add(mars.object);
//   camera.position.copy(surfacePoint(up, 2));
//   mars.update(camera, {settle: true}); // after aiming the camera, before render
import * as THREE from "three";
import {rng, clamp, mix, smoothstep} from "vidgen/music-time";
import {air, AIR_GLSL, DISPLAY_GLSL} from "vidgen/space-air";
import {rockGeometry, rockRadius} from "vidgen/space-phenomena";
import {spaceSky} from "vidgen/space-sky";
import {MARS, headingVector} from "vidgen/planet-surface";
import {createTerrain} from "./planet-tiles.js";
import {solarState} from "./planet-environment.js";
import {createParticles} from "./planet-particles.js";

export const VERSION = 1;

/** Body-fixed position over a unit direction, clearance in metres. A numeric third argument selects a Mars seed. */
export function surfacePoint(up, clearance = 0, world = MARS) {
  if (typeof world === "number") world = MARS.withSeed(world);
  return new THREE.Vector3(...up).multiplyScalar(world.radius + world.height(up) + clearance);
}

/** Fixed direction to the sun, given a site's local elevation and compass bearing in degrees. */
export function sunAt(up, elevation = 28, bearing = 310) {
  const a = elevation*Math.PI/180;
  return new THREE.Vector3(...headingVector(up, bearing)).multiplyScalar(Math.cos(a))
    .addScaledVector(new THREE.Vector3(...up), Math.sin(a));
}

// A seamless mipmapped grain, its two slopes and a mask for basalt chips.
function regolith(seed) {
  const random = rng(seed), size = 512;
  const height = new Float32Array(size*size), chips = new Float32Array(size*size);
  const index = (x,y) => (x & (size-1)) + (y & (size-1))*size;
  for (let step = 64; step >= 1; step /= 2) {
    const n = size/step, field = Float32Array.from({length: n*n}, () => random()-.5);
    const read = (x,y) => field[(x%n) + n*(y%n)];
    for (let y = 0; y < size; y++) {
      const j = Math.floor(y/step), v = smoothstep(0, 1, y/step-j);
      for (let x = 0; x < size; x++) {
        const i = Math.floor(x/step), u = smoothstep(0, 1, x/step-i);
        height[y*size+x] += mix(mix(read(i,j), read(i+1,j), u), mix(read(i,j+1), read(i+1,j+1), u), v);
      }
    }
  }
  for (let i = 0; i < 3400; i++) {
    const x = Math.floor(random()*size), y = Math.floor(random()*size);
    const radius = 1 + 9*random()**6, aspect = 1 + random(), slope = random()-.5;
    const extent = Math.ceil(radius*1.5);
    for (let v = -extent; v <= extent; v++) for (let u = -extent; u <= extent; u++) {
      const k = index(x+u, y+v);
      const d = Math.hypot(u + slope*v, v*aspect)/radius;
      const chip = smoothstep(1, .7, d + height[k]*.1);
      height[k] += chip*(1.8 - d) - .55*smoothstep(1.35, 1, d);
      chips[k] = Math.max(chips[k], chip);
    }
  }
  const pixels = new Uint8Array(size*size*4);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const i = index(x,y);
    pixels[4*i] = 255*clamp(.5 + .24*height[i]);
    pixels[4*i+1] = 255*clamp(.5 + .28*(height[index(x-1,y)]-height[index(x+1,y)]));
    pixels[4*i+2] = 255*clamp(.5 + .28*(height[index(x,y-1)]-height[index(x,y+1)]));
    pixels[4*i+3] = 255*chips[i];
  }
  const texture = new THREE.DataTexture(pixels, size, size);
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.minFilter = THREE.LinearMipmapLinearFilter;
  texture.magFilter = THREE.LinearFilter;
  texture.anisotropy = 4;
  texture.generateMipmaps = true;
  texture.needsUpdate = true;
  return texture;
}

// Scatter through a thin spherical shell. A fixed 3D neighbourhood works on
// both sides of every cube edge, including a drive through a pole.
function stones(world) {
  const {seed, radius} = world;
  const geometry = rockGeometry(seed, 1, {craters: 0});
  const material = new THREE.MeshStandardMaterial({roughness: 1, vertexColors: true});
  const mesh = new THREE.InstancedMesh(geometry, material, 2048);
  const disk = new THREE.CircleGeometry(1, 12).rotateX(-Math.PI/2);
  const colors = new Float32Array(4*disk.attributes.position.count).fill(1);
  for (let i = 7; i < colors.length; i += 4) colors[i] = 0;
  disk.setAttribute("color", new THREE.BufferAttribute(colors, 4));
  const shade = new THREE.MeshBasicMaterial({color: world.climate.air ? 0x170b09 : 0x06080a,
    transparent: true, depthWrite: false, vertexColors: true});
  const shadow = new THREE.InstancedMesh(disk, shade, mesh.instanceMatrix.count);
  mesh.frustumCulled = shadow.frustumCulled = false;
  const {position, color} = geometry.attributes;
  for (let i = 0; i < position.count; i++) {
    const light = color.getX(i)*mix(.35, 1.3, smoothstep(-.22, .36, position.getY(i)));
    color.setXYZ(i, light, light, light);
  }
  let block = null, nearby = [];
  function gather(x, y, z) {
    const result = [], p = new THREE.Vector3();
    for (let a = x-2; a <= x+2; a++) for (let b = y-2; b <= y+2; b++) for (let c = z-2; c <= z+2; c++) {
      p.set(a+.5,b+.5,c+.5).multiplyScalar(8);
      if (Math.abs(p.length()-radius) > 10) continue;
      const random = rng(seed ^ Math.imul(a,73856093) ^ Math.imul(b,19349663) ^ Math.imul(c,83492791));
      for (let i = 0; i < 240; i++) {
        p.set(a+random(),b+random(),c+random()).multiplyScalar(8);
        if (Math.abs(p.length()-radius) > 3) continue;
        const size = rockRadius(random(), .022, .22, 1.34);
        result.push({at: p.clone().setLength(radius), size, range: Math.min(14, size*170),
          spin: random()*6.283, lift: .4+random()*.74, value: .46+1.08*random()});
      }
    }
    return result;
  }

  const foot = new THREE.Vector3(), dummy = new THREE.Object3D(), vertical = new THREE.Vector3(0,1,0);
  const right = new THREE.Vector3(), away = new THREE.Vector3(), projection = new THREE.Matrix4();
  function update(eye, sun) {
    mesh.count = shadow.count = 0;
    if (Math.abs(eye.length()-radius) > world.relief+20) return;
    foot.copy(eye).normalize();
    if (Math.abs(eye.length()-radius-world.height(foot.toArray())) > 20) return;
    foot.multiplyScalar(radius);
    const cell = foot.toArray().map(x => Math.floor(x/8));
    if (cell.join() !== block) {
      block = cell.join();
      nearby = gather(...cell);
    }
    mesh.position.copy(eye);
    shadow.position.copy(eye);
    for (const stone of nearby) {
      const {at, range, size} = stone;
      if (at.distanceToSquared(foot) > range*range) continue;
      if (!stone.point) {
        const up = at.clone().normalize(), s = world.ground(up.toArray(), .14);
        stone.normal = new THREE.Vector3(...s.normal);
        stone.point = up.clone().multiplyScalar(radius+s.height);
        stone.tint = new THREE.Color(s.r, s.g, s.b).multiplyScalar(stone.value);
        dummy.quaternion.setFromUnitVectors(vertical, stone.normal);
        dummy.rotateY(stone.spin);
        stone.turn = dummy.quaternion.clone();
      }
      const k = size*smoothstep(1, .64, eye.distanceTo(stone.point)/range);
      if (k === 0) continue;
      dummy.position.copy(stone.point).sub(eye);
      dummy.quaternion.copy(stone.turn);
      dummy.scale.set(k, k*stone.lift, k);
      dummy.updateMatrix();
      mesh.setMatrixAt(mesh.count, dummy.matrix);
      mesh.setColorAt(mesh.count++, stone.tint);
      right.crossVectors(sun, stone.normal).normalize();
      away.crossVectors(right, stone.normal);
      dummy.position.addScaledVector(away, k*.6).addScaledVector(stone.normal, .002 + k*.04);
      projection.makeBasis(right.multiplyScalar(k*1.35), stone.normal, away.multiplyScalar(k*2));
      shadow.setMatrixAt(shadow.count++, projection.setPosition(dummy.position));
      if (mesh.count === mesh.instanceMatrix.count) break;
    }
    mesh.instanceMatrix.needsUpdate = shadow.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  }

  function dispose() {
    geometry.dispose();
    material.dispose();
    mesh.dispose();
    shadow.dispose();
    disk.dispose();
    shade.dispose();
    nearby = [];
  }
  return {mesh, shadow, update, dispose};
}

const vertexShader = /* glsl */`
#include <common>
#include <logdepthbuf_pars_vertex>
attribute vec4 albedo, lowAlbedo, collapse;
attribute vec3 lowNormal;
#ifdef VOLCANIC
attribute vec2 heat;
varying float vHeat;
#endif
uniform vec2 uRange;
varying vec3 vRay, vNormal;
varying vec4 vSoil;
void main() {
  vec4 eye = modelViewMatrix * vec4(position, 1.);
  float f = smoothstep(uRange.x, uRange.y, length(eye.xyz)*collapse.w);
  eye.xyz += mat3(viewMatrix)*collapse.xyz*f;
  vRay = eye.xyz * mat3(viewMatrix);
  vNormal = mix(normal, lowNormal, f);
  vSoil = mix(albedo, lowAlbedo, f);
  #ifdef VOLCANIC
  vHeat = mix(heat.x, heat.y, f);
  #endif
  gl_Position = projectionMatrix*eye;
  #include <logdepthbuf_vertex>
}`;

const periods = [1.67, 14.3, 192.8, 3105, 47103, 631793];
const fragmentShader = /* glsl */`
#include <logdepthbuf_pars_fragment>
${AIR_GLSL}
${DISPLAY_GLSL}
uniform sampler2D uSoil;
uniform vec4 uLayer[${periods.length}];
uniform float uDisplay, uRadius, uDust;
#ifdef VOLCANIC
varying float vHeat;
uniform float uTime;
#endif
varying vec3 vRay, vNormal;
varying vec4 vSoil;

void main() {
  #include <logdepthbuf_fragment>
  vec3 up = normalize(cameraPosition + vRay);
  vec3 weights = pow(abs(up), vec3(6.));
  weights /= dot(weights, vec3(1.));
  float d = length(vRay);
  vec3 grain = vec3(0.);
  float tint = 0., chips = 0.;
  vec3 dx = dFdx(vRay), dy = dFdy(vRay);
  for (int i = 0; i < ${periods.length}; i++) {
    float freq = uLayer[i].w;
    float scale = d*freq;
    float amount = smoothstep(.01, .22, scale)*(1.-smoothstep(28., 250., scale));
    if (amount > 0.) {
      // CPU reduces the camera origin modulo the repeat distance in doubles.
      vec3 q = vRay*freq + uLayer[i].xyz;
      vec4 x = textureGrad(uSoil, q.yz, dx.yz*freq, dy.yz*freq)*weights.x;
      vec4 y = textureGrad(uSoil, q.zx, dx.zx*freq, dy.zx*freq)*weights.y;
      vec4 z = textureGrad(uSoil, q.xy, dx.xy*freq, dy.xy*freq)*weights.z;
      vec4 sampleSum = x+y+z;
      grain += amount*(vec3(y.b+z.g, z.b+x.g, x.b+y.g)-.5*(1.-weights));
      tint += amount*(sampleSum.r-.5);
      chips += amount*sampleSum.a;
    }
  }
  float rock = vSoil.a;
  vec3 normal = normalize(vNormal);
  float slope = 1.-clamp(dot(normal, up), 0., 1.);
  float relief = 1.35 + 2.8*smoothstep(.006, .738, d/uRadius);
  vec3 detail = grain - up*dot(grain, up);
  vec3 n = normalize(up + relief*(normal - up) + (.58+.64*rock)*detail);
  vec3 distant = mix(vec3(1.), vec3(1.02, .94, .84), min(uDust/.65, 1.));
  vec3 base = vSoil.rgb * mix(vec3(1.38, 1.42, 1.45), distant, smoothstep(0., 80000., d));
  base *= clamp(1. + tint*vec3(.69, .86, .99) - chips*(.36+.32*rock), .23, 1.85);
  base *= 1. - .26*smoothstep(.003,.12,slope);
  float mu = dot(up, uAirSun);
  float day = smoothstep(-.1, .14, mu);
  float diffuse = max(dot(n, uAirSun), 0.);
  #ifdef AIRLESS
  vec3 col = base * uAirLight * (.009 + day*(.055 + 1.34*diffuse));
  col *= 1. + .48*(1.-smoothstep(0., 10000., d));
  #else
  vec3 direct = exp(-airTau(0., max(0.,mu))) * diffuse;
  vec3 bounce = mix(vec3(.002,.004,.009), vec3(.22,.19,.18), day);
  vec3 ground = base * uAirLight * (bounce + 1.35*day*direct);
  vec3 col = airThrough(ground, vRay);
  vec3 horizon = airFromTable(vec2(airWhere(.002, dot(vRay/d,uAirSun)).x, .5+uAirTable.y), dot(vRay/d,uAirSun));
  float dust = (1.-smoothstep(0.,2.,uAirGeo.y))*(1.-exp(-d/2300.));
  col = mix(col, horizon, uDust*dust);
  #endif
  #ifdef VOLCANIC
  float molten = clamp(vHeat*(.79+.51*tint-.51*chips+.12*sin(3.*uTime+17.*tint)),0.,1.);
  col += vec3(4.3,.59*molten,.034*molten)*molten;
  #endif
  // Near-field instrument lights keep the ground legible on night drives.
  col += base*vec3(.35,.46,.67)*(1.-day)*(1.-smoothstep(8.,70.,d));
  float noise = dither(gl_FragCoord.xy)-.5;
  gl_FragColor = vec4(uDisplay > .5 ? display(col)+noise/255. : col, 1.);
}`;

/** Mars convenience with an optional terrain seed. */
export function createMars(renderer, {seed = MARS.seed, sun} = {}) {
  return createPlanet(renderer, MARS.withSeed(seed), {sun});
}

/** Add object to an untransformed scene. Includes sky and lights for other meshes. */
export function createPlanet(renderer, world = MARS, {sun = sunAt([1,0,0])} = {}) {
  const {radius, seed, relief, surface, climate} = world;
  const object = new THREE.Group(), gravel = stones(world);
  const stars = spaceSky(renderer, {seed, size: 192, limit: 6.6, brightness: .46, milkyWay: .55});
  // space-air needs nonzero optical depth to draw the Sun. An exosphere
  // keeps its disc and lights while the airless terrain bypasses scattering.
  const gas = climate.air || {like: "thin", density: 1e-10};
  const sky = air(renderer, climate.preset ?? {air: gas}, {sun, radius, ground: false, shadows: false,
    quality: "fast", exposure: "camera", light: climate.light, sunSize: climate.sunSize, air: gas});
  const soil = regolith(seed), layers = periods.map(period => new THREE.Vector4(0,0,0,1/period));
  const material = new THREE.ShaderMaterial({vertexShader, fragmentShader, toneMapped: false,
    defines: {AIRLESS: !climate.air, VOLCANIC: Boolean(world.vents)},
    uniforms: {...sky.uniforms, uRadius: {value: radius}, uDust: {value: climate.dust ?? 0},
      uSoil: {value: soil}, uRange: {value: new THREE.Vector2()}, uTime: {value: 0},
      uLayer: {value: layers}, uDisplay: {value: 1}}});
  material.onBeforeRender = r => { material.uniforms.uDisplay.value = Number(r.getRenderTarget() === null); };
  const terrain = createTerrain({material, radius, relief, surface, volcanic: Boolean(world.vents)});
  const particles = world.vents || climate.windMps ? createParticles(world) : null;
  if (particles) object.add(particles.object);
  object.add(stars.object, sky.object, sky.light.sun, sky.light.sun.target, sky.light.sky, terrain.object, gravel.mesh, gravel.shadow);
  const eye = new THREE.Vector3();

  /** Settle builds a complete view. Supply absolute seconds for effects, solarSeconds
   * for the Sun and stars, and optionally conditionsAt() for local weather. */
  function update(camera, {sun, seconds = 0, solarSeconds, weather, settle = false, budget = 8} = {}) {
    const solar = solarSeconds == null ? null : solarState(world, solarSeconds);
    stars.object.rotation.y = solar?.starAngle ?? 0;
    sky.update(seconds, {camera, sun: sun ?? solar?.sun, center: [0,0,0]});
    eye.setFromMatrixPosition(camera.matrixWorld);
    material.uniforms.uDust.value = weather?.haze ?? climate.dust ?? 0;
    material.uniforms.uTime.value = seconds;
    particles?.update(eye, renderer.domElement.height*camera.projectionMatrix.elements[5]/2, seconds, weather);
    gravel.update(eye, sky.sun);
    if (climate.air) stars.set({brightness: .46*smoothstep(.1, 1, sky.state.height/sky.model.top)});
    for (let i = 0; i < periods.length; i++) {
      const p = periods[i];
      layers[i].set((eye.x%p)/p, (eye.y%p)/p, (eye.z%p)/p, 1/p);
    }
    return terrain.update(camera, {settle, budget});
  }

  function dispose() {
    object.removeFromParent();
    gravel.dispose();
    terrain.dispose();
    particles?.dispose();
    material.dispose();
    soil.dispose();
    stars.dispose();
    sky.dispose();
    object.clear();
  }
  return {object, world, air: sky, update, dispose};
}
