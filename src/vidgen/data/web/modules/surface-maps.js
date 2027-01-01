// Periodic fields in local surface coordinates. Only colour artwork uses sRGB.
import * as THREE from "three";
import {rng, mix, smoothstep} from "vidgen/music-time";

/** Square tile of signed value noise, with octave spacings in texels (powers of two). */
export function tiledNoise(random, size, spacing, smallest = 1) {
  const height = new Float32Array(size*size);
  for (let step = spacing; step >= smallest; step /= 2) {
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
  return height;
}

export function linearTile(pixels, size) {
  const texture = new THREE.DataTexture(pixels, size, size);
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.minFilter = THREE.LinearMipmapLinearFilter;
  texture.magFilter = THREE.LinearFilter;
  texture.anisotropy = 4;
  texture.generateMipmaps = true;
  texture.needsUpdate = true;
  return texture;
}

// Keep the painted layout at its own scale while sampling pavement in metres.
export function scaleUV(geometry, width, depth) {
  const { uv } = geometry.attributes;
  for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * width, uv.getY(i) * depth);
  return geometry;
}

export const HIGHLIGHT_GLSL = /* glsl */`
float highlight(vec3 n, vec3 ray, vec3 sun, float roughness) {
  float power = 2./pow(roughness,4.)-2.;
  vec3 halfRay = sun-ray;
  float alignment = clamp(dot(n,halfRay)/max(length(halfRay),.001),0.,1.);
  return (power+2.)*pow(alignment,power);
}`;

// R cavity, G roughness multiplier, B aggregate tone, A underlying patch field.
// The motorway owns a seeded copy. Standard materials share one tile per finish.
const finishes = {
  asphalt:  {seed:963, size:256, tile:8, rough:.84, spread:.11},
  concrete: {seed:517, size:256, tile:8, rough:.89, spread:.08},
  masonry:  {seed:132, size:128, tile:1, rough:.87, spread:.10},
  lacquer:  {seed:844, size:128, tile:1, rough:.89, spread:.055},
  alloy:    {seed:761, size:128, tile:1, rough:.83, spread:.095},
  frost:    {seed:451, size:128, tile:1, rough:.79, spread:.17},
};

function makeTile(kind, seed) {
  const {size,tile,rough,spread} = finishes[kind];
  const paving = kind === "asphalt" || kind === "concrete";
  const random = rng(seed), pixels = new Uint8ClampedArray(size*size*4);
  const patches = tiledNoise(random,size,size/4,8), grain = tiledNoise(random,size,4);
  for (let i=0; i<grain.length; i++) {
    const speck = random()-.5;
    const row = Math.floor(i/size);
    const joint = kind === "concrete" && (i%(size/2) === 0 || row%(size/2) === 0);
    let tone = patches[i]+.65*grain[i]+.7*speck;
    if (kind === "alloy") tone = .65*tone+.85*grain[row*size];
    if (kind === "lacquer") tone = .5*patches[i]+.62*grain[i]+.37*speck;
    if (kind === "frost") tone = .9*(smoothstep(-.4,.3,patches[i])-.5)+.85*grain[i];
    const cavity = paving ? .17*smoothstep(.46,1.18,-tone) : 0;
    pixels[4*i] = 255*(1-cavity-.33*joint);
    pixels[4*i+1] = 255*(rough+spread*tone+.09*joint);
    const tint = paving ? .24*grain[i]+.49*speck-.4*joint : .11*tone;
    pixels[4*i+2] = 255*(.5+tint);
    pixels[4*i+3] = 255*(.5+.39*patches[i]);
  }
  const map = linearTile(new Uint8Array(pixels.buffer),size);
  map.repeat.setScalar(1/tile);
  return map;
}

export const pavementMap = seed => makeTile("asphalt", seed);

const shared = new Map();
export function surfaceMap(kind) {
  if (!shared.has(kind)) shared.set(kind,makeTile(kind,finishes[kind].seed));
  return shared.get(kind);
}

// Unmarked masonry and pavement use the same sample for aggregate colour and roughness.
function aggregate(shader) {
  shader.fragmentShader = shader.fragmentShader.replace("#include <roughnessmap_fragment>", `
    vec4 aggregate = texture2D(roughnessMap, vRoughnessMapUv);
    float roughnessFactor = roughness * aggregate.g;
    diffuseColor.rgb *= .7 + .6*aggregate.b;
  `);
}

/** The material owns no textures. Supply pavement UVs in metres and decals separately. */
export function surfaceMaterial(kind, options = {}) {
  const tile = surfaceMap(kind);
  const aoMap = kind === "asphalt" || kind === "concrete" ? tile : null;
  const material = new THREE.MeshStandardMaterial({roughnessMap:tile, aoMap, ...options});
  if (!options.map && ["asphalt","concrete","masonry"].includes(kind)) material.onBeforeCompile = aggregate;
  return material;
}
