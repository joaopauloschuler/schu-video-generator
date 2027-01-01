import * as THREE from 'three';
import { noiseTile } from 'vidgen/space-clouds';

export const spotGLSL = `
  float spot(vec3 delta, vec3 axis) {
    float z = dot(delta, axis);
    vec3 miss = delta - z * axis;
    float width = 0.13 + 0.175 * max(0., z);
    return exp(-dot(miss, miss) / (width * width)) * smoothstep(0., 0.3, z) / (1. + 0.0026*z*z);
  }
`;

export const lighting = `
  uniform vec3 lamps[2], axes[2];
  uniform vec4 ping;
  ${spotGLSL}
  float pulse(vec3 p) {
    return 1. - smoothstep(0., 1.35, abs(length(p - ping.xyz) - ping.w));
  }
`;

export const shaft = `
  // Minimize the distance between the eye ray and the beam axis, divided
  // by cone width. Stop the scattered light at the first piece of rock.
  float shaft(vec3 ray, float reach, vec3 source, vec3 axis) {
    vec3 q = source - cameraPosition;
    float u = dot(ray, q), b = dot(ray, axis);
    vec3 offset = q - u*ray, slope = axis - b*ray;
    float a = dot(offset, offset), c = dot(offset, slope);
    float z = clamp((a - 0.55*c) / max(0.0001, 0.55*dot(slope,slope) - c), 0., 46.);
    float t = u + b*z;
    float r = 0.11 + 0.18*z;
    vec3 miss = (offset + z*slope) / r;
    float light = exp(-1.6*dot(miss,miss));
    float path = smoothstep(-r,r,reach-t) * smoothstep(0.,r,t);
    return path * light * (1.-smoothstep(20.,46.,z)) / (1. + 0.086*z);
  }
`;

export function particles(scene, positions, uniforms, vertex, fragment, additive) {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  const points = new THREE.Points(geometry, new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, uniforms,
    blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
    vertexShader: vertex, fragmentShader: fragment,
  }));
  points.frustumCulled = false;
  scene.add(points);
}

// Integrate the oscillating currents at each mote's resting place. Wrap
// the volume around the camera so the same flecks survive a recorder seek.
export function marineSnow(scene, uniforms, random) {
  const positions = Array.from({ length: 5100 * 3 }, () => random() * 42);
  particles(scene, positions, uniforms, lighting + `
    #include <common>
    #include <logdepthbuf_pars_vertex>
    uniform float t, focal;
    varying vec4 tint;
    void main() {
      vec3 p = position;
      float phase = t*0.6 - p.y/14.;
      p += vec3(-2.17*cos(phase-p.z/8.),-0.8*sin(phase-p.z/7.),-1.5*sin(phase-p.x/10.));
      p = cameraPosition + mod(p-cameraPosition+21.,42.) - 21.;
      vec4 q = viewMatrix * vec4(p,1.);
      float d = length(q.xyz);
      float lit = spot(p-lamps[0],axes[0])+spot(p-lamps[1],axes[1]);
      float sparkle = fract(position.x*37.);
      float opacity = smoothstep(0.6,3.,d) * (1.-smoothstep(11.,21.,d));
      tint = vec4(0.57+lit,0.9,1.,opacity*(0.12+0.63*sparkle+lit*1.8+pulse(p)));
      gl_Position = projectionMatrix*q;
      #include <logdepthbuf_vertex>
      gl_PointSize = clamp(focal*(0.04+0.066*sparkle+0.036*lit)/d,1.5,14.);
    }
  `, `
    #include <logdepthbuf_pars_fragment>
    varying vec4 tint;
    void main() {
      #include <logdepthbuf_fragment>
      float a = max(0.,1.-2.*length(gl_PointCoord-0.5));
      gl_FragColor = vec4(tint.rgb,tint.a*a*a);
    }
  `, true);
}

/** Common optical field and time-varying inputs for the two sonar views. */
export function waterOptics(lamps, axes) {
  const { size, data } = noiseTile();
  const field = new THREE.DataTexture(data, size, size);
  field.wrapS = field.wrapT = THREE.RepeatWrapping;
  field.magFilter = THREE.LinearFilter;
  field.minFilter = THREE.LinearMipmapLinearFilter;
  field.generateMipmaps = field.needsUpdate = true;
  const ping = new THREE.Vector4();
  const uniforms = { field: { value: field }, lamps: { value: lamps }, axes: { value: axes },
    ping: { value: ping }, t: { value: 0 }, focal: { value: 0 }, sampling: { value: 0 } };
  return { uniforms, update(f, focal, wave) {
    uniforms.t.value = f.elapsed;
    uniforms.focal.value = focal;
    uniforms.sampling.value = +(f.stage === 'subArm');
    if (wave) ping.set(wave.x, -wave.depth, -wave.y, wave.radius);
    else ping.w = -10;
  } };
}

/** The lake floor and the underside of the ice, lit by the submersible. */
export function cavern(scene,uniforms) {
  const surface=new THREE.ShaderMaterial({
    uniforms,side:THREE.DoubleSide,
    vertexShader:`
      varying vec3 p;
      void main() {
        p=(modelMatrix*vec4(position,1.)).xyz;
        gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);
      }
    `,
    fragmentShader:lighting+shaft+`
      uniform sampler2D field;
      uniform float t, ice, survey;
      varying vec3 p;
      void main() {
        vec3 d=p-cameraPosition;
        float reach=length(d);
        d/=reach;
        float h=clamp(.27+d.y,.0,1.);
        float x=d.x+d.z*.16+d.y*.64+cameraPosition.x*.022;
        vec4 caustic=texture2D(field,vec2(x+.015*t,.057*d.y-.018*t));
        float rays=.48*caustic.a+.48*texture2D(field,vec2(x*.47,.015*t)).g;
        vec3 blue=mix(vec3(.002,.018,.061),vec3(.013,.25,.35),h);
        blue+=vec3(.05,.59,.61)*h*(.5+.5*h)*smoothstep(.35,.74,rays);
        vec2 uv=p.xz*.044;
        vec4 stone=texture2D(field,uv);
        vec4 grain=texture2D(field,uv*6.);
        float seams=smoothstep(.82,.99,1.-abs(stone.a+grain.g*.11-.51)*6.);
        vec3 rock=vec3(.045,.14,.19)*(.34+stone.g+grain.a*.48+seams);
        if (p.y>-12.) {
          vec4 wave=texture2D(field,uv+.012*t+stone.rg*.23);
          float sun=exp(-.014*dot(p.xz,p.xz));
          rock=vec3(.22,.86,.98)*(.06+wave.g*stone.a+sun*.8+ice*seams*.54);
        }
        float scatter=0.;
        for (int i=0;i<2;i++) {
          scatter+=shaft(d,reach,lamps[i],axes[i]);
          rock+=vec3(.45,.87,1.)*spot(p-lamps[i],axes[i]);
        }
        vec3 color=mix(blue,rock,exp(-.041*reach));
        color+=vec3(.08,.36,.52)*scatter*(1.-survey);
        gl_FragColor=vec4(color,1.);
        #include <colorspace_fragment>
      }
    `,
  });
  const floor=new THREE.PlaneGeometry(210,210,90,90).rotateX(-Math.PI/2);
  const p=floor.attributes.position;
  for (let i=0;i<p.count;i++) {
    const x=p.getX(i),z=p.getZ(i);
    p.setY(i,-42+.62*Math.sin(x*.74+z*.34)+.31*Math.cos(z*1.43));
  }
  const ceiling=new THREE.Mesh(new THREE.PlaneGeometry(210,210).rotateX(Math.PI/2),surface);
  ceiling.position.y=-5;
  scene.add(new THREE.Mesh(floor,surface),ceiling,new THREE.Mesh(new THREE.SphereGeometry(173,36,20),surface));
}
