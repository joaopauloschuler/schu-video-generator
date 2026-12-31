// A camera-relative volume in kilometres. Keep the weather fixed in the
// drifting air mass, including across a longitude wrap or a pole.
import * as THREE from "three";
import {rng} from "vidgen/music-time";
import {giantSky,flashLevel} from "vidgen/space-clouds";
import {tangentFrame} from "vidgen/planet-surface";

const vertexShader = `
  varying vec2 tex;
  void main(){
    tex = uv;
    gl_Position = vec4(position.xy,0.,1.);
  }`;
const fragmentShader = `
  varying vec2 tex;
  uniform highp sampler3D weather;
  uniform sampler2D rings;
  uniform vec2 field,limits,projection;
  uniform mat3 viewToSky,localToWind;
  uniform vec3 anchor,eye,pole,sun,tint,shadow,deck,bolt;
  uniform float seconds,flash,deep;
  uniform vec4 layers;

  float turbulence(vec3 p){
    p = (localToWind*p+anchor)*.042;
    float n = texture(weather,p).r*.51;
    n += texture(weather,p*2.+seconds*.00073).r*.27;
    n += texture(weather,p*4.+n*.041).r*.15;
    return n+texture(weather,p*8.).r*.07;
  }
  float density(vec3 p){
    // Piled-up cumulus breaks through the two denser shelves of stratus.
    vec3 q = vec3(p.x*.82,p.y,p.z);
    float n = turbulence(q);
    float upper = abs((p.y-layers.z)/(layers.w-layers.z)-.44);
    float lower = abs((p.y-layers.x)/(layers.y-layers.x)-.48);
    float fog = min(upper,lower)*.26;
    float plume = smoothstep(-.95,-.35,p.y)*(1.-smoothstep(.1,.84,p.y));
    float bank = max(.31-fog,.024*plume-.035);
    float veil = smoothstep(field.x-.15,field.x,p.y)*(1.-smoothstep(field.y,field.y+.21,p.y));
    return smoothstep(.42,.65,n+bank-.21)*smoothstep(-2.5,-1.85,p.y)
      * (1.-smoothstep(.25,.84,p.y)) + veil*.11*smoothstep(.44,.68,n);
  }
  vec3 skyColor(vec3 d){
    float edge = exp(-abs(d.y)*10.);
    vec3 horizon = mix(vec3(1.,.84,.7),tint,.61);
    vec3 sky = mix(vec3(.009,.028,.091)+shadow*.067,horizon,edge);
    if (d.y < 0.) sky = mix(shadow*.25,horizon,exp(3.5*d.y));
    // Intersect the equatorial plane. Compress the apparent elevation so
    // the inner and outer edges both fit the chase camera's field of view.
    if (limits.x > 0. && d.y > 0.){
      vec3 v = normalize(vec3(d.x,1.78*d.y,d.z));
      float a = dot(v,pole);
      if (pole.y*a < 0.) {
        float radius = length(vec3(0.,1.,0.)-v*(pole.y/a));
        float u = (radius-limits.x)/(limits.y-limits.x);
        if (u > 0. && u < 1.) {
          vec4 band = texture2D(rings,vec2(u,.5));
          float dust = 1.-exp(-4.*band.a/max(.22,abs(a)));
          sky = mix(sky,band.rgb*band.rgb*1.43,dust*smoothstep(0.,.06,d.y));
        }
      }
    }
    float dist = length(d-sun);
    sky += vec3(1.,.8,.56)*(.8*exp(-9.*dist)+2.*exp(-49.*dist)+1.-smoothstep(.013,.018,dist));
    return mix(sky,shadow*.13,deep);
  }

  float arc(vec3 d){
    float height = d.y-bolt.y;
    float offset = d.x*bolt.z-d.z*bolt.x;
    offset += .025*sin(19.*height)+.009*sin(75.*height)+.006*sin(189.*height);
    float branch = abs(offset-.54*min(height,0.)-.01*sin(height*51.));
    float width = min(abs(offset),branch+smoothstep(.04,.16,abs(height))*.025);
    return max(0.,1.-abs(height)*3.)*(1.5*exp(-width*370.)+.63*exp(-width*29.))
      * smoothstep(.7,.95,dot(d,bolt));
  }

  void main(){
    vec3 d = normalize(viewToSky*vec3((2.*tex-1.)*projection,-1.));
    vec3 sky = skyColor(d);
    float jitter = .17+.66*fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711,.005838))));
    vec3 sum = vec3(0.);
    float remain = 1.;
    float start = max(0.,eye.y-field.y-.3)/max(.01,-d.y);
    float along = start;
    for (int i=0;i<44;i++){
      float stepKm = .022+float(i)*.006;
      vec3 p = eye + d*(along+stepKm*jitter);
      along += stepKm;
      if ((p.y>field.y+.28 && d.y>0.) || p.y < -2.2 || remain < .025) break;
      float n = density(p);
      if (n < .005) continue;
      float lit = clamp(.42+1.71*(n-density(p+sun*.085))+.25*p.y,0.,1.);
      vec3 color = mix(shadow*.33,deck,lit)+vec3(.63,.49,.33)*pow(lit,4.);
      color *= 1.-deep*.58;
      color = mix(color,sky,1.-exp(-.28*(along-start)));
      float opacity = 1.-exp(-n*stepKm*16.);
      sum += color*(remain*opacity);
      remain *= 1.-opacity;
    }
    vec3 color = sum+sky*remain;
    if (flash>0.) color += flash*vec3(.54,.72,1.)*(.13+arc(d));
    gl_FragColor = vec4(color,1.);
  }`;

function weatherTexture(seed) {
  const random = rng(seed);
  const data = Uint8Array.from({length:64**3},() => random()*256);
  const map = new THREE.Data3DTexture(data,64,64,64);
  map.format = THREE.RedFormat;
  map.wrapS = map.wrapT = map.wrapR = THREE.RepeatWrapping;
  map.minFilter = map.magFilter = THREE.LinearFilter;
  map.needsUpdate = true;
  return map;
}

/** Composite a low-resolution ray march over a globe, keeping vehicles at full resolution. */
export function stormLayers(renderer,world,rings) {
  const quad = new THREE.PlaneGeometry(2,2);
  const target = new THREE.WebGLRenderTarget(1,1,{depthBuffer:false});
  const {inner,outer} = world.rings ?? {};
  const u = {
    limits:new THREE.Vector2(inner,outer), rings, weather:weatherTexture(world.seed),
    tint:new THREE.Color(world.hue), shadow:new THREE.Color(world.shadow),
    deck:new THREE.Color(), layers:new THREE.Vector4(), field:new THREE.Vector2(),
    projection:new THREE.Vector2(), eye:new THREE.Vector3(), anchor:new THREE.Vector3(),
    sun:new THREE.Vector3(), pole:new THREE.Vector3(), bolt:new THREE.Vector3(),
    viewToSky:new THREE.Matrix3(), localToWind:new THREE.Matrix3(),
  };
  const uniforms = Object.fromEntries(Object.entries(u).map(([key,value]) => [key,{value}]));
  for (const key of ["flash","seconds","deep"]) uniforms[key] = {value:0};
  function screen(material) {
    const mesh = new THREE.Mesh(quad,material);
    mesh.frustumCulled = false;
    return mesh;
  }
  const pass = screen(new THREE.ShaderMaterial({uniforms,vertexShader,fragmentShader}));
  const overlay = screen(new THREE.ShaderMaterial({
    uniforms:{picture:{value:target.texture},amount:{value:1}},
    transparent:true,depthTest:false,depthWrite:false,vertexShader,
    fragmentShader:`
      varying vec2 tex;
      uniform sampler2D picture;
      uniform float amount;
      void main(){
        gl_FragColor = vec4(texture2D(picture,tex).rgb,amount);
        #include <colorspace_fragment>
      }`,
  }));
  let entry;
  function update(frame,camera,opacity,reduced) {
    if (entry !== frame.site) {
      entry = frame.site;
      const sky = giantSky(world.id,{latitude:entry.lat,scale:2000});
      const [deep,main,haze] = sky.decks;
      const y = h => h/1000-1.83;
      u.layers.set(y(deep.base),y(deep.top),y(main.base),y(main.top));
      u.field.set(y(haze.base),y(haze.top));
      u.deck.fromArray(sky.band).lerp(u.tint,.53).multiplyScalar(1.17);
      u.sun.set(.72,.115,entry.lat>0 ? .69 : -.69).normalize();
    }
    const t = frame.elapsed;
    const {east,up,south} = tangentFrame(frame.up);
    const basis = new THREE.Matrix4().makeBasis(...[east,up,south].map(v=>new THREE.Vector3(...v)));
    basis.premultiply(new THREE.Matrix4().makeRotationY(-frame.windAngle));
    u.localToWind.setFromMatrix4(basis);
    u.anchor.set(0,world.radius*.001,0).applyMatrix3(u.localToWind);
    u.pole.set(east[1],up[1],south[1]);
    u.eye.copy(camera.position).multiplyScalar(.001);
    u.eye.y -= frame.depth*2;
    u.viewToSky.setFromMatrix4(camera.matrixWorld);
    u.projection.set(1/camera.projectionMatrix.elements[0],1/camera.projectionMatrix.elements[5]);
    uniforms.seconds.value = t;
    uniforms.deep.value = THREE.MathUtils.smoothstep(frame.depth,.05,.89);
    const cycle = t%6.2;
    const az = (entry.lat>0 ? Math.PI : 0)+.9*Math.sin(Math.floor(t/6.2)*4+1);
    u.bolt.set(Math.sin(az),.08,-Math.cos(az)).normalize();
    const flash = reduced ? 0 : flashLevel(cycle,2);
    uniforms.flash.value = flash;
    overlay.material.uniforms.amount.value = opacity;
    const size = renderer.getDrawingBufferSize(new THREE.Vector2());
    const scale = Math.min(.86,960/Math.max(size.x,size.y));
    target.setSize(Math.max(1,Math.round(size.x*scale)),Math.max(1,Math.round(size.y*scale)));
    const prior = renderer.getRenderTarget();
    renderer.setRenderTarget(target);
    renderer.render(pass,camera);
    renderer.setRenderTarget(prior);
    renderer.render(overlay,camera);
    return flash;
  }
  function dispose() {
    pass.material.dispose();
    overlay.material.dispose();
    target.dispose();
    quad.dispose();
    u.weather.dispose();
  }
  return {update,dispose};
}
