// Reflections and animated wave slopes on the same contact surface used by flight.
import * as THREE from "three";

/** Use the terrain's own coastline data to resolve bays smaller than an orbital triangle. */
export function coastTexture({width,height,pixels}) {
  const map = new THREE.DataTexture(pixels,width,height);
  map.wrapS = THREE.RepeatWrapping;
  map.magFilter = map.minFilter = THREE.LinearFilter;
  map.needsUpdate = true;
  return map;
}

export const WATER_GLSL = /* glsl */`
#ifdef LIQUID
varying float vWater;
#ifdef EARTH_MAP
uniform sampler2D uMap;
#endif
vec3 waterLight(vec3 ground, vec3 up, float d, float day, vec3 sun) {
  float wet = smoothstep(.34,.66,vWater);
  vec3 body = vSoil.rgb, lights = vec3(0.);
  #ifdef EARTH_MAP
  float farView = smoothstep(60000.,700000.,d);
  if (farView > 0.) {
    vec2 coord = vec2(atan(-up.z,up.x)*.159154943, asin(clamp(up.y,-1.,1.))*.318309886)+.5;
    vec4 map = texture2D(uMap,coord);
    lights = (1.-map.a)*farView*mix(vec3(1.15,.64,.26),vec3(.11,.085,.07),day);
    float sea = (1.-smoothstep(.47,.53,map.r))*(1.-smoothstep(.95,.98,abs(up.y)));
    float river = (1.-smoothstep(.12,.33,map.g))*.53;
    float shelf = smoothstep(.15,.51,map.r);
    vec3 blue = mix(vec3(.002,.021,.087),vec3(.012,.133,.19),shelf);
    body = mix(body,blue,farView);
    wet = mix(wet,max(sea,river),farView);
    // Retain narrow peninsulas over triangles whose corners were all on water.
    vec3 coast = mix(vec3(.064,.128,.042),vec3(.6,.68,.76),smoothstep(.87,.96,abs(up.y)));
    ground = mix(ground,coast*uAirLight*sun,farView*vWater*(1.-sea));
  }
  #endif
  if (wet <= 0.) return ground+lights;
  vec3 ray = vRay/d;
  vec3 q = vRay*uLayer[1].w + uLayer[1].xyz;
  vec3 phase = 6.2831853*vec3(dot(q,vec3(4.,2.,-3.)),dot(q,vec3(-6.,5.,2.)),dot(q,vec3(1.,-7.,8.)));
  vec3 swell = sin(phase+uTime*vec3(2.8,3.1,4.3)+.46*cos(phase.zxy));
  vec3 ripples = sin(phase.yzx*3.+uTime*vec3(6.4,5.4,7.3)+swell);
  vec3 slope = .069*swell + .037*ripples;
  slope *= 1.-smoothstep(58.,420.,d);
  vec3 n = normalize(up+slope-up*dot(slope,up));
  vec3 reflected = reflect(ray,n);
  float fresnel = .032 + .89*pow(1.-clamp(dot(-ray,n),0.,1.),5.);
  float alignment = max(dot(reflected,uAirSun),0.);
  float glint = .16*pow(alignment,49.)+2.3*pow(alignment,420.);
  vec3 sky = uAirLight*vec3(.19,.3,.43)*day;
  if (d < 100000.) {
    float c = dot(reflected,uAirSun);
    sky = airFromTable(airWhere(max(.02,dot(reflected,up)),c),c);
  }
  vec3 water = body*uAirLight*(sun+.16*day) + fresnel*sky + day*glint*uAirLight;
  return mix(ground,water,wet)+lights;
}
#endif`;
