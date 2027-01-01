// Live driving and low flight. One scene draw, no history image or sub-frame simulation.
import * as THREE from "three";
import {FullScreenQuad} from "three/addons/postprocessing/Pass.js";
import {quad,sceneTarget,shutterSeconds,VIEW_DEPTH_GLSL} from "vidgen/three-finish";

const exposure = shutterSeconds(60);
const MAX_WHEELS = 6;
const fragment = /* glsl */`
varying vec2 vUv;
uniform sampler2D tColor;
uniform highp sampler2D tDepth;
uniform vec4 uLens;
uniform vec2 uSize;
uniform vec3 uTravel, uRoad;
uniform vec4 uHub[WHEELS];
uniform vec3 uSpin[WHEELS];
uniform int uCount;
${VIEW_DEPTH_GLSL}

// Relative displacement during the exposure in the camera's frame (metres).
vec3 travel(vec3 point, float mask) {
  if (mask > 1.25) return uTravel-uRoad*((mask-2.)*64.);
  if (mask > .99) return uTravel;
  int i = int(mask*8.+.5)-1;
  if (i>=0 && i<uCount && abs(mask*8.-float(i+1))<.03) {
    vec3 delta = point-uHub[i].xyz;
    if (length(delta)<1.2*uHub[i].w) return cross(uSpin[i],delta);
  }
  return vec3(0.);
}

vec3 expose(vec4 center) {
  float d = texture2D(tDepth,vUv).r;
  if (d >= 1.) return center.rgb;
  float z = viewDepth(d);
  vec2 ray = (vUv*2.-1.+uLens.zw)/uLens.xy;
  vec3 stepM = travel(vec3(ray,-1.)*z,center.a);
  vec2 span = .5*uLens.xy*(stepM.xy+stepM.z*ray)/z;
  float pixels = length(span*uSize);
  if (pixels < .7) return center.rgb;
  // Bound sampling cost and streak length, and reject the other side of a silhouette.
  span *= min(1.,min(18.,uSize.y*.018)/pixels);
  vec3 sum = center.rgb;
  float weight = 1.;
  for (int i=-4; i<=4; i++) {
    if (i==0) continue;
    vec2 uv = vUv+span*(float(i)/9.);
    vec4 sampleColor = texture2D(tColor,uv);
    float depth = viewDepth(texture2D(tDepth,uv).r);
    float w = 1.-smoothstep(.04,.12,abs(depth-z)/z);
    if (abs(sampleColor.a-center.a)>.08) w = 0.;
    sum += sampleColor.rgb*w;
    weight += w;
  }
  return sum/weight;
}
void main() {
  gl_FragColor = vec4(expose(texture2D(tColor,vUv)),1.);
  #include <colorspace_fragment>
}`;

// Alpha marks the body (0) and wheel indices (1/8 ... 6/8). A wheel can
// share the body paint, so select its code per draw without replacing any shader.
const mask = {blending:THREE.CustomBlending,blendSrc:THREE.OneFactor,blendDst:THREE.ZeroFactor,
  blendSrcAlpha:THREE.ConstantAlphaFactor,blendDstAlpha:THREE.ZeroFactor};
function maskSubject(vehicle,restore) {
  const wheels = vehicle.wheels;
  function beforeDraw(renderer,scene,camera,geometry,mesh,group) {
    restore.get(this).onBeforeRender.call(this,renderer,scene,camera,geometry,mesh,group);
    const i = wheels?.findIndex(({wheel}) => wheel===mesh.parent) ?? -1;
    this.blendAlpha = (i+1)/8;
  }
  vehicle.object.traverseVisible(node => {
    const m = node.material;
    if (!m || m.blending!==THREE.NormalBlending || (m.transparent && (m.depthTest || m.opacity!==1))) return;
    restore.set(m,{blending:m.blending,blendSrc:m.blendSrc,blendDst:m.blendDst,blendAlpha:m.blendAlpha,
      blendSrcAlpha:m.blendSrcAlpha,blendDstAlpha:m.blendDstAlpha,onBeforeRender:m.onBeforeRender});
    Object.assign(m,mask);
    m.onBeforeRender = beforeDraw;
  });
}

function motionPass(log) {
  const hubs = Array.from({length:MAX_WHEELS},() => new THREE.Vector4());
  const spin = hubs.map(() => new THREE.Vector3());
  return new FullScreenQuad(quad(fragment,{
    tColor:{value:null},tDepth:{value:null},uNear:{value:0},uFar:{value:0},
    uLens:{value:new THREE.Vector4()},uSize:{value:new THREE.Vector2()},
    uTravel:{value:new THREE.Vector3()},uRoad:{value:new THREE.Vector3()},
    uHub:{value:hubs},uSpin:{value:spin},uCount:{value:0},
  },{WHEELS:MAX_WHEELS,LOG_DEPTH:log}));
}

/** Draw a perspective planet scene to the canvas after its normal update. Supply the
 * tracked vehicle, signed speed in m/s, seconds and road direction (+1 or −1).
 * Pass cut on a seek. Omit the frame to disable motion and free the target. */
export function createPlanetMotion(renderer) {
  const eye = new THREE.Vector3(), rotation = new THREE.Quaternion(), inverse = new THREE.Quaternion();
  const size = new THREE.Vector2(), travel = new THREE.Vector3(), pose = new THREE.Matrix4();
  const restore = new Map();
  let target, pass, previous, lastScene, lastCamera, lens, time, unsupported = false;

  function dispose() {
    target?.dispose();
    pass?.material.dispose();
    pass?.dispose();
    target = pass = previous = lastScene = lastCamera = null;
  }

  function prepare() {
    if (unsupported) return false;
    const gl = renderer.getContext();
    renderer.getDrawingBufferSize(size);
    if (target && target.width===size.x && target.height===size.y) return true;
    if (!renderer.extensions.has("EXT_color_buffer_float") && !renderer.extensions.has("EXT_color_buffer_half_float")) {
      unsupported = true;
      return false;
    }
    target?.dispose();
    const samples = gl.getContextAttributes()?.antialias ?
      gl.getInternalformatParameter(gl.RENDERBUFFER,gl.RGBA16F,gl.SAMPLES)?.find(n => n<=4) : 0;
    target = sceneTarget(size.x,size.y,samples);
    target.displayMode = 2;
    try {
      renderer.setRenderTarget(target);
      unsupported = gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE;
    } finally {
      renderer.setRenderTarget(null);
    }
    if (unsupported) {
      dispose();
      return false;
    }
    pass ??= motionPass(renderer.capabilities.logarithmicDepthBuffer);
    return true;
  }

  function render(scene,camera,frame) {
    const {vehicle,speed,seconds,direction=1,cut} = frame ?? {};
    if (!vehicle || !camera.isPerspectiveCamera || renderer.getRenderTarget() || renderer.xr.isPresenting ||
        renderer.autoClear===false || (renderer.toneMapping ?? THREE.NoToneMapping)!==THREE.NoToneMapping) {
      dispose();
      return renderer.render(scene,camera);
    }
    const dt = seconds-time, p = camera.projectionMatrix.elements;
    travel.subVectors(camera.position,eye);
    const moving = !cut && previous===vehicle && lastScene===scene && lastCamera===camera &&
      dt>0 && dt<=.2 && Math.abs(speed)>.5 && Number.isFinite(speed) &&
      Math.abs(lens-p[5])<1e-6 && rotation.angleTo(camera.quaternion)<.12 &&
      travel.lengthSq()>.000001 && travel.length()<(Math.abs(speed)*1.8+5)*dt;
    eye.copy(camera.position);
    rotation.copy(camera.quaternion);
    previous = vehicle;
    lastScene = scene;
    lastCamera = camera;
    lens = p[5];
    time = seconds;
    if (!moving || !prepare()) return renderer.render(scene,camera);

    try {
      renderer.setRenderTarget(target);
      maskSubject(vehicle,restore);
      renderer.render(scene,camera);
    } finally {
      for (const [m,state] of restore) Object.assign(m,state);
      restore.clear();
      renderer.setRenderTarget(null);
    }

    // Both positions are in planet metres. Subtract before converting to GPU floats.
    const u = pass.material.uniforms;
    u.tColor.value = target.texture;
    u.tDepth.value = target.depthTexture;
    u.uNear.value = camera.near;
    u.uFar.value = camera.far;
    u.uLens.value.set(p[0],p[5],p[8],p[9]);
    u.uSize.value.copy(size);
    u.uTravel.value.copy(travel).applyQuaternion(inverse.copy(rotation).invert()).multiplyScalar(exposure/dt);
    pose.multiplyMatrices(camera.matrixWorldInverse,vehicle.object.matrixWorld);
    u.uRoad.value.setFromMatrixColumn(pose,2).multiplyScalar(-direction*exposure);
    let count = 0;
    for (const {wheel} of vehicle.wheels ?? []) {
      if (count===MAX_WHEELS) break;
      pose.multiplyMatrices(camera.matrixWorldInverse,wheel.matrixWorld);
      u.uHub.value[count].set(pose.elements[12],pose.elements[13],pose.elements[14],vehicle.radius);
      u.uSpin.value[count++].setFromMatrixColumn(pose,0).multiplyScalar(speed*exposure/vehicle.radius);
    }
    u.uCount.value = count;
    pass.render(renderer);
    return true;
  }
  return {render,dispose};
}
