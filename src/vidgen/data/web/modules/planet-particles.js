// Seeded particle paths evaluated at absolute seconds, in local metres.
import * as THREE from "three";
import {rng} from "vidgen/music-time";
import {headingVector} from "./planet-surface.js";

const vertexShader = /* glsl */`
#include <common>
#include <logdepthbuf_pars_vertex>
uniform float uTime, uHeight, uPixels;
uniform vec3 uWind, uOrigin;
varying vec4 vColor;
void main() {
  vec3 p;
  float size;
  #ifdef WIND
    // Tile a small volume in body axes, reducing the eye origin on the CPU.
    float age = fract(uTime/6.+position.z);
    p = 34.*(fract(position + (6.*age*uWind-uOrigin)/34.)-.5);
    size = .015+.03*position.y;
    vColor = vec4(1.,.77,.38,.53*sin(3.14159*age)*(1.-smoothstep(9.,17.,length(p))));
  #else
    float phase = fract(position.x + uTime/(sqrt(uHeight)*mix(.7,1.3,position.y)));
    float arc = 4.*phase*(1.-phase);
    float angle = 6.283185*position.z;
    float spread = phase*(.09 + 1.23*position.y*position.y);
    p = vec3(cos(angle)*spread, arc*(1.-.6*position.y), sin(angle)*spread)*uHeight;
    bool fountain = uHeight < 500.;
    size = uHeight*(fountain ? .055 : .12);
    vec3 color = fountain ? mix(vec3(1.,.75,.18),vec3(1.,.08,.01),phase) : vec3(.62,.72,1.);
    vColor = vec4(color, (fountain ? .87 : .12)*(1.-smoothstep(.34,1.,phase)));
  #endif
  vec4 eye = modelViewMatrix * vec4(p,1.);
  gl_Position = projectionMatrix * eye;
  gl_PointSize = clamp(size*uPixels/max(.1,-eye.z),1.,32.);
  #include <logdepthbuf_vertex>
}`;
const fragmentShader = /* glsl */`
#include <logdepthbuf_pars_fragment>
varying vec4 vColor;
void main() {
  #include <logdepthbuf_fragment>
  float d = length(gl_PointCoord-.5);
  gl_FragColor = vec4(vColor.rgb,vColor.a*(1.-smoothstep(.04,.5,d)));
  #include <colorspace_fragment>
}`;

/** Ballistic fountains and umbrella plumes on active vents, suspended grit in wind. */
export function createParticles(world) {
  const object = new THREE.Group(), random = rng(world.seed);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(Float32Array.from({length: 3*1100}, () => random()),3));
  const uTime = {value: 0}, uPixels = {value: 0}, uWind = {value: new THREE.Vector3()};
  const uOrigin = {value: new THREE.Vector3()};
  function cloud(height) {
    const material = new THREE.ShaderMaterial({vertexShader, fragmentShader,
      defines: height ? {} : {WIND: 1}, transparent: true, depthWrite: false,
      blending: height ? THREE.AdditiveBlending : THREE.NormalBlending,
      uniforms: {uTime, uPixels, uWind, uOrigin, uHeight: {value: height}}});
    const points = new THREE.Points(geometry, material);
    points.frustumCulled = false;
    object.add(points);
    return points;
  }
  for (const {up,height} of world.vents ?? []) {
    for (const size of [64, height]) {
      const plume = cloud(size);
      plume.position.fromArray(up).multiplyScalar(world.radius + world.height(up));
      plume.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),new THREE.Vector3(...up));
    }
  }
  const dust = world.climate.windMps ? cloud(0) : null;

  function update(eye, pixels, seconds, weather) {
    uTime.value = seconds;
    uPixels.value = pixels;
    for (const cloud of object.children) {
      const height = cloud.material.uniforms.uHeight.value;
      if (height) {
        const d = eye.distanceTo(cloud.position);
        cloud.visible = d < height*90 && d > height*.003;
      }
    }
    if (!dust) return;
    dust.visible = false;
    if (!weather?.windMps || Math.abs(eye.length()-world.radius) > world.relief+35) return;
    const up = eye.clone().normalize().toArray();
    const ground = world.surface(up);
    if (ground.depth || world.vegetation && ground.sand < .6 || eye.length()-world.radius-ground.height > 35) return;
    dust.visible = true;
    dust.position.copy(eye);
    uWind.value.fromArray(headingVector(up,weather.bearing)).multiplyScalar(weather.windMps);
    uOrigin.value.set(eye.x%34,eye.y%34,eye.z%34);
  }

  function dispose() {
    geometry.dispose();
    for (const points of object.children) points.material.dispose();
  }
  return {object, update, dispose};
}
