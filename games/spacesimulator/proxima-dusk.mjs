import * as THREE from 'three';
import { noiseTile } from 'vidgen/space-clouds';
import { proximaFlare, proximaLight } from './proxima-world.mjs';

const sky = `
  varying vec3 ray;
  uniform sampler2D field;
  uniform vec3 sun, haze;
  uniform float day, flare, t;

  vec3 dwarf(vec3 d, float gap) {
    float r = gap/.162;
    vec2 uv = (d.xy-sun.xy)/.162;
    float z = sqrt(max(0.,1.-r*r));
    vec2 disk = uv/(1.+z) + t*vec2(.00052,.00021);
    vec4 spots = texture2D(field,.8*disk);
    vec4 gas = texture2D(field,disk*3.1+.17*spots.ra);
    float hot = clamp(.74*spots.r + .44*gas.b + .26*gas.r,0.,1.);
    float limb = smoothstep(.72,1.,r);
    vec3 star = mix(vec3(1.25,.069,.022),vec3(2.,.79,.21), hot*hot+.13*z);
    star += vec3(1.,.58,.21)*(.84*limb+flare);
    float edge = max(0.,r-1.);
    vec4 corona = texture2D(field, uv/(1.+edge)*1.37 + .12*spots.ra + .003*t);
    float jets = 1.7*exp(-edge*14.) + .59*exp(-edge*5.) + .15*exp(-edge);
    vec3 halo = vec3(1.,.105,.026)*jets*(.64+corona.b+flare*2.2);
    return mix(star,halo,smoothstep(.991,1.006,r));
  }

  // Each layer follows a different contour around the horizon. Sample
  // the same ridged noise on the flanks to show gullies against the star.
  vec3 ridge(vec3 c, vec3 d, float gap, float k) {
    vec2 uv = normalize(d.xz)*k + .053*k;
    vec4 n = texture2D(field,uv);
    vec4 rock = texture2D(field,uv*3.8 + .006*n.ar);
    float h = .036+.118*abs(n.r-n.a) + .075*n.g + .042*rock.b;
    h *= (1.-.21*(k-1.))*(.46+.59*smoothstep(.08,.41,gap));
    float height = d.y + cameraPosition.y*.00016;
    vec4 face = texture2D(field,uv*2.9+height*vec2(2.1,-4.8));
    float shade = smoothstep(.29,.78,.67*face.r+.47*face.b);
    vec3 peaks = mix(vec3(.004,.009,.033),vec3(.095,.024,.045),day);
    peaks += (.09+.13*shade)*haze;
    peaks += vec3(.41,.067,.02)*exp(-4.*gap)*(.43+.91*face.g);
    peaks *= 1.41-.31*(k-1.);
    float mist = exp(-15.*max(0.,height+.005));
    peaks = mix(peaks,haze,mist);
    return mix(c,peaks,1.-smoothstep(h-.0013,h+.0013,height));
  }

  void main() {
    vec3 d = normalize(ray);
    float h = max(0.,d.y);
    float gap = distance(sun,d);
    vec3 dark = vec3(.002,.006,.032);
    vec3 c = mix(dark,vec3(.126,.017,.037),day);
    c = mix(c,haze,exp(-6.7*h));
    vec2 plane = d.xz/(.22+h) + t*vec2(.0016,0.);
    vec4 n = texture2D(field,.21*plane);
    vec4 fluff = texture2D(field,plane*.78+.067*n.ar);
    float cloud = smoothstep(.38,.82,n.g*.62+fluff.r*.49);
    c += vec3(.007,.062,.156)*n.r;
    c += (vec3(.48,.063,.035)+flare*vec3(.8,.23,.063))*exp(-2.45*gap);
    if (gap<1.65) c += dwarf(d,gap)*(1.-smoothstep(1.4,1.65,gap));

    vec2 grid = d.xz/(1.+h)*493.;
    vec2 cell = floor(grid);
    float star = fract(sin(dot(cell,vec2(65.28,91.77)))*6284.51);
    c += smoothstep(.985,1.,star)*(1.-smoothstep(.03,.36,length(fract(grid)-.5)))*
      smoothstep(.08,.34,h)*(1.-day);
    float ribbon = .17+.077*sin(4.*d.x+1.8*d.z+.05*t)+.047*sin(9.*d.x+.043*t);
    float height = h-ribbon;
    float curtain = texture2D(field,vec2(d.x*2.7+d.z*1.2+.014*t,height*.21)).b;
    c += vec3(.012,.76,.7)*exp(-15.*abs(height))*smoothstep(-.017,.031,height)*
      (.17+curtain)*(1.-smoothstep(.06,.37,day));
    vec3 vapor = mix(vec3(.021,.035,.11),vec3(.39,.081,.076),day);
    vapor += vec3(1.4,.36,.071)*exp(-3.4*gap)*(.43+fluff.g);
    c = mix(c,vapor,.54*cloud);
    c = ridge(c,d,gap,1.);
    c = ridge(c,d,gap,2.37);
    c = ridge(c,d,gap,3.83);
    gl_FragColor = vec4(c,1.);
    #include <colorspace_fragment>
  }`;

/** A shared weather tile lights the star, atmospheric veil and ground. */
export function weatherTile() {
  const { data, size } = noiseTile();
  const field = new THREE.DataTexture(data,size,size);
  field.magFilter = THREE.LinearFilter;
  field.minFilter = THREE.LinearMipmapLinearFilter;
  field.generateMipmaps = true;
  field.wrapS = field.wrapT = THREE.RepeatWrapping;
  field.needsUpdate = true;
  return field;
}

export function proximaDusk(scene) {
  const field = weatherTile();
  scene.fog = new THREE.FogExp2(0x764555,.00119);
  const uniforms = {
    field: { value: field }, haze: { value: scene.fog.color }, sun: { value: new THREE.Vector3() },
    day: { value: 0 }, flare: { value: 0 }, t: { value: 0 },
  };
  const dome = new THREE.Mesh(new THREE.SphereGeometry(9000,36,20),new THREE.ShaderMaterial({
    uniforms, depthWrite: false, side: THREE.BackSide, fragmentShader: sky,
    vertexShader: `
      varying vec3 ray;
      void main() {
        ray = position;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
      }`,
  }));
  const key = new THREE.DirectionalLight(0xff9460);
  key.castShadow = true;
  key.shadow.mapSize.set(1024,1024);
  key.shadow.normalBias = .035;
  key.shadow.bias = -.00028;
  const rim = new THREE.DirectionalLight(0x9bccff,2.2);
  rim.position.set(.86,.53,.31);
  const fill = new THREE.HemisphereLight(0xd6ceff,0x9d817e,1.52);
  scene.add(dome,key,key.target,rim,fill);
  const dayHaze = new THREE.Color(0xff9468), nightHaze = new THREE.Color(0x334a91);
  return { uniforms, update(f,camera) {
    const { daylight, elevation } = proximaLight(f.x,f.y);
    const { active, warning } = proximaFlare(f);
    const flare = (active ? .91+.09*Math.sin(4*f.flareTime) : warning ? .16 : 0) *
      THREE.MathUtils.smoothstep(f.y,-600,-320);
    const sun = uniforms.sun.value;
    // Exaggerate the apparent diameter and lift the refracted limb at dusk.
    sun.set(-.211,Math.tan(elevation*Math.PI/180+.105),-1).normalize();
    uniforms.day.value = daylight;
    uniforms.t.value = f.surfaceTime;
    uniforms.flare.value = flare;
    dome.position.copy(camera.position);
    scene.fog.color.copy(nightHaze).lerp(dayHaze,daylight).offsetHSL(0,.13+flare*.1,flare*.13);
    key.target.position.set(f.x,0,-f.y);
    key.position.set(sun.x,Math.max(.29,sun.y),sun.z).normalize().multiplyScalar(141).add(key.target.position);
    key.intensity = daylight*5.7+flare*4;
    const side = f.stage === 'proximaRover' ? 23 : 53;
    Object.assign(key.shadow.camera,{left:-side,right:side,top:side,bottom:-side,far:285});
    key.shadow.camera.updateProjectionMatrix();
  } };
}
