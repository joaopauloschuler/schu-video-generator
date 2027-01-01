// A thin spherical deck. Use the air model for both sunlit tops and the view from below.
import * as THREE from "three";
import {AIR_GLSL, DISPLAY_GLSL} from "vidgen/space-air";
import {DECKS, SHELL_GLSL} from "vidgen/space-clouds";

const vertexShader = /* glsl */`
#include <common>
#include <logdepthbuf_pars_vertex>
varying vec3 vRay;
void main() {
  #ifdef CIRRUS
  vec2 xy = (position.xy+projectionMatrix[2].xy)/vec2(projectionMatrix[0][0],projectionMatrix[1][1]);
  vRay = vec3(xy,-1.)*mat3(viewMatrix);
  gl_Position = vec4(position.xy,0.,1.);
  #else
  vec4 eye = modelViewMatrix*vec4(position,1.);
  vRay = eye.xyz*mat3(viewMatrix);
  gl_Position = projectionMatrix*eye;
  #include <logdepthbuf_vertex>
  #endif
}`;
const cloudField = /* glsl */`
uniform sampler2D uSoil;
uniform float uTime, uRadius;
// A shadow step covers hundreds of metres. Explicit mips keep the
// jittered ray samples from choosing unrelated levels across a quad.
vec4 cloudRead(vec2 p, float level) {
  #ifdef CLOUD_SHADOW
  return textureLod(uSoil,p,level);
  #else
  return texture2D(uSoil,p);
  #endif
}
float field(vec2 p, float level) {
  vec2 bend = cloudRead(p*.46,level).rr + cloudRead(p.yx*.79+.23,level).rr*.44;
  vec2 q = p + .069*bend;
  return .58*cloudRead(q,level).r + .32*cloudRead(q.yx*3.1,level+1.6).r + .1*cloudRead(q*12.4,level+3.6).r;
}

vec2 cloudDeck(vec3 up, float range) {
  vec2 p = vec2(up.x+.67*up.z,up.y-.19*up.z);
  vec2 wind = uTime*vec2(.0000025,-.0000007);
  float weather = field(p*vec2(.95,2.1)+wind+.32*sin(6.*up.zy),-3.);
  float region = field(p*18.+17.*wind,0.);
  float mist = field(p*270.+163.*wind,3.5);
  float front = mix(weather,.55*weather+.45*region,1.-smoothstep(3.e5,2.e6,range));
  float storm = front+.24*(mist-.5)-.035*cos(up.y*14.);
  return vec2(.8*smoothstep(.52,.703,storm),.83+.24*mist+.22*region);
}`;

const cirrusShadow = /* glsl */`
#define CLOUD_SHADOW
${cloudField}
${SHELL_GLSL}
uniform vec2 uCirrus;
float cirrusSun(vec3 w, float h) {
  vec3 eye = uAirUp*(uRadius+uAirGeo.y/uAirGeo.w);
  float mu = dot(normalize(eye+w),uAirSun);
  if (mu <= -.025) return 1.;
  vec2 span = shellSpan(uRadius,h,mu,uCirrus.x,uCirrus.y);
  vec3 hit = w+uAirSun*(.5*(span.x+span.y));
  float cloud = cloudDeck(normalize(eye+hit),length(hit)).x;
  float depth = ${DECKS.cirrus.density}*clamp(span.y-span.x,0.,2400.);
  return 1.-smoothstep(-.025,.025,mu)*cloud*(1.-exp(-depth));
}
float cirrusSky(vec3 w, float h) { return 1.; }
`;

const fragmentShader = /* glsl */`
#include <logdepthbuf_pars_fragment>
${AIR_GLSL}
${DISPLAY_GLSL}
${cloudField}
uniform float uDisplay;
varying vec3 vRay;
#ifdef CIRRUS
${SHELL_GLSL}
uniform vec2 uCirrus;
uniform mat4 projectionMatrix;
#endif

void main() {
  #ifdef CIRRUS
  // Intersect the band analytically. Flat mesh faces can sag through the entire layer.
  vec3 direction = normalize(vRay);
  float h = uAirGeo.y/uAirGeo.w, vertical = dot(direction,uAirUp);
  if (h < uCirrus.x && airSpan(uAirGeo.y,vertical).z > .5) discard;
  vec2 span = shellSpan(uRadius,h,vertical,uCirrus.x,uCirrus.y);
  if (span.y <= span.x) discard;
  vec3 ray = direction*(.5*(span.x+span.y));
  vec4 clip = projectionMatrix*vec4(mat3(viewMatrix)*ray,1.);
  if (abs(clip.z) > clip.w) discard;
  #ifdef USE_LOGARITHMIC_DEPTH_BUFFER
  gl_FragDepth = log2(1.+clip.w)*logDepthBufFC*.5;
  #else
  gl_FragDepth = .5+.5*clip.z/clip.w;
  #endif
  float coverage = smoothstep(0.,uCirrus.y-uCirrus.x,span.y-span.x);
  float level = (length(cameraPosition+ray)-uRadius)*uAirGeo.w;
  float shade = mix(.47,.98,smoothstep(uCirrus.x,uCirrus.y,h));
  #else
  #include <logdepthbuf_fragment>
  vec3 ray = vRay;
  float coverage = 1., level = .63;
  float shade = mix(.47,.98,smoothstep(uRadius+3200.,uRadius+6200.,length(cameraPosition)));
  #endif
  vec3 up = normalize(cameraPosition+ray);
  vec2 deck = cloudDeck(up,length(ray));
  float alpha = coverage*deck.x;
  if (alpha < .004) discard;
  float mu = dot(up,uAirSun);
  float day = smoothstep(-.085,.085,mu);
  vec3 lit = vec3(.15,.17,.22)+exp(-airTau(level,max(.01,mu)))*max(mu,0.);
  vec3 col = airThrough(lit*uAirLight*deck.y*shade*day,ray);
  gl_FragColor = vec4(uDisplay>.5 ? display(col,uDisplay) : col,alpha);
}`;

/** A cloud deck with absolute-time advection, sharing the terrain's noise and sky uniforms. */
export function createClouds(uniforms, world, sky) {
  const cirrus = world?.id === "earth";
  const geometry = cirrus ? new THREE.PlaneGeometry(2,2) : new THREE.SphereGeometry(uniforms.uRadius.value+5300,288,144);
  if (cirrus) uniforms = {...uniforms,uCirrus:{value:new THREE.Vector2(DECKS.cirrus.base,DECKS.cirrus.top)}};
  const material = new THREE.ShaderMaterial({vertexShader,fragmentShader,uniforms,defines:{CIRRUS:cirrus},
    transparent:true,side:cirrus ? THREE.FrontSide : THREE.DoubleSide,depthWrite:false,toneMapped:false,forceSinglePass:true});
  if (cirrus && sky?.shadowsOn) {
    const {uSoil,uTime,uRadius,uCirrus} = uniforms;
    sky.addCaster({name:"cirrus",glsl:cirrusShadow,top:DECKS.cirrus.top,diffuse:.18,
      uniforms:{uSoil,uTime,uRadius,uCirrus}});
    sky.shadowsInto(material);
  }
  const object = new THREE.Mesh(geometry,material);
  object.frustumCulled = !cirrus;
  return {object,dispose() { geometry.dispose(); material.dispose(); }};
}
