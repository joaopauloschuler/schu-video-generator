import * as THREE from 'three';
import { ringProfile } from 'vidgen/space-bodies';
import { giantSky, noiseTile } from 'vidgen/space-clouds';

// Sample vidgen's decks and optical depth on a sky dome. The weather tile is
// baked once, so flying through a cloud needs no full-screen volume march.
function strip() {
  const profile = ringProfile(32, { color: [0.78, 0.66, 0.48], gaps: 10 });
  const bytes = Uint8ClampedArray.from(profile.flatMap(([r, g, b, tau], i) => {
    // Radial distances in Saturn radii, as in Climbing from Saturn. Keep the
    // Cassini Division open between the bright B ring and the fainter A ring.
    const radius = 1.21 + (i + 0.5) * 1.06 / profile.length;
    const division = radius > 1.951 && radius < 2.025;
    const density = radius < 1.53 ? tau : Math.max(0.35, tau);
    const shade = radius > 2.025 ? 0.68 : 0.94;
    return [r * shade * 255, g * shade * 255, b * shade * 255, division ? 0 : density * 255 / 4];
  }));
  const map = new THREE.DataTexture(new Uint8Array(bytes.buffer), profile.length, 1);
  map.magFilter = THREE.LinearFilter;
  map.minFilter = THREE.LinearMipmapLinearFilter;
  map.generateMipmaps = true;
  map.needsUpdate = true;
  return map;
}

export function stormSky(scene) {
  const { data, size } = noiseTile();
  const noise = new THREE.DataTexture(data, size, size);
  noise.magFilter = THREE.LinearFilter;
  noise.minFilter = THREE.LinearMipmapLinearFilter;
  noise.generateMipmaps = true;
  noise.wrapS = noise.wrapT = THREE.RepeatWrapping;
  noise.needsUpdate = true;
  const colors = ['jupiter', 'saturn'].map((world, i) => {
    const sky = giantSky(world, { latitude: i ? -30 : -22 });
    return new THREE.Color(...sky.band).lerp(new THREE.Color(i ? 0xffdd9b : 0xe15227), 0.7);
  });
  const uniforms = {
    weather: { value: noise }, rings: { value: strip() }, tint: { value: colors[0] },
    ringed: { value: false }, travel: { value: new THREE.Vector2() }, deep: { value: 0 },
    time: { value: 0 }, flash: { value: 0 },
  };
  const dome = new THREE.Mesh(new THREE.SphereGeometry(8000, 40, 20), new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, uniforms,
    vertexShader: `
      varying vec3 ray;
      void main() {
        ray = position;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
      }`,
    fragmentShader: `
      varying vec3 ray;
      uniform bool ringed;
      uniform vec3 tint;
      uniform vec2 travel;
      uniform float deep, time, flash;
      uniform sampler2D weather, rings;

      // Like Climbing from Saturn, intersect each ray with the equatorial
      // ring plane. Compress elevation to fit the arch in a chase camera.
      vec3 arch(vec3 sky, vec3 d) {
        vec3 pole = normalize(vec3(-.085, -.65, -.76));
        vec3 sight = normalize(vec3(d.x * 1.75, d.y * 2.4, d.z));
        float angle = dot(sight, pole);
        if (angle <= 0.) return sky;
        float radius = length(vec3(0., 1., 0.) - sight * (pole.y / angle));
        float u = (radius - 1.21) / 1.06;
        vec4 band = texture2D(rings, vec2(u, .5));
        float light = 1. - exp(-band.a * 4. / max(.3, angle));
        float edge = 1. - smoothstep(.986, 1., u);
        return mix(sky, band.rgb, edge * light * smoothstep(.005, .068, d.y));
      }

      // Warp the lower deck into a rotating red oval on Jupiter and
      // wind-stretched belts on Saturn. Sample at two moving scales.
      vec3 deck(vec3 d) {
        // A curved deck has a finite horizon. A flat plane compresses whole
        // repeats of the weather tile into individual scan lines near it.
        vec2 p = d.xz * (.42 - .26 * deep) / sqrt(.014 + d.y * d.y) + travel;
        p *= vec2(.65, 1.);
        if (ringed) {
          p.x *= .55;
          p.y += .10 * sin(p.x * 5. + time * .24);
        } else {
          vec2 eye = vec2(.08, -1.5);
          float angle = 3.7 * exp(-length(p - eye)) + .035 * time;
          p = mat2(cos(angle), sin(angle), -sin(angle), cos(angle)) * (p - eye);
        }
        vec4 coarse = texture2D(weather, p * .55);
        vec4 fine = texture2D(weather, p * 1.85 + .13 * coarse.ra + time * .007);
        float billow = dot(coarse.rga, vec3(.38, .32, .10)) + dot(fine.gb, vec2(.22, .18));
        vec3 cloud = mix(.13 * tint + vec3(.035, .019, .042), tint, smoothstep(.24, .73, billow));
        cloud = mix(cloud, vec3(1., .90, .75), smoothstep(.51, .92, billow) * .85);
        return cloud * (1. - .68 * deep);
      }

      void main() {
        vec3 d = normalize(ray);
        vec3 horizon = mix(vec3(1., .68, .39), tint * .20, deep);
        vec3 sky = mix(horizon, ringed ? vec3(.035,.12,.27) : vec3(.10,.09,.18),
          smoothstep(-.04, ringed ? .17 : .27, d.y));
        float sun = length(d - normalize(vec3(-.36, .088, -1.)));
        sky += vec3(1., .78, .43) * (.8 * exp(-sun * 8.) + 2. * exp(-sun * 56.));
        if (ringed) sky = arch(sky, d);
        vec4 over = texture2D(weather, d.xy * vec2(.60,1.4) + travel * .32);
        vec3 ceiling = mix(vec3(.021, .016, .04), .28 * tint, over.r * over.g * 1.8);
        sky = mix(sky, ceiling, deep);
        if (d.y < 0.) sky = mix(sky, deck(d), smoothstep(0., .18, -d.y));
        gl_FragColor = vec4(sky + vec3(.17,.22,.33) * flash, 1.);
        #include <colorspace_fragment>
      }`,
  }));
  dome.renderOrder = -10;
  scene.add(dome);
  return (flight, camera, deep, flash) => {
    dome.position.copy(camera.position);
    uniforms.ringed.value = flight.saturn;
    uniforms.tint.value = colors[+flight.saturn];
    uniforms.time.value = flight.elapsed;
    uniforms.travel.value.set(flight.x / 1350, -flight.elapsed * 0.042);
    uniforms.deep.value = deep;
    uniforms.flash.value = flash;
  };
}
