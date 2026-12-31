// A thin spherical deck. Use the air model for both sunlit tops and the view from below.
import * as THREE from "three";
import {AIR_GLSL, DISPLAY_GLSL} from "vidgen/space-air";

const vertexShader = /* glsl */`
#include <common>
#include <logdepthbuf_pars_vertex>
varying vec3 vRay;
void main() {
  vec4 eye = modelViewMatrix*vec4(position,1.);
  vRay = eye.xyz*mat3(viewMatrix);
  gl_Position = projectionMatrix*eye;
  #include <logdepthbuf_vertex>
}`;
const fragmentShader = /* glsl */`
#include <logdepthbuf_pars_fragment>
${AIR_GLSL}
${DISPLAY_GLSL}
uniform sampler2D uSoil;
uniform float uTime, uDisplay, uRadius;
varying vec3 vRay;

float field(vec2 p) {
  vec2 bend = texture2D(uSoil,p*.46).rr + texture2D(uSoil,p.yx*.79+.23).rr*.44;
  vec2 q = p + .069*bend;
  return .58*texture2D(uSoil,q).r + .32*texture2D(uSoil,q.yx*3.1).r + .1*texture2D(uSoil,q*12.4).r;
}

void main() {
  #include <logdepthbuf_fragment>
  vec3 up = normalize(cameraPosition+vRay);
  vec2 p = vec2(up.x+.67*up.z,up.y-.19*up.z);
  vec2 wind = uTime*vec2(.0000025,-.0000007);
  float weather = field(p*vec2(.95,2.1)+wind+.32*sin(6.*up.zy));
  float region = field(p*18.+17.*wind);
  float mist = field(p*270.+163.*wind);
  float front = mix(weather,.55*weather+.45*region,1.-smoothstep(3.e5,2.e6,length(vRay)));
  float storm = front+.24*(mist-.5)-.035*cos(up.y*14.);
  float alpha = .8*smoothstep(.52,.703,storm);
  if (alpha < .004) discard;
  float mu = dot(up,uAirSun);
  float day = smoothstep(-.085,.085,mu);
  float density = .83+.24*mist+.22*region;
  vec3 lit = vec3(.15,.17,.22)+exp(-airTau(.63,max(.01,mu)))*max(mu,0.);
  float shade = mix(.47,.98,smoothstep(uRadius+3200.,uRadius+6200.,length(cameraPosition)));
  vec3 col = airThrough(lit*uAirLight*density*shade*day,vRay);
  gl_FragColor = vec4(uDisplay>.5 ? display(col) : col,alpha);
}`;

/** A cloud deck with absolute-time advection, sharing the terrain's noise and sky uniforms. */
export function createClouds(uniforms) {
  const geometry = new THREE.SphereGeometry(uniforms.uRadius.value+5300,288,144);
  const material = new THREE.ShaderMaterial({vertexShader,fragmentShader,uniforms,
    transparent:true,side:THREE.DoubleSide,depthWrite:false,toneMapped:false,forceSinglePass:true});
  const object = new THREE.Mesh(geometry,material);
  return {object,dispose() { geometry.dispose(); material.dispose(); }};
}
