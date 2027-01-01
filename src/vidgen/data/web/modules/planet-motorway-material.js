// One material for a whole road section. Distances are local metres, including the paint.
import * as THREE from "three";
import {pavementMap,HIGHLIGHT_GLSL} from "./surface-maps.js";
import {AIR_GLSL, DISPLAY_GLSL} from "vidgen/space-air";

export const PAVEMENT = 1, LINING = 2, LAMP = 3, MERGE = 4, ACCESS = 5, SIGN = 6, RAIL = 7;

// Read the same filtered cube as Three's standard metal and paint.
export const REFLECTION_GLSL = /* glsl */`
#ifdef REFLECTIONS
uniform sampler2D uRadiance;
uniform mat3 uRadianceRotation;
uniform float uRadianceGain;
#define ENVMAP_TYPE_CUBE_UV
#define CUBEUV_TEXEL_WIDTH (1./float(textureSize(uRadiance,0).x))
#define CUBEUV_TEXEL_HEIGHT (1./float(textureSize(uRadiance,0).y))
#define CUBEUV_MAX_MIP (log2(float(textureSize(uRadiance,0).y))-2.)
#include <cube_uv_reflection_fragment>
vec3 radiance(vec3 ray, float roughness) {
  return uRadianceGain*textureCubeUV(uRadiance,uRadianceRotation*ray,roughness).rgb;
}
#endif
`;

const vertexShader = /* glsl */`
#include <common>
#include <logdepthbuf_pars_vertex>
attribute vec4 road, tint;
varying vec4 vRoad, vTint;
varying vec3 vRay;
void main() {
  vec4 eye = modelViewMatrix * vec4(position,1.);
  vRay = eye.xyz * mat3(viewMatrix);
  vRoad = road;
  vTint = tint;
  gl_Position = projectionMatrix*eye;
  #include <logdepthbuf_vertex>
}`;

const fragmentShader = /* glsl */`
#include <logdepthbuf_pars_fragment>
${DISPLAY_GLSL}
${HIGHLIGHT_GLSL}
${REFLECTION_GLSL}
#ifdef ATMOSPHERE
${AIR_GLSL}
#endif
uniform sampler2D uGrain, uSigns;
uniform vec3 uSun;
uniform vec4 uLanes;
uniform float uDisplay;
varying vec4 vRoad, vTint;
varying vec3 vRay;

float line(float x, float halfWidth, float pixel) {
  float aa = max(pixel * .6, .001);
  return 1. - smoothstep(halfWidth-aa, halfWidth+aa, abs(x));
}
float cycle(float x, float period) {
  return mod(x+period*.5,period)-period*.5;
}

void main() {
  #include <logdepthbuf_fragment>
  vec3 normal = normalize(cross(dFdx(vRay),dFdy(vRay)));
  vec3 up = normalize(cameraPosition+vRay);
  float d = length(vRay);
  float mu = dot(up,uSun);
  float day = smoothstep(-.1,.14,mu);
  float sun = max(dot(normal,uSun),0.);
  float height = vRoad.y, x = abs(vRoad.x), s = vRoad.z;
  float tunnel = smoothstep(0.,15.,vRoad.w);
  float lamp = .5+.5*cos(.5235988*s);
  float lamps = 1.-smoothstep(.22,6.4,abs(x-7.6));
  float mode = floor(vTint.a+.5);
  float px = fwidth(vRoad.x), ps = fwidth(s);
  vec3 base = vTint.rgb;
  // Batch stations wrap at 480 m. Both scales close over that span.
  vec2 surface = vec2(vRoad.x,s) + vec2(.71,.52)*height;
  vec4 grain = texture2D(uGrain,surface/4.);
  vec4 patchwork = texture2D(uGrain,surface/vec2(16.,60.));
  float grit = grain.b-.5, mottling = patchwork.a-.5;
  float repair = smoothstep(.26,.34,mottling+.095*grit+.08*(grain.a-.5));
  float aggregate = 1. + .73*grit + .26*mottling - .18*repair;
  float roughness = grain.g-.14*repair;
  float shine = 0.;
  float visibility = 1.;
  bool merge = mode == ${MERGE}.;
  if (mode == ${PAVEMENT}. || merge) {
    float left = uLanes.x, lane = uLanes.y, right = uLanes.z, edge = uLanes.w;
    float paint = max(line(x-left,.09,px),line(x-right,.11,px)*(merge ? line(cycle(s,6.),1.55,ps) : 1.));
    paint = max(paint,line(x-left-lane,.09,px)*line(cycle(s,16.),2.35,ps));
    paint *= 1.-smoothstep(.4,1.4,px);
    float rut = abs(abs(cycle(x-left-.5*lane,lane))-.795);
    float shoulder = max(step(merge ? edge : right,x),1.-step(left,x));
    float wear = (1.-shoulder)*(1.-smoothstep(.03,.44,rut+.048*mottling));
    float seam = line(cycle(s+3.,80.),.017,ps)*(1.-smoothstep(.04,.5,ps));
    float bond = line(cycle(x-left,lane),.075,px);
    float polish = wear*(.85+.65*mottling);
    base *= max(.24,aggregate - .2*polish - .36*seam - .2*bond);
    base *= 1. - shoulder*(.14-.34*mottling-.12*(grain.a-.5));
    roughness = mix(roughness-.14*polish+.08*shoulder-.08*seam,.72,paint);
    base = mix(base,vec3(.82,.83,.77)*(1.+.32*grit),paint);
    if (x < left-1.) base = vec3(.135,.145,.137)*(1.+grit);
    if (!merge && x > edge) base = vec3(.26,.253,.219)*(1.+grit);
    float shade = max(1.-smoothstep(.3,1.95,x),merge ? 0. : smoothstep(edge-1.8,edge+.4,x));
    vec3 across = normalize(dFdx(vRay)*dFdy(s)-dFdy(vRay)*dFdx(s));
    float shift = clamp(dot(across,uSun)/max(mu,.17),-5.,5.);
    float rail = abs(abs(vRoad.x+.59*shift)-edge-.5);
    float median = 1.-smoothstep(.36,.63,abs(vRoad.x+.5*shift)-.5*abs(shift));
    float post = line(cycle(s,4.),.064,ps)*(1.-smoothstep(.2,.6,ps));
    post *= line(rail,.1+.57*abs(shift),px);
    float occlusion = max(median,max(post,line(rail,.067+.16*abs(shift),px+.054)));
    if (merge) occlusion = median;
    visibility = mix(grain.r,1.,paint)*(1.-.47*shade);
    base *= 1.-.58*day*occlusion*(1.-tunnel);
  } else if (mode == ${ACCESS}.) {
    visibility = grain.r;
    base *= aggregate;
  } else if (mode == ${LINING}.) {
    float joint = max(line(cycle(s,3.),.019,ps),line(cycle(height,1.),.012,fwidth(height)));
    base = mix(vec3(.44,.48,.47),vec3(.104,.115,.134),smoothstep(3.9,4.05,height));
    base = mix(base,vec3(.065,.178,.231),line(height-1.29,.32,.03));
    base = mix(base,vec3(.99,.405,.059),line(height-1.65,.058,.014));
    base *= (1.-.24*joint)*(1.+.21*mottling+.18*grit)*smoothstep(-.43,1.32,height);
  } else {
    float joint = line(cycle(s,4.),.013,ps)*(1.-smoothstep(.1,.5,ps));
    base *= 1.+.19*grit+.115*mottling-.3*joint;
    base *= mix(1.,.74+.26*smoothstep(0.,1.,height),step(0.,height));
  }
  if (mode == ${PAVEMENT}. || merge || mode == ${ACCESS}.) {
    roughness = clamp(roughness,.54,.97);
    float grazing = pow(1.-clamp(abs(dot(normal,vRay/d)),0.,1.),4.);
    shine = (.008+.061*(1.-roughness))*grazing*visibility;
  } else {
    roughness = clamp(.86+.17*mottling+.16*grit,.72,.97);
  }
  shine += .0019*sun*highlight(normal,vRay/d,uSun,roughness);
  vec3 daylight = vec3(.267,.323,.42)*visibility + vec3(1.48,1.34,1.18)*sun;
  vec3 outdoors = day*(daylight*base + vec3(.68,.82,1.)*shine);
  outdoors += (1.-day)*base*vec3(.39,.51,.78)*(1.-smoothstep(8.,84.,d));
  #ifdef REFLECTIONS
  if (mode == ${RAIL}. && uRadianceGain > 0.) {
    vec3 metal = radiance(reflect(vRay/d,normal),.39+.15*grit);
    outdoors += .67*base*metal*visibility;
  }
  #endif
  vec3 indoor = base*(vec3(.113,.138,.17)*visibility+vec3(.43,.311,.17)*(.48+.52*lamps)*(.33+lamp*lamp));
  float glow = length(vec2(abs(x-7.6)-2.8,.62*cycle(s,12.)));
  indoor += vec3(.91,.52,.194)*exp(-1.6*glow)*smoothstep(7.,8.4,height);
  indoor += vec3(.032,.024,.014)*lamps*lamp*shine*33.;
  vec3 col = mix(outdoors,indoor,tunnel);
  if (mode == ${LAMP}.) col = vTint.rgb*3.;
  if (mode == ${SIGN}.) {
    vec4 paint = texture2D(uSigns,vTint.xy);
    if (paint.a < .5) discard;
    float reflectance = mix(.16,.95,1.-smoothstep(50.,230.,d));
    col = gl_FrontFacing ? paint.rgb*mix(reflectance,1.32+.53*sun,day)
      : vec3(.22,.26,.29)*daylight*day;
  }
  #ifdef ATMOSPHERE
  if (d > 90.) col = mix(col,airThrough(col,vRay),smoothstep(90.,240.,d)*(1.-tunnel));
  #endif
  #ifdef VEHICLE_LIGHTS
  col += lampLight(vRay,base);
  #endif
  gl_FragColor = vec4(uDisplay > .5 ? display(col)+(dither(gl_FragCoord.xy)-.5)/255. : col,1.);
}`;

/** Supply createPlanet().air for aerial perspective. The material owns the grain texture. */
export function motorwayMaterial({seed,lanes},air) {
  const grain = pavementMap(seed);
  const edges = new THREE.Vector4(lanes.median/2+lanes.inner,lanes.laneWidth,lanes.edge-lanes.shoulder,lanes.edge);
  const material = new THREE.ShaderMaterial({vertexShader,fragmentShader,side:THREE.DoubleSide,toneMapped:false,
    defines:{ATMOSPHERE:Boolean(air),REFLECTIONS:Boolean(air?.reflections)},
    uniforms:{...air?.uniforms,...air?.reflections?.uniforms,uGrain:{value:grain},uLanes:{value:edges},
      uSun:{value:new THREE.Vector3()},uDisplay:{value:1},uSigns:{value:null}}});
  if (air?.shadowsOn) air.shadowsInto(material);
  air?.lamps?.bind(material);
  material.onBeforeRender = r => { material.uniforms.uDisplay.value = Number(r.getRenderTarget() === null); };
  material.addEventListener("dispose",() => grain.dispose());
  return material;
}
