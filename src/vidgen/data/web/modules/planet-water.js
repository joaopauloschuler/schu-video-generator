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

// Only wet points inside the picture justify a second view. Cast through the
// actual lens, including the offset used for an asymmetric cockpit or phone.
function seesWater(camera, origin, up, height, wet, reach) {
  const lens = new THREE.Matrix4().extractRotation(camera.matrixWorld).multiply(camera.projectionMatrixInverse);
  const ray = new THREE.Vector3(), a = new THREE.Vector3(), b = new THREE.Vector3();
  for (const x of [0,-.45,.45,-.89,.89]) {
    a.set(x,-.89,0).applyMatrix4(lens);
    b.set(x,.89,0).applyMatrix4(lens);
    const low = a.dot(up), high = b.dot(up);
    if (Math.min(low,high) >= 0) continue;
    const start = low < high ? a : b, end = low < high ? b : a;
    // Concentrate samples near the horizon so a low viewpoint can see across a beach.
    if (Math.max(low,high) > 0) end.lerp(start,Math.max(low,high)/Math.abs(high-low));
    for (const t of [0,.5,.8,.93,.98,.995,1]) {
      ray.lerpVectors(start,end,t).normalize();
      const distance = -height/ray.dot(up);
      if (distance > camera.near && distance < Math.min(reach,camera.far) &&
          wet(ray.multiplyScalar(distance).add(origin))) return true;
    }
  }
  return false;
}

function reflectCamera(eye, camera, origin, up, height, view) {
  const right = new THREE.Vector3(), vertical = new THREE.Vector3(), back = new THREE.Vector3();
  const basis = new THREE.Matrix4().extractRotation(camera.matrixWorld);
  basis.extractBasis(right,vertical,back);
  // Negate the reflected vertical to keep a right-handed frame, even when banked.
  basis.makeBasis(right.reflect(up),vertical.reflect(up).negate(),back.reflect(up));
  eye.quaternion.setFromRotationMatrix(basis);
  eye.position.copy(origin).addScaledVector(up,-2*height);
  eye.updateMatrixWorld();
  eye.layers.mask = camera.layers.mask;
  eye.fov = camera.fov;
  eye.near = camera.near;
  eye.far = camera.far;
  const projection = eye.projectionMatrix.copy(camera.projectionMatrix), p = projection.elements;
  p[9] *= -1;
  // Oblique near plane. Preserve clip w for Three's logarithmic depth, and
  // keep the far corner opposite the water plane in the frustum.
  const normal = up.clone().transformDirection(eye.matrixWorldInverse);
  const clip = new THREE.Vector4(normal.x,normal.y,normal.z,-height);
  const corner = new THREE.Vector4(Math.sign(clip.x),Math.sign(clip.y),1,1)
    .applyMatrix4(eye.projectionMatrixInverse.copy(projection).invert());
  const span = clip.dot(corner);
  if (span <= 1e-6) return false;
  clip.multiplyScalar(2/span);
  p[2] = clip.x; p[6] = clip.y; p[10] = clip.z+1; p[14] = clip.w;
  eye.projectionMatrixInverse.copy(projection).invert();
  // The water shader has a camera-relative ray. Subtract the two origins
  // here in doubles before uploading a matrix at planetary distances.
  view.multiplyMatrices(eye.matrixWorldInverse,basis.makeTranslation(origin)).premultiply(projection);
  return true;
}

function overlay(material) {
  return material.transparent || !material.depthWrite || !material.depthTest;
}

function drawReflection(renderer, scene, eye, target, water, dome, sky) {
  sky?.drawShadows();
  const shade = sky?.uniforms.uAirShade.value, lamps = sky?.lamps?.uniforms.uLampCount;
  const strength = shade?.x, count = lamps?.value;
  const previous = renderer.getRenderTarget(), face = renderer.getActiveCubeFace(), mip = renderer.getActiveMipmapLevel();
  const clear = renderer.getClearColor(new THREE.Color()), alpha = renderer.getClearAlpha();
  const {autoClear,autoClearColor,autoClearDepth,shadowMap,xr} = renderer;
  const {autoUpdate,needsUpdate} = shadowMap;
  const enabled = xr.enabled, background = scene.background, hidden = [], unbaked = [];
  try {
    if (shade) shade.x = 0;
    if (lamps) lamps.value = 0;
    scene.background = null;
    scene.traverseVisible(node => {
      if (node === dome) return;
      // A shadow sampler needs a comparison texture even before the first main draw.
      if (node.isLight && node.castShadow && !node.shadow?.map) {
        node.castShadow = false;
        unbaked.push(node);
      }
      const m = node.material;
      if (node === water || node.userData.overlay || node.isSprite || node.userData.submerged ||
          m && (Array.isArray(m) ? m.some(overlay) : overlay(m)) ||
          sky && node.userData.tileWidth && node.position.distanceTo(eye.position) > 1300+node.userData.tileWidth) {
        node.visible = false;
        hidden.push(node);
      }
    });
    shadowMap.autoUpdate = shadowMap.needsUpdate = xr.enabled = false;
    renderer.autoClear = renderer.autoClearColor = renderer.autoClearDepth = true;
    renderer.setRenderTarget(target);
    renderer.setClearColor(0,0);
    renderer.render(scene,eye);
  } finally {
    for (const node of hidden) node.visible = true;
    for (const light of unbaked) light.castShadow = true;
    scene.background = background;
    if (shade) shade.x = strength;
    if (lamps) lamps.value = count;
    shadowMap.autoUpdate = autoUpdate;
    shadowMap.needsUpdate = needsUpdate;
    xr.enabled = enabled;
    renderer.autoClear = autoClear;
    renderer.autoClearColor = autoClearColor;
    renderer.autoClearDepth = autoClearDepth;
    renderer.setRenderTarget(previous,face,mip);
    renderer.setClearColor(clear,alpha);
  }
}

/** Mirror a horizontal lake at level, or a sphere of radius metres at the local tangent.
 * Supply wet(point) in world coordinates, after moving the camera and vehicles. */
export function createPlanarReflection({level = 0, radius = 0, sky, dome, placeOrigin, reach = 440} = {}) {
  const eye = new THREE.PerspectiveCamera(), origin = new THREE.Vector3(), up = new THREE.Vector3(0,1,0);
  const reflection = {value:null}, mirrorView = {value:new THREE.Matrix4()}, mirrorWeight = {value:0};
  let target, drawing = false;
  function update(renderer, scene, camera, wet, water, size = renderer?.domElement) {
    if (drawing) return;
    mirrorWeight.value = 0;
    if (!scene?.isScene || !camera?.isPerspectiveCamera || !renderer?.isWebGLRenderer ||
        !renderer.getClearColor || !renderer.setRenderTarget || !renderer.shadowMap || !renderer.xr ||
        !size?.width || !size.height || water?.visible === false) return;
    camera.getWorldPosition(origin);
    if (radius) up.copy(origin).normalize();
    const height = origin.dot(up)-(radius || level);
    if (!(height > .03 && height < 240) || !seesWater(camera,origin,up,height,wet,reach) ||
        !reflectCamera(eye,camera,origin,up,height,mirrorView.value)) return;
    const scale = Math.min(.5,494/Math.max(size.width,size.height));
    const w = Math.ceil(size.width*scale), h = Math.ceil(size.height*scale);
    const type = renderer.extensions?.has?.("EXT_color_buffer_float") ? THREE.HalfFloatType : THREE.UnsignedByteType;
    target ??= new THREE.WebGLRenderTarget(w,h,{type});
    target.setSize(w,h);
    drawing = true;
    // Terrain and water share a material. Unbind the sampler even on dry triangles.
    reflection.value = null;
    mirrorWeight.value = -1;
    try {
      placeOrigin?.(eye.position);
      drawReflection(renderer,scene,eye,target,water,dome,sky);
    } finally {
      placeOrigin?.(origin);
      drawing = false;
      mirrorWeight.value = 0;
    }
    reflection.value = target.texture;
    mirrorWeight.value = 1-THREE.MathUtils.smoothstep(height,30,240);
  }
  function dispose() {
    target?.dispose();
    target = reflection.value = null;
    mirrorWeight.value = 0;
  }
  return {reach,uniforms:{reflection,mirrorView,mirrorWeight,mirrorReach:{value:reach}},update,dispose};
}

export const PLANAR_GLSL = /* glsl */`
uniform sampler2D reflection;
uniform mat4 mirrorView;
uniform float mirrorWeight, mirrorReach;
vec3 planarLight(vec3 sky, vec3 ray, vec2 ripple) {
  float distanceToEye = length(ray);
  if (mirrorWeight <= 0. || distanceToEye >= mirrorReach) return sky;
  vec4 q = mirrorView*vec4(ray,1.);
  if (q.w <= .001) return sky;
  vec2 coord = q.xy/q.w*.5+.5+ripple;
  float edge = max(abs(coord.x-.5),abs(coord.y-.5));
  float weight = mirrorWeight*(1.-smoothstep(.42,.50,edge))*
    (1.-smoothstep(.56*mirrorReach,mirrorReach,distanceToEye));
  // A transparent clear leaves the analytic sky in gaps and on the horizon.
  vec4 mirror = texture2D(reflection,coord);
  return sky*(1.-weight*mirror.a)+weight*mirror.rgb;
}
`;

export const WATER_GLSL = /* glsl */`
#ifdef LIQUID
${PLANAR_GLSL}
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
  sky = planarLight(sky,vRay,(mat3(viewMatrix)*(n-up)).xy*.053);
  vec3 water = body*uAirLight*(sun+.16*day) + fresnel*sky + day*glint*uAirLight;
  return mix(ground,water,wet)+lights;
}
#endif`;
