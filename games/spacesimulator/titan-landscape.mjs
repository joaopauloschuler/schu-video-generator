import * as THREE from 'three';
import { atmosphere } from './titan-sky.mjs';
import { SIDE, titanTerrain } from './titan-terrain.mjs';
import { spray } from './titan-vapor.mjs';

const surface = atmosphere + `
  varying vec3 p;
  uniform vec3 craft;
  uniform vec2 heading;
  uniform float spread;
  vec2 local(vec2 world) {
    return vec2(dot(world,heading.yx),dot(world,vec2(-heading.x,heading.y)));
  }
  float shadow() {
    float gap = max(0., craft.y-p.y);
    vec2 uv = local(p.xz-craft.xz + lightDir.xz*gap*.86);
    float hull = length(uv*vec2(.45,.22));
    float wing = length(vec2(uv.x/(2.4+5.9*spread),(uv.y+.33-.32*abs(uv.x))*.69));
    float blur = .22 + gap*.026;
    float shade = 1.-smoothstep(.76-blur,1.+blur,min(wing,hull));
    return 1.-.77*shade*(1.-smoothstep(8.,90.,gap));
  }
  vec3 fog(vec3 color, float d, vec3 ray) {
    float density = .000135 + .00019*storm + .0021*cloud;
    vec3 mist = horizon + sunlight(ray)*.68;
    if (cloud > 0.) mist = mix(mist,cloudLayer(ray),cloud);
    float reach = exp(-d*d*density*density);
    return mix(mist,color,reach*(1.-smoothstep(2920.,3250.,craft.y)));
  }`;

const rock = surface + `
  varying vec2 grade;
  void main() {
    if (p.y < 0.) discard;
    vec3 ray = p-cameraPosition;
    float d = length(ray);
    vec3 face = normalize(cross(dFdx(p),dFdy(p)));
    vec3 n = normalize(mix(face, normalize(vec3(grade.x,1.,grade.y)), .76));
    vec2 uv = p.xz + vec2(.37,-.81)*p.y;
    vec4 cliff = texture2D(field,uv*.00154);
    vec4 grit = texture2D(field,uv*.013 + .13*cliff.ra);
    vec4 sand = texture2D(field,uv*.16);
    n.xz += (cliff.ar + grit.br - 1.)*.39;
    n = normalize(n);
    float frost = smoothstep(410.,1570.,p.y + 620.*cliff.r - 330.*grit.a);
    float ice = smoothstep(.3,.85,frost+.36*cliff.a+.37*n.y-.38);
    float shore = 1.-smoothstep(1.,26.,p.y);
    float dune = smoothstep(4800.,6700.,-p.x) * smoothstep(3050.,4350.,p.z);
    float seam = p.y*.51 + p.x*.049 + p.z*.09 + 7.*cliff.a + 2.8*grit.b;
    vec3 stone = mix(vec3(.109,.041,.046),vec3(.39,.166,.071),cliff.g+grit.r*.36);
    stone = mix(stone,vec3(.69,.78,.79),ice);
    stone = mix(stone,vec3(.22,.073,.043),dune);
    stone = mix(stone,vec3(.67,.42,.18),shore);
    float seams = (.063*sin(seam)+.042*sin(2.2*seam)) * (1.-smoothstep(1200.,3400.,d));
    stone *= .25+.57*cliff.b+.47*grit.g+.35*sand.a+seams;
    float key = max(0.,dot(n,normalize(vec3(lightDir.x,.61,lightDir.z))));
    vec3 tint = mix(vec3(.21,.28,.52),vec3(.39,.28,.33),day);
    vec3 light = tint*(.17+.54*n.y) + day*(1.-.71*storm)*key*vec3(1.34,.99,.69);
    float gust = texture2D(field,drift/6400.+(p.xz-craft.xz)/6400.).r;
    vec3 color = stone * light * (.61 + .63*gust);
    color += shore*vec3(.51,.32,.13)*day*(1.-smoothstep(0.,4.,p.y));
    gl_FragColor = vec4(fog(color*shadow(),d,ray/d),1.);
    #include <colorspace_fragment>
  }`;

const waves = surface + `
  uniform float wake, reverse, mirrorWeight;
  uniform sampler2D reflection;
  uniform mat4 mirrorView;
  void main() {
    vec3 delta = p-cameraPosition;
    float d = length(delta);
    vec3 ray = delta/d;
    vec2 xz = p.xz;
    vec2 uv = local(xz-craft.xz);
    uv.y *= reverse;
    float aft = max(0.,uv.y+1.93);
    float bow = abs(uv.x)-1.51-.25*aft;
    vec4 swell = texture2D(field,xz*vec2(.0029,.0055)-t*.00081);
    vec4 chop = texture2D(field,xz*vec2(.008,.025)+t*vec2(.009,-.007)+.16*swell.ra);
    vec4 ripple = texture2D(field,xz*vec2(.041,.15)-t*.038+.1*chop.ar);
    float wash = wake*smoothstep(0.,2.8,aft)*exp(-.078*aft);
    float crest = wash*exp(-abs(bow)*1.6);
    float jet = wash*exp(-.23*uv.x*uv.x);
    vec2 slope = .084*(swell.ra-.5) + .135*(chop.gb-.5) + .097*(ripple.rg-.5);
    slope += .17*crest*vec2(sign(uv.x),.19);
    vec3 n = normalize(vec3(slope.x,1.,slope.y));
    vec3 reflected = reflect(ray,n);
    float fresnel = pow(1.-clamp(dot(n,-ray),0.,1.),4.);
    vec3 haze = sky(reflected) * (.59+.32*swell.g);
    if (mirrorWeight>0.) {
      vec4 q = mirrorView*vec4(p,1.);
      vec2 coord = q.xy/q.w*.5+.5+slope*.19;
      float edge = max(abs(coord.x-.5),abs(coord.y-.5));
      vec3 mirror = texture2D(reflection,coord).rgb;
      haze = mix(haze,mirror,mirrorWeight*(1.-smoothstep(.42,.50,edge)));
    }
    vec3 depth = mix(vec3(.002,.006,.02),vec3(.009,.051,.069),day);
    vec3 color = mix(depth*(.54+.53*swell.a),haze,.064+.63*fresnel);
    color += sunlight(reflected)*(.11+.49*fresnel);
    color += day*vec3(.22,.15,.06)*smoothstep(.61,.9,chop.g)*exp(-.06*d);
    color *= shadow();
    float foam = (.18 + 1.26*ripple.b*ripple.g + .55*chop.r)*(crest+.37*jet);
    color += foam * vec3(.38,.75,.9);
    gl_FragColor = vec4(fog(color,d,ray),1.);
    #include <colorspace_fragment>
  }`;

function cliffs(scene, uniforms) {
  const material = new THREE.ShaderMaterial({
    uniforms, fragmentShader: rock,
    vertexShader: `
      attribute vec2 coarse, slope;
      varying vec2 grade;
      uniform vec3 craft;
      varying vec3 p;
      void main() {
        p = position;
        grade = slope;
        vec2 radius = abs(p.xz-craft.xz)*coarse.y;
        p.y = mix(p.y,coarse.x,smoothstep(${SIDE/4+3}.,${SIDE/2-3}.,max(radius.x,radius.y)));
        gl_Position = projectionMatrix * viewMatrix * vec4(p,1.);
      }`,
  });
  let child;
  const tiles = titanTerrain().map(tile => {
    const geo = new THREE.BufferGeometry();
    geo.setIndex(new THREE.BufferAttribute(tile.indices, 1));
    geo.setAttribute('slope', new THREE.BufferAttribute(tile.slope, 2));
    geo.setAttribute('position', new THREE.BufferAttribute(tile.position, 3));
    geo.setAttribute('coarse', new THREE.BufferAttribute(tile.coarse, 2));
    geo.setDrawRange(0, tile.count);
    const mesh = new THREE.Mesh(geo, material);
    scene.add(mesh);
    return f => {
      const current = tile.update(f, child);
      child = current;
      // A wholly submerged grid contributes nothing to either camera.
      // Keep tracking its boundary so the next grid's hole stays aligned.
      mesh.visible = current.land;
      if (current.shifted) {
        geo.attributes.position.needsUpdate = geo.attributes.coarse.needsUpdate = true;
        geo.attributes.slope.needsUpdate = true;
        if (current.land) geo.computeBoundingSphere();
      }
      if (current.cut) geo.index.needsUpdate = true;
    };
  });
  return f => {
    child = null;
    for (const tile of tiles) tile(f);
  };
}

// A small reflected view of the banks, sky and hull. Keep the same off-axis
// projection as the chase lens, even on a phone with an asymmetric safe area.
function mirror(renderer, scene, water, uniforms) {
  const eye = new THREE.PerspectiveCamera();
  let target;
  return (camera, width, height) => {
    const amount = 1 - THREE.MathUtils.smoothstep(camera.position.y, 30, 240);
    uniforms.mirrorWeight.value = amount;
    if (!amount) return;
    const scale = Math.min(1, 494 / Math.max(width, height));
    const w = Math.ceil(width * scale), h = Math.ceil(height * scale);
    target ??= new THREE.WebGLRenderTarget(w, h);
    target.setSize(w, h);
    eye.copy(camera);
    eye.position.y *= -1;
    eye.rotation.x *= -1;
    eye.updateMatrixWorld();
    uniforms.mirrorView.value.multiplyMatrices(eye.projectionMatrix, eye.matrixWorldInverse);
    const previous = renderer.getRenderTarget();
    water.visible = false;
    renderer.setRenderTarget(target);
    renderer.render(scene, eye);
    renderer.setRenderTarget(previous);
    water.visible = true;
    uniforms.reflection.value = target.texture;
  };
}

export function createTitanLandscape(renderer, scene, weather) {
  const ground = new THREE.Group();
  scene.add(ground);
  const uniforms = {
    ...weather, craft: { value: new THREE.Vector3() }, heading: { value: new THREE.Vector2() },
    spread: { value: 1 }, wake: { value: 0 }, reverse: { value: 1 },
    reflection: { value: null }, mirrorView: { value: new THREE.Matrix4() }, mirrorWeight: { value: 0 },
  };
  const water = new THREE.Mesh(new THREE.PlaneGeometry(34000, 34000).rotateX(-Math.PI/2),
    new THREE.ShaderMaterial({ uniforms, fragmentShader: waves, vertexShader: `
      varying vec3 p;
      void main() {
        p = (modelMatrix*vec4(position,1.)).xyz;
        gl_Position = projectionMatrix * viewMatrix * vec4(p,1.);
      }`,
    }));
  ground.add(water);
  const reflect = mirror(renderer, scene, water, uniforms);
  const splashes = spray(ground, uniforms);
  const update = cliffs(ground, uniforms);
  return (f, pose, camera, width, height) => {
    ground.visible = f.altitude < 3250;
    if (!ground.visible) return;
    const east = Math.sin(pose.heading), north = Math.cos(pose.heading);
    uniforms.heading.value.set(east, north);
    uniforms.craft.value.set(f.x, f.altitude, -f.y);
    uniforms.spread.value = pose.spread;
    uniforms.reverse.value = f.vx*east + f.vy*north < 0 ? -1 : 1;
    uniforms.wake.value = Math.min(1, f.speed/16) * (1-THREE.MathUtils.smoothstep(f.altitude, 0, 3));
    water.position.set(f.x, 0, -f.y);
    splashes();
    update(f);
    reflect(camera, width, height);
  };
}
