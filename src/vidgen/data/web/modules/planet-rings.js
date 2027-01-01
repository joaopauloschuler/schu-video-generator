// Body-fixed equatorial rings and the second disc of a binary sunset.
import * as THREE from "three";
import {ringProfile} from "vidgen/space-bodies";
import {AIR_GLSL, DISPLAY_GLSL} from "vidgen/space-air";

const ringVertex = /* glsl */`
#include <common>
#include <logdepthbuf_pars_vertex>
varying vec3 vPoint, vRay;
void main() {
  vPoint = position;
  vec4 eye = modelViewMatrix*vec4(position,1.);
  vRay = eye.xyz*mat3(viewMatrix);
  gl_Position = projectionMatrix*eye;
  #include <logdepthbuf_vertex>
}`;

const ringFragment = /* glsl */`
#include <logdepthbuf_pars_fragment>
${AIR_GLSL}
${DISPLAY_GLSL}
varying vec3 vPoint, vRay;
uniform vec2 uBounds;
uniform sampler2D uProfile;
uniform float uDisplay;

void main() {
  #include <logdepthbuf_fragment>
  float t = (length(vPoint)-uBounds.x)/(uBounds.y-uBounds.x);
  vec4 band = texture2D(uProfile,vec2(t,.5));
  float grazing = max(.09,abs(normalize(vRay).y));
  float opacity = 1.-exp(-band.a*4./grazing);
  float along = min(0.,dot(vPoint,uAirSun));
  float lit = smoothstep(.946,1.054,length(vPoint-along*uAirSun));
  vec3 colour = band.rgb*(.05+lit*(.35+1.6*band.a));
  colour = airThrough(colour,vRay);
  gl_FragColor = vec4(uDisplay>.5 ? display(colour,uDisplay) : colour,opacity);
}`;

const companionFragment = /* glsl */`
${AIR_GLSL}
${DISPLAY_GLSL}
varying vec3 vD;
uniform float uDisplay;
void main() {
  vec3 rd = normalize(vD);
  vec3 companion = normalize(uAirSun + vec3(0.,.187,0.) + .035*cross(uAirSun,vec3(0.,1.,0.)));
  float d = length(rd-companion)/.019;
  float edge = max(fwidth(d),.003);
  if (d>9.) discard;
  float hit;
  vec3 through;
  airRay = rd;
  vec3 sky = airLight(dot(rd,uAirUp),dot(rd,uAirSun),-1.,through,hit);
  float disc = 1.-smoothstep(1.-edge,1.+edge,d);
  float halo = exp(-.78*max(d-1.,0.));
  vec3 colour = sky+through*vec3(8.,2.9,1.1)*(1.+disc*(1.-.45*d));
  gl_FragColor = vec4(uDisplay>.5 ? display(colour,uDisplay) : colour,disc+.52*halo*(1.-disc));
}`;

/** Add a ring disc in planet radii and a distant companion sun using the main sky's air tables. */
export function createRings(world,sky) {
  const object = new THREE.Group();
  const air = {...sky.uniforms,uDisplay:sky.material.uniforms.uDisplay};
  let texture;
  if (world.rings) {
    const {inner,outer} = world.rings;
    const profile = ringProfile(world.seed,world.rings);
    const pixels = new Uint8Array(profile.length*4);
    profile.forEach((band,i) => {
      for (let j=0; j<4; j++) pixels[i*4+j] = Math.min(255,band[j]*(j===3 ? 63.75 : 255));
    });
    texture = new THREE.DataTexture(pixels,profile.length,1);
    texture.generateMipmaps = true;
    texture.minFilter = THREE.LinearMipmapLinearFilter;
    texture.magFilter = THREE.LinearFilter;
    texture.needsUpdate = true;
    const geometry = new THREE.RingGeometry(inner,outer,384).rotateX(-Math.PI/2);
    const material = new THREE.ShaderMaterial({
      uniforms:{...air,uBounds:{value:new THREE.Vector2(inner,outer)},uProfile:{value:texture}},
      vertexShader:ringVertex,fragmentShader:ringFragment,depthWrite:false,
      transparent:true,side:THREE.DoubleSide,forceSinglePass:true,toneMapped:false,
    });
    const disc = new THREE.Mesh(geometry,material);
    disc.scale.setScalar(world.radius);
    disc.renderOrder = -1;
    object.add(disc);
  }
  if (world.binary) {
    const material = new THREE.ShaderMaterial({uniforms:air,
      vertexShader:sky.material.vertexShader,fragmentShader:companionFragment,
      side:THREE.BackSide,depthWrite:false,depthTest:false,toneMapped:false,
      blending:THREE.CustomBlending,blendSrc:THREE.SrcAlphaFactor,blendDst:THREE.OneMinusSrcAlphaFactor,
    });
    const star = new THREE.Mesh(sky.object.geometry,material);
    star.renderOrder = -899;
    star.frustumCulled = false;
    object.add(star);
  }
  function dispose() {
    texture?.dispose();
    for (const mesh of object.children) {
      if (mesh.geometry !== sky.object.geometry) mesh.geometry.dispose();
      mesh.material.dispose();
    }
  }
  return {object,dispose};
}
