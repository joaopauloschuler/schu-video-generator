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
import {airEnvironment} from "vidgen/space-craft";
import {spaceSky} from "vidgen/space-sky";
import {MARS, headingVector} from "vidgen/planet-surface";
import {tiledNoise, linearTile, HIGHLIGHT_GLSL} from "./surface-maps.js";
import {createTerrain} from "./planet-tiles.js";
import {solarState} from "./planet-environment.js";
import {scatter, shadowDisks} from "./planet-scatter.js";
import {createVegetation} from "./planet-vegetation.js";
import {WATER_GLSL, coastTexture, createPlanarReflection} from "./planet-water.js";
import {vehicleLights} from "./planet-lamps.js";
import {createClouds} from "./planet-clouds.js";
import {createParticles} from "./planet-particles.js";
import {createRings} from "./planet-rings.js";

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
  const height = tiledNoise(random, size, 64), chips = new Float32Array(size*size);
  const index = (x,y) => (x & (size-1)) + (y & (size-1))*size;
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
  return linearTile(pixels, size);
}

// Scatter through a thin spherical shell. A fixed 3D neighbourhood works on
// both sides of every cube edge, including a drive through a pole.
function stones(world,soil) {
  const {seed, radius} = world;
  const geometry = rockGeometry(seed, 1, {craters: 0});
  const material = new THREE.MeshStandardMaterial({roughnessMap:soil, vertexColors:true});
  material.onBeforeCompile = shader => {
    shader.fragmentShader = shader.fragmentShader.replace("#include <roughnessmap_fragment>",`
      vec4 grit = texture2D(roughnessMap, vRoughnessMapUv);
      float roughnessFactor = .96-.32*grit.r-.13*grit.a;
      diffuseColor.rgb *= .69+.5*grit.r+.18*grit.a;
    `);
  };
  const mesh = new THREE.InstancedMesh(geometry, material, 2048);
  const shadow = shadowDisks(world,mesh.instanceMatrix.count);
  mesh.frustumCulled = shadow.frustumCulled = false;
  const {position, color, normal} = geometry.attributes;
  const uv = new THREE.BufferAttribute(new Float32Array(position.count*2),2);
  geometry.setAttribute("uv",uv);
  for (let i = 0; i < position.count; i++) {
    // Project along the dominant axis of each flat face in rock-local coordinates.
    const a = Math.abs(normal.getX(i)), b = Math.abs(normal.getY(i)), c = Math.abs(normal.getZ(i));
    const axis = a > b && a > c ? 0 : b > c ? 1 : 2;
    uv.setXY(i,position.getComponent(i,(axis+1)%3)*.18,position.getComponent(i,(axis+2)%3)*.18);
    const light = color.getX(i)*mix(.35, 1.3, smoothstep(-.22, .36, position.getY(i)));
    color.setXYZ(i, light, light, light);
  }
  let block = null, nearby = [];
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
      nearby = [];
      scatter(seed,radius,cell,8,240,(at,random) => {
        const size = rockRadius(random(), .022, .22, 1.34);
        nearby.push({at, size, range: Math.min(14, size*170),
          spin: random()*6.283, lift: .4+random()*.74, value: .46+1.08*random()});
      });
    }
    mesh.position.copy(eye);
    shadow.position.copy(eye);
    for (const stone of nearby) {
      const {at, range, size} = stone;
      if (at.distanceToSquared(foot) > range*range) continue;
      if (stone.hidden) continue;
      if (!stone.point) {
        const up = at.clone().normalize(), s = world.ground(up.toArray(), .14);
        if (s.graded || s.depth || s.grass > .15 && stone.value > .57) {
          stone.hidden = true;
          continue;
        }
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
    shadow.geometry.dispose();
    shadow.material.dispose();
    nearby = [];
  }
  return {mesh, shadow, update, dispose};
}

const vertexShader = /* glsl */`
#include <common>
#include <logdepthbuf_pars_vertex>
attribute vec4 albedo, lowAlbedo, collapse, cover, lowCover;
attribute vec3 lowNormal;
#ifdef MOTORWAY
attribute vec3 corridor;
varying vec3 vCorridor;
#endif
#ifdef LIQUID
attribute vec2 water;
varying float vWater;
#endif
#ifdef VOLCANIC
attribute vec2 heat;
varying float vHeat;
#endif
uniform vec2 uRange;
varying vec3 vRay, vNormal;
varying vec4 vSoil, vCover;
void main() {
  vec4 eye = modelViewMatrix * vec4(position, 1.);
  float f = smoothstep(uRange.x, uRange.y, length(eye.xyz)*collapse.w);
  eye.xyz += mat3(viewMatrix)*collapse.xyz*f;
  vRay = eye.xyz * mat3(viewMatrix);
  vNormal = mix(normal, lowNormal, f);
  vSoil = mix(albedo, lowAlbedo, f);
  vCover = mix(cover, lowCover, f);
  #ifdef MOTORWAY
  vCorridor = corridor;
  vCorridor.y += dot(collapse.xyz,normalize(cameraPosition+vRay))*f;
  #endif
  #ifdef LIQUID
  vWater = mix(water.x, water.y, f);
  #endif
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
${HIGHLIGHT_GLSL}
uniform sampler2D uSoil;
uniform vec4 uLayer[${periods.length}];
uniform float uDisplay, uRadius, uEyeHeight, uDust, uTime;
#ifdef VOLCANIC
varying float vHeat;
#endif
varying vec3 vRay, vNormal;
varying vec4 vSoil, vCover;
#ifdef MOTORWAY
varying vec3 vCorridor;
#endif
${WATER_GLSL}

void main() {
  #include <logdepthbuf_fragment>
  #ifdef LIQUID
  if (mirrorWeight < 0. && vWater > .34) discard;
  #endif
  #ifdef MOTORWAY
  // Open the two tunnel bores through the rising terrain, keeping the roof and valley floor.
  if (vCorridor.z > .999 && abs(vCorridor.x) < 14.3 && vCorridor.y > -.16 && vCorridor.y < 10.5) discard;
  #endif
  vec3 up = normalize(cameraPosition + vRay);
  vec3 normal = normalize(vNormal);
  vec3 weights = normal*normal;
  weights *= weights;
  weights /= dot(weights, vec3(1.));
  float d = length(vRay);
  vec3 grain = vec3(0.);
  float tint = 0., chips = 0., outcrop = 0.;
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
      if (i >= 2) outcrop += amount*(sampleSum.r-.5);
    }
  }
  float rock = vSoil.a;
  float slope = 1.-clamp(dot(normal, up), 0., 1.);
  float natural = vCover.a*(1.-smoothstep(18000.,68000.,d));
  float ice = vCover.r, sand = vCover.g, grass = vCover.b;
  float cliff = smoothstep(.028,.21,slope)*natural;
  float bedrock = max(cliff,rock*(1.-ice)*natural);
  // Height relative to the eye keeps metre-scale strata stable on a large globe.
  float h = uEyeHeight + dot(vRay,up+uAirUp)/max(1.+dot(up,uAirUp),.01);
  vec3 field = vRay*uLayer[3].w+uLayer[3].xyz;
  float fold = sin(6.2831853*dot(field,vec3(2.,-3.,4.)));
  float beds = .047*h+1.2*fold+.48*outcrop;
  float seam = 1.-smoothstep(.02,.18,abs(fract(beds)-.5));
  seam *= cliff*(1.-smoothstep(.05,.35,fwidth(h)*.047))*(1.-.81*ice);
  float broken = smoothstep(.045,.29,abs(outcrop+.39*tint));
  float relief = 1.35 + 2.8*smoothstep(.006, .738, d/uRadius);
  vec3 detail = grain - normal*dot(grain, normal);
  float reliefScale = .58+.64*rock+bedrock*(.39+.68*broken)-natural*(.3*ice+.22*sand);
  vec3 n = normalize(up + relief*(normal - up) + reliefScale*detail);
  vec3 distant = mix(vec3(1.), vec3(1.02, .94, .84), min(uDust/.65, 1.));
  vec3 base = vSoil.rgb * mix(vec3(1.38, 1.42, 1.45), distant, smoothstep(0., 80000., d));
  #ifdef EARTH_MAP
  float talus = smoothstep(.35,.73,slope*2.6+.46*rock+.75*outcrop+.39*tint);
  base = mix(base,vec3(.218,.201,.184)*max(.2,1.+outcrop),talus*natural*(grass+.77*ice));
  base *= 1.+grass*natural*vec3(.53,-.17,-.42)*clamp(3.*outcrop+tint,-.76,.79);
  #endif
  float grainScale = 1.-natural*(.65*ice+.22*sand);
  base *= clamp(1.+grainScale*(tint*vec3(.69,.86,.99)-chips*(.36+.32*rock)),.23,1.85);
  base *= (1.-.26*smoothstep(.003,.12,slope))*(1.-.4*seam+.21*bedrock*(broken-.47));
  float mu = dot(up, uAirSun);
  float day = smoothstep(-.1, .14, mu);
  float diffuse = max(dot(n, uAirSun), 0.);
  // The same filtered grains drive colour, microrelief and the width of the sun highlight.
  float roughness = clamp(.88-.21*bedrock-.36*ice+.08*sand+.07*grass+.31*tint-.21*chips,.35,.98);
  float shine = natural*.003*highlight(n,vRay/d,uAirSun,roughness);
  vec3 lit = base*1.35+shine;
  #ifdef AIRLESS
  vec3 col = uAirLight*(base*(.009+day*.055)+lit*(day*diffuse));
  col *= 1. + .48*(1.-smoothstep(0., 10000., d));
  #else
  vec3 direct = exp(-airTau(0., max(0.,mu))) * diffuse;
  vec3 bounce = mix(vec3(.002,.004,.009), vec3(.22,.19,.18), day);
  vec3 ground = uAirLight*(base*bounce+lit*day*direct);
  #ifdef LIQUID
  ground = waterLight(ground,up,d,day,bounce+1.35*day*exp(-airTau(0.,max(0.,mu)))*max(mu,0.));
  #endif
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
  #ifdef VEHICLE_LIGHTS
  col += lampLight(vRay,base);
  #endif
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
  const object = new THREE.Group();
  const soil = regolith(seed);
  let gravel = stones(world,soil);
  const stars = spaceSky(renderer, {seed, size: 192, limit: 6.6, brightness: .46, milkyWay: .55});
  // space-air needs nonzero optical depth to draw the Sun. An exosphere
  // keeps its disc and lights while the airless terrain bypasses scattering.
  const gas = climate.air || {like: "thin", density: 1e-10};
  const cirrus = world.id === "earth" && climate.air && climate.clouds;
  const shadows = cirrus ? {share:.125,steps:24,reach:48000} : false;
  const sky = air(renderer, climate.preset ?? {air: gas}, {sun, radius, ground: false, shadows,
    quality: "fast", exposure: "camera", light: climate.light, sunSize: climate.sunSize, air: gas});
  sky.reflections = airEnvironment(sky);
  if (climate.air) sky.lamps = vehicleLights(sky);
  if (sky.reflections) object.addEventListener("removed",sky.reflections.detach);
  const rings = world.rings || world.binary ? createRings(world,sky) : null;
  if (rings) object.add(rings.object);
  const mirror = world.liquid && climate.air ? createPlanarReflection({radius,sky,placeOrigin}) : null;
  const wet = point => world.isLiquid(point.normalize().toArray());
  const layers = periods.map(period => new THREE.Vector4(0,0,0,1/period));
  const map = world.earthMap ? coastTexture(world.earthMap()) : null;
  const motorway = world.motorway ?? world.network;
  const material = new THREE.ShaderMaterial({vertexShader, fragmentShader, toneMapped: false,
    defines: {AIRLESS: !climate.air, VOLCANIC: Boolean(world.vents), LIQUID: Boolean(world.liquid),
      EARTH_MAP: Boolean(map), MOTORWAY: Boolean(motorway)},
    uniforms: {...sky.uniforms, ...mirror?.uniforms, uRadius: {value: radius}, uDust: {value: climate.dust ?? 0},
      uMap: {value: map}, uSoil: {value: soil}, uRange: {value: new THREE.Vector2()}, uTime: {value: 0},
      uLayer: {value: layers}, uEyeHeight:{value:0}, uDisplay: {value: 1}}});
  material.onBeforeRender = r => { material.uniforms.uDisplay.value = Number(r.getRenderTarget() === null); };
  sky.lamps?.bind(material);
  const terrain = createTerrain({material, radius, relief, surface, volcanic: Boolean(world.vents),
    liquid: world.liquid, motorway, coarseSurface: world.coarseSurface});
  let plants = world.vegetation ? createVegetation(world) : null;
  if (plants) object.add(plants.object);
  const clouds = climate.clouds ? createClouds(material.uniforms,world,sky) : null;
  if (clouds) object.add(clouds.object);
  if (cirrus) sky.shadowsInto(material);
  const particles = world.vents || climate.windMps ? createParticles(world) : null;
  if (particles) object.add(particles.object);
  object.add(stars.object, sky.object, sky.light.sun, sky.light.sun.target, sky.light.sky, terrain.object, gravel.mesh, gravel.shadow);
  const eye = new THREE.Vector3();

  function placeOrigin(at) {
    material.uniforms.uEyeHeight.value = at.length()-radius;
    for (let i = 0; i < periods.length; i++) {
      const p = periods[i];
      layers[i].set((at.x%p)/p, (at.y%p)/p, (at.z%p)/p, 1/p);
    }
  }

  /** Settle builds a complete view. Supply absolute seconds for effects, solarSeconds
   * for the Sun and stars, conditionsAt() for weather and an updated vehicle for lamps. */
  function update(camera, {sun, seconds = 0, solarSeconds, weather, vehicle, settle = false, budget = 8} = {}, updateScenery) {
    const solar = solarSeconds == null ? null : solarState(world, solarSeconds);
    stars.object.rotation.y = solar?.starAngle ?? 0;
    sky.update(seconds, {camera, sun: sun ?? solar?.sun, center: [0,0,0]});
    eye.setFromMatrixPosition(camera.matrixWorld);
    placeOrigin(eye);
    material.uniforms.uDust.value = weather?.haze ?? climate.dust ?? 0;
    material.uniforms.uTime.value = seconds;
    sky.lamps?.update(eye,material.uniforms.uDust.value,vehicle);
    let scene = object.parent;
    while (scene && !scene.isScene) scene = scene.parent;
    sky.reflections?.update(scene,material.uniforms.uDust.value);
    particles?.update(eye, renderer.domElement.height*camera.projectionMatrix.elements[5]/2, seconds, weather);
    gravel.update(eye, sky.sun);
    plants?.update(eye,sky.sun);
    if (climate.air) stars.set({brightness: .46*smoothstep(.1, 1, sky.state.height/sky.model.top)});
    const stats = terrain.update(camera, {settle, budget});
    updateScenery?.();
    if (mirror) {
      const visible = object.visible && terrain.object.children.some(tile =>
        tile.userData.wet && tile.position.distanceTo(eye) < mirror.reach+tile.userData.tileWidth);
      mirror.update(renderer,visible ? scene : null,camera,wet);
    }
    return stats;
  }

  /** Rebuild cached ground samples and nearby scatter after terrain work. */
  function refreshGround() {
    terrain.dispose();
    object.remove(gravel.mesh,gravel.shadow);
    gravel.dispose();
    gravel = stones(world,soil);
    object.add(gravel.mesh,gravel.shadow);
    if (plants) {
      object.remove(plants.object);
      plants.dispose();
      plants = createVegetation(world);
      object.add(plants.object);
    }
  }

  function dispose() {
    object.removeFromParent();
    gravel.dispose();
    plants?.dispose();
    clouds?.dispose();
    map?.dispose();
    mirror?.dispose();
    terrain.dispose();
    particles?.dispose();
    material.dispose();
    soil.dispose();
    stars.dispose();
    rings?.dispose();
    sky.reflections?.dispose();
    if (sky.reflections) object.removeEventListener("removed",sky.reflections.detach);
    sky.dispose();
    object.clear();
  }
  return {object, world, air: sky, update, refreshGround, dispose};
}
