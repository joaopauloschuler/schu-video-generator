// Metre-scale lamp positions must be relative to the eye before reaching float uniforms.
import * as THREE from "three";
import {smoothstep} from "vidgen/music-time";
import {spotGLSL} from "./space-water.js";

const beams = /* glsl */`
${spotGLSL}
uniform vec4 uLamp[4], uLampAxis[4]; // position and power, direction and range
uniform float uLampMist;
uniform int uLampCount;

// Integrate a soft cone from the eye to the first surface. In transverse
// coordinates divided by axial depth z, the ray is a straight segment
// with differential proportional to dt / z² (inverse-square dilution).
float lampPath(vec3 ray, float reach, vec3 source, vec3 axis, float farZ) {
  float z = -dot(source,axis), slope = dot(ray,axis);
  vec2 t = vec2(0.,min(reach,256.));
  if (abs(slope) > .00001) {
    vec2 cut = (vec2(0.,farZ)-z)/slope;
    t = clamp(t,min(cut.x,cut.y),max(cut.x,cut.y));
  } else if (z < 0. || z > farZ) return 0.;
  if (t.y <= t.x) return 0.;
  vec2 depth = z+slope*t;
  vec3 a = (t.x*ray-source-depth.x*axis)/(.175+.24*depth.x);
  vec3 b = (t.y*ray-source-depth.y*axis)/(.175+.24*depth.y);
  float travel = (t.y-t.x)/((depth.x+.73)*(depth.y+.73));
  float span = length(b-a);
  if (span < .001) {
    float f = max(0.,1.-dot(a,a));
    return travel*f*f;
  }
  // Integral of max(0, 1 - r²)² across the chord inside the beam.
  vec3 dir = (b-a)/span;
  float start = dot(a,dir);
  vec3 miss = a-start*dir;
  float h2 = 1.-dot(miss,miss);
  if (h2 <= 0.) return 0.;
  float h = sqrt(h2);
  vec2 x = clamp(vec2(start,start+span),-h,h);
  vec2 sum = x*(h2*h2+x*x*(.2*x*x-(2./3.)*h2));
  return travel*(sum.y-sum.x)/span;
}

vec3 lampLight(vec3 toPoint, vec3 albedo) {
  vec3 light = vec3(0.);
  float d = length(toPoint);
  vec3 ray = toPoint/max(.001,d);
  for (int i=0; i<uLampCount; i++) {
    vec3 source = uLamp[i].xyz, axis = uLampAxis[i].xyz;
    float range = uLampAxis[i].w;
    // Reject rays outside the sphere enclosing the cone.
    vec3 centre = source+.53*range*axis;
    vec3 miss = centre-ray*clamp(dot(centre,ray),0.,d);
    if (dot(miss,miss) > .29*range*range) continue;
    vec3 delta = toPoint-source;
    float z = dot(delta,axis);
    float pool = (1.-smoothstep(.5*range,range,z))*spot(delta,axis);
    float phase = .5+1.5*pow(max(0.,-dot(ray,axis)),4.);
    float fog = lampPath(ray,d,source,axis,range)*phase*uLampMist;
    light += uLamp[i].w*(fog+pool*albedo);
  }
  return light*vec3(1.,.96,.86);
}
`;

/** Share a vehicle's lamps and the nearest traffic pair across opaque surfaces and sky. */
export function vehicleLights(sky) {
  const slots = () => Array.from({length:4},()=>new THREE.Vector4());
  const source = slots(), axis = slots();
  const count = {value:0}, mist = {value:0};
  const uniforms = {uLamp:{value:source},uLampAxis:{value:axis},uLampCount:count,uLampMist:mist};
  const pose = new THREE.Matrix4(), origin = new THREE.Vector3(), v = new THREE.Vector3();
  let density = 0, dark = 0, primary = 0, nearest, second, trafficPower;

  function pair(matrix, lamp, power, landing) {
    const range = landing ? 100 : 45;
    for (const side of [-1,1]) {
      const i = count.value++;
      v.set(side*lamp.x,lamp.y,lamp.z).applyMatrix4(matrix);
      source[i].set(v.x,v.y,v.z,power);
      v.set(.018*side,landing ? -.14 : -.042,landing ? 1 : -1).transformDirection(matrix);
      axis[i].set(v.x,v.y,v.z,range);
    }
  }

  function update(eye,haze,vehicle) {
    count.value = primary = 0;
    nearest = second = 75;
    density = smoothstep(12000,1200,sky.state.height);
    mist.value = density*(.035+.83*smoothstep(.012,.095,haze));
    dark = density*Math.max(smoothstep(.14,-.1,sky.uniforms.uAirMap.value.w),.22*smoothstep(.055,.18,haze));
    if (!vehicle?.object.visible || !vehicle.lamps || !density) return;
    const {mount,lamp,landing,tunnel} = vehicle.lamps;
    const power = (tunnel ? density : dark)*(landing ?? 1);
    if (power < .001) return;
    mount.updateWorldMatrix(true,false);
    origin.setFromMatrixPosition(mount.matrixWorld).sub(eye);
    const fade = smoothstep(145,80,origin.length());
    if (!fade) return;
    pair(pose.copy(mount.matrixWorld).setPosition(origin),lamp,power*fade,landing != null);
    primary = count.value;
  }

  function traffic(matrix,lamp,tunnel,visibility) {
    const power = (tunnel ? density : dark)*visibility;
    if (power < .001) return;
    const distance = origin.setFromMatrixPosition(matrix).length();
    if (distance >= second) return;
    if (distance < nearest) {
      second = nearest;
      nearest = distance;
      count.value = primary;
      trafficPower = .63*power*smoothstep(75,38,distance);
      pair(matrix,lamp,trafficPower,false);
    } else second = distance;
    // Fade through a tie so passing cars cannot exchange bright beams in one frame.
    const fade = smoothstep(0,7,second-nearest);
    for (let i=primary; i<count.value; i++) source[i].w = trafficPower*fade;
  }

  function bind(material) {
    Object.assign(material.uniforms,uniforms);
    material.defines.VEHICLE_LIGHTS = true;
    material.fragmentShader = beams+material.fragmentShader;
  }

  function lightCity(object) {
    const seen = new Set();
    object.traverse(({material}) => {
      if (!material?.isMeshStandardMaterial || material.transparent || seen.has(material)) return;
      seen.add(material);
      const before = material.onBeforeCompile, key = material.customProgramCacheKey();
      material.customProgramCacheKey = () => key+"|vehicle-lights";
      material.onBeforeCompile = function(shader,renderer) {
        before.call(this,shader,renderer);
        Object.assign(shader.uniforms,uniforms);
        shader.fragmentShader = beams+shader.fragmentShader.replace("#include <opaque_fragment>",`
          outgoingLight += lampLight(-vViewPosition*mat3(viewMatrix),diffuseColor.rgb);
          #include <opaque_fragment>`);
      };
    });
  }
  bind(sky.material);
  return {update,traffic,bind,lightCity,uniforms};
}
